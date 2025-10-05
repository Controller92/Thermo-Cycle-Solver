"""Sweep design knobs and create porkchop plots for utilization efficiency.

This script runs a modest grid (kept small for quick runs) for three cycle variants:
 - Basic Rankine (condensing)
 - Reheat + condensing
 - Regenerative (closed FWH) + condensing

For each grid point it attempts to solve the cycle scaled to 6 MW output, then computes
(1) utilization efficiency at that operating point (if process heat supplied by extra fuel, not extraction),
(2) m_dot and Q_fuel required to meet both 6 MW and 30 MW process heat by increasing m_dot (scaling), and
(3) utilization efficiency when scaled to meet the process heat.

It saves CSVs and produces contour plots of the scaled utilization efficiency.
"""
import os
import sys
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import json
import numpy as np
import matplotlib.pyplot as plt
from pprint import pprint

from cycle_builder import CycleBuilder
from env import PropsSI

# Constants
TARGET_POWER_kW = 6000.0
PROCESS_HEAT_kW = 30000.0
BOILER_ETA = 0.9
HOURS_PER_YEAR = 8760
CAPACITY_FACTOR = 0.8
FUEL_COST_PER_MMBTU = 4.0  # $/MMBtu, example value

# grid resolution: allow user to specify via command-line or interactive prompt
import argparse
parser = argparse.ArgumentParser(description='Sweep and plot options')
parser.add_argument('--pb-points', type=int, default=None, help='Number of points for boiler pressure sweep')
parser.add_argument('--tsh-points', type=int, default=None, help='Number of points for superheat sweep')
# Allow generic scan specification. Can be provided multiple times.
# Format: "Component.Param,start,end,points" e.g. "Boiler.P,6,15,6" or "Boiler.T,450,540,6"
parser.add_argument('--scan', action='append', default=None,
                    help='Add a scan dimension: "Component.Param,start,end,points". Can repeat.')
# Select which scalar outputs to plot/save. Comma-separated.
parser.add_argument('--outputs', type=str, default='eta_u_scaled',
                    help='Comma-separated outputs to plot/save (e.g. eta_u_scaled,eta_u_nom,Q_fuel_req_kW)')
parser.add_argument('--open', dest='do_open', action='store_true', help='Open generated plots after saving (Windows)')
args, unknown = parser.parse_known_args()

def _ask_int(prompt, default):
    try:
        val = input(f"{prompt} [{default}]: ").strip()
        if val == '':
            return int(default)
        return int(val)
    except Exception:
        return int(default)

pb_points = args.pb_points if args.pb_points is not None else _ask_int('Number of boiler pressure points', 6)
tsh_points = args.tsh_points if args.tsh_points is not None else _ask_int('Number of superheat points', 6)

# Parse scans. If user provided --scan entries, use them; otherwise default to Boiler.P and Boiler.T
def _parse_scan_entry(s, default_points=None):
    # expected format Component.Param,start,end,points
    parts = [p.strip() for p in s.split(',')]
    if len(parts) < 4:
        raise ValueError('scan entry must be Component.Param,start,end,points')
    comp_dot_param = parts[0]
    start = float(parts[1])
    end = float(parts[2])
    points = int(parts[3]) if parts[3] else (default_points or 6)
    # split comp and param
    if '.' not in comp_dot_param:
        raise ValueError('first field must be Component.Param (e.g. Boiler.P)')
    comp_name, param_name = comp_dot_param.split('.', 1)
    return (comp_name, param_name, start, end, points)

scans = []
if args.scan:
    for s in args.scan:
        scans.append(_parse_scan_entry(s))
else:
    # default two scans (Boiler.P in MPa, Boiler.T in C)
    scans = [
        ('Boiler', 'P', float(6.0), float(15.0), int(pb_points)),
        ('Boiler', 'T', float(450.0), float(540.0), int(tsh_points)),
    ]

def parse_numeric_selection(s, options):
    """Parse a comma-separated numeric selection string like '1' or '1,3' and
    return the corresponding option names from the options list. Invalid
    entries are ignored. Indexing presented to the user is 1-based.
    """
    if not s:
        return []
    picks = []
    for part in s.split(','):
        part = part.strip()
        if part == '':
            continue
        # allow user to enter names directly as a fallback
        if any(c.isalpha() for c in part):
            # treat as a raw name list separated by commas
            return [p.strip() for p in s.split(',') if p.strip()]
        try:
            idx = int(part)
        except Exception:
            continue
        if 1 <= idx <= len(options):
            name = options[idx - 1]
            if name not in picks:
                picks.append(name)
    return picks


# outputs selection
# If the user provided --outputs on the command-line, honor it. Otherwise when
# running interactively present a numbered menu so the user can type numbers or
# a comma-separated list (e.g. "1" or "1,3,4").
default_outputs = [o.strip() for o in args.outputs.split(',') if o.strip()]
if '--outputs' in sys.argv or not sys.stdin.isatty():
    outputs = default_outputs
else:
    # present a sensible catalog of available scalar outputs
    # prioritize the metrics that make good heatmaps for CHP analysis
    outputs_catalog = [
        'Q_fuel_req_kW', 'm_dot_req',
        'eta_u_nom', 'Q_fuel_kW',
        'm_dot_kg_s', 'eta_u_scaled',
        'W_out_kW', 'W_out_req_kW',
    ]
    print('\nAvailable outputs to plot:')
    for i, name in enumerate(outputs_catalog, start=1):
        print(f' {i:2d}) {name}')
    sel = input(f'Select outputs to plot by number (comma-separated) [default: 1]: ').strip()
    if sel == '':
        outputs = [outputs_catalog[0]]
    else:
        parsed = parse_numeric_selection(sel, outputs_catalog)
        outputs = parsed if parsed else [outputs_catalog[0]]

# Prefer the modern smooth 'turbo' colormap for perceptual rainbow-like maps.
# Fallback to 'viridis' or 'jet' if 'turbo' isn't available.
try:
    plt.get_cmap('turbo')
    DEFAULT_CMAP = 'turbo'
except Exception:
    try:
        plt.get_cmap('viridis')
        DEFAULT_CMAP = 'viridis'
    except Exception:
        DEFAULT_CMAP = 'jet'

# small grids for quick runs (expand as you like)
# Build arrays for each scan dimension. Convert temperatures for param 'T' to Kelvin.
scan_grids = []
for comp_name, param_name, start, end, points in scans:
    if param_name.lower() == 't':
        # assume input in °C, convert to K
        arr = np.linspace(start + 273.15, end + 273.15, points)
    else:
        arr = np.linspace(start, end, points)
    scan_grids.append((comp_name, param_name, arr))

cases = [
    ('Basic', 'examples/cog_basic.json'),
    ('Reheat', 'examples/cog_reheat.json'),
    ('RegenFWH', 'examples/cog_regen_fwh.json'),
]

reports_dir = 'reports/sweep_outputs'
plots_dir = 'plots/sweep_outputs'
os.makedirs(reports_dir, exist_ok=True)
os.makedirs(plots_dir, exist_ok=True)

from itertools import product

for name, fn in cases:
    print('\nRunning sweep for', name)
    results = []
    # compute total points for progress reporting
    total_points = 1
    for _, _, arr in scan_grids:
        total_points *= len(arr)
    print(f'Grid points to evaluate: {total_points}')
    point_idx = 0

    # iterate product of scan grids
    for tup in product(*[arr for _, _, arr in scan_grids]):
        point_idx += 1
        # friendly progress every 1/20th or each point if small
        if total_points <= 50 or point_idx % max(1, total_points // 20) == 0:
            print(f' Progress: {point_idx}/{total_points} ({point_idx*100/total_points:.1f}%)', end='\r')

        # load base json for each point
        with open(fn, 'r') as f:
            data = json.load(f)
        comps = data.get('components', [])
        # apply each scan value to matching component.param
        for (comp_name, param_name, _), val in zip(scan_grids, tup):
            # set value on all matching components
            for comp in comps:
                if comp.get('type') == comp_name:
                    comp.setdefault('params', {})
                    comp['params'][param_name] = float(val)
                    # for boiler ensure an eta is present
                    if comp_name == 'Boiler':
                        comp['params'].setdefault('eta', BOILER_ETA)

        # build cycle
        cb = CycleBuilder.from_dict({'components': comps})
        # run solver scaled to target power
        try:
            # disable ASCII diagram printing for batch sweeps to keep output compact
            res = cb.close_and_solve(PropsSI, TARGET_POWER_kW, show_diagram=False)
        except Exception:
            # solver failed for this point; skip
            continue
        if not res.get('ok'):
            # skip invalid points silently (optional: collect failure stats)
            continue
        rpt = res['report']
        summ = rpt['summary']
        Q_fuel = summ.get('Q_in_kW')
        W_out = summ.get('W_out_kW')
        m_dot = summ.get('m_dot_kg_s')
        # util efficiency at nominal m_dot (if Q_fuel present)
        if Q_fuel and Q_fuel > 0:
            eta_u_nom = (W_out + PROCESS_HEAT_kW) / Q_fuel
        else:
            eta_u_nom = None
        # scale m_dot to meet both by increasing fuel
        try:
            q_in_per_kg = summ.get('Q_in_kW') / m_dot
            net_work_per_kg = summ.get('W_out_kW') / m_dot
            if net_work_per_kg <= 0:
                continue
            m_dot_for_power = TARGET_POWER_kW / net_work_per_kg
            denom = (q_in_per_kg - net_work_per_kg)
            if denom <= 0:
                m_dot_for_process = float('inf')
            else:
                m_dot_for_process = PROCESS_HEAT_kW / denom
            m_dot_req = max(m_dot_for_power, m_dot_for_process)
            Q_fuel_req = q_in_per_kg * m_dot_req
            W_out_req = net_work_per_kg * m_dot_req
            eta_u_scaled = (W_out_req + PROCESS_HEAT_kW) / Q_fuel_req
        except Exception:
            m_dot_req = None
            Q_fuel_req = None
            W_out_req = None
            eta_u_scaled = None

        # record scan coordinates by name
        record = {
            'm_dot_kg_s': m_dot,
            'Q_fuel_kW': Q_fuel,
            'W_out_kW': W_out,
            'eta_u_nom': eta_u_nom,
            'm_dot_req': m_dot_req,
            'Q_fuel_req_kW': Q_fuel_req,
            'W_out_req_kW': W_out_req,
            'eta_u_scaled': eta_u_scaled,
        }
        # add the scan coordinates into the record
        for (comp_name, param_name, arr), val in zip(scan_grids, tup):
            key = f"{comp_name}.{param_name}"
            record[key] = float(val)
            # also add short keys for Boiler.P -> Pb_MPa, Boiler.T -> Tsh_K/Tsh_C if present
            if comp_name == 'Boiler' and param_name == 'P':
                record['Pb_MPa'] = float(val)
            if comp_name == 'Boiler' and param_name == 'T':
                record['Tsh_K'] = float(val)
                record['Tsh_C'] = float(val) - 273.15

        results.append(record)
    # end of grid loop
    print('\n')
    # Save CSV/JSON
    csv_fn = os.path.join(reports_dir, f'{name}_sweep.csv')
    json_fn = os.path.join(reports_dir, f'{name}_sweep.json')
    import csv
    if results:
        keys = list(results[0].keys())
        with open(csv_fn, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=keys)
            writer.writeheader()
            for r in results:
                writer.writerow(r)
        with open(json_fn, 'w') as f:
            json.dump(results, f, indent=2)
        print('Saved', csv_fn, json_fn)

        # Plot each requested output as a contour over the first two scan dims
        # We need at least two scan dims to contour; if only one provided, produce line plots
        dim_keys = [f"{comp}.{param}" for comp, param, _ in [(g[0], g[1], g[2]) for g in scan_grids]]
        # build sorted unique grids for first two dims
        if len(scan_grids) >= 2:
            dim0 = scan_grids[0]
            dim1 = scan_grids[1]
            vals0 = sorted(list(set([r[f"{dim0[0]}.{dim0[1]}"] for r in results])))
            vals1 = sorted(list(set([r[f"{dim1[0]}.{dim1[1]}"] for r in results])))
            X, Y = np.meshgrid(vals0, vals1)
            for out in outputs:
                Z = np.full((len(vals1), len(vals0)), np.nan)
                for r in results:
                    try:
                        i = vals1.index(r[f"{dim1[0]}.{dim1[1]}"])
                        j = vals0.index(r[f"{dim0[0]}.{dim0[1]}"])
                    except ValueError:
                        continue
                    Z[i, j] = r.get(out, np.nan)
                # Mask invalid values so contourf ignores them
                Zm = np.ma.masked_invalid(Z)
                # compute vmin/vmax from finite values (robust to outliers)
                finite = Zm.compressed() if hasattr(Zm, 'compressed') else Zm[~np.isnan(Zm)]
                if finite.size == 0:
                    vmin = 0.0
                    vmax = 1.0
                else:
                    # use percentiles to avoid a few outliers dominating the colormap
                    vmin = float(np.nanpercentile(finite, 2))
                    vmax = float(np.nanpercentile(finite, 98))
                    if vmin == vmax:
                        # expand a tiny bit so contouring has a non-zero range
                        delta = abs(vmin) * 1e-3 if vmin != 0 else 1e-3
                        vmin -= delta
                        vmax += delta
                plt.figure(figsize=(8, 6))
                # use more levels for smoother gradients; 30-50 is a good range
                levels = 40
                cp = plt.contourf(X, Y, Zm, levels=levels, cmap=DEFAULT_CMAP, vmin=vmin, vmax=vmax, extend='both')
                plt.colorbar(cp, label=out)
                xlabel = f"{dim0[0]}.{dim0[1]}"
                ylabel = f"{dim1[0]}.{dim1[1]}"
                # user-friendly labels for common Boiler.P/T
                if dim0[0] == 'Boiler' and dim0[1] == 'P':
                    xlabel = 'Boiler pressure, MPa'
                if dim1[0] == 'Boiler' and dim1[1] == 'T':
                    ylabel = 'Superheat, °C'
                plt.xlabel(xlabel)
                plt.ylabel(ylabel)
                plt.title(f'{name}: {out}')
                fig_fn = os.path.join(plots_dir, f'{name}_{out}.png')
                plt.savefig(fig_fn, dpi=150)
                plt.close()
                print('Saved plot', fig_fn)
                # optionally open
                if args.do_open:
                    try:
                        os.startfile(os.path.abspath(fig_fn))
                    except Exception:
                        pass
        else:
            # single-dim: line plots
            dim0 = scan_grids[0]
            vals0 = sorted(list(set([r[f"{dim0[0]}.{dim0[1]}"] for r in results])))
            for out in outputs:
                ys = []
                for v in vals0:
                    # average across other dimensions
                    vals = [r.get(out) for r in results if r.get(f"{dim0[0]}.{dim0[1]}") == v]
                    ys.append(np.nanmean([x for x in vals if x is not None]))
                plt.figure(figsize=(8, 4))
                plt.plot(vals0, ys, marker='o')
                plt.xlabel(f"{dim0[0]}.{dim0[1]}")
                plt.ylabel(out)
                plt.title(f'{name}: {out}')
                fig_fn = os.path.join(plots_dir, f'{name}_{out}.png')
                plt.savefig(fig_fn, dpi=150)
                plt.close()
                print('Saved plot', fig_fn)
                if args.do_open:
                    try:
                        os.startfile(os.path.abspath(fig_fn))
                    except Exception:
                        pass
    else:
        print('No valid results for', name)

print('\nSweep complete. Reports in', reports_dir, 'and plots in', plots_dir)
