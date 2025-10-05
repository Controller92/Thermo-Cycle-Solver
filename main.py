"""
Main runner for the Steam cycle project.
Provides run_steam_cycle(config=None) which accepts a dict of inputs for automated tests
or prompts the user interactively when run without config.
"""
from typing import Optional, Dict

import numpy as np

import SteamCycle
import cycle_builder
from env import PropsSI, coolprop_available as env_coolprop_available

# Global targets / requirements (units are noted)
# These are the defaults; we keep a mutable runtime `RUNTIME_TARGETS` so the
# interactive main menu can show and let the user change them during a session.
STEAM_TEMP_C = 130            # Target steam temperature in degrees Celsius
STEAM_TEMP_K = STEAM_TEMP_C + 273.15  # Kelvin
STEAM_POWER_MAX_kW = 30000    # Maximum steam thermal power / heat rate in kW (30 MJ/s)
W_DOT_NET_kW = 6000          # Required net electric power output in kW (6 MW)

# Mutable runtime targets (used by interactive menu). Tests/functions that need
# defaults should call `default_config()` which reads these values.
RUNTIME_TARGETS = {
    'steam_temp_c': STEAM_TEMP_C,
    'steam_temp_k': STEAM_TEMP_K,
    'steam_power_max_kW': STEAM_POWER_MAX_kW,
    'w_dot_net_kW': W_DOT_NET_kW,
}


def default_config() -> Dict:
    """Return a default configuration dict for early testing.
    Tests can supply their own dicts.
    """
    # Return current runtime targets so tests and callers get the interactive-modifiable values
    return {
        'steam_temp_c': RUNTIME_TARGETS['steam_temp_c'],
        'steam_temp_k': RUNTIME_TARGETS['steam_temp_k'],
        'steam_power_max_kW': RUNTIME_TARGETS['steam_power_max_kW'],
        'w_dot_net_kW': RUNTIME_TARGETS['w_dot_net_kW'],
    }


def _edit_runtime_targets():
    """Interactive helper to view and edit runtime global targets.

    The changes affect only the running session (not saved to disk). This keeps
    behavior simple while giving users a way to adjust the process heat target
    and required electrical output from inside the program.
    """
    print('\nCurrent runtime targets:')
    for k, v in RUNTIME_TARGETS.items():
        print(f'  {k}: {v}')
    print('\nEnter new values or press Enter to keep the current value.')
    # steam_temp_c
    try:
        s = input(f"Steam temperature, °C [{RUNTIME_TARGETS['steam_temp_c']}]: ").strip()
        if s != '':
            RUNTIME_TARGETS['steam_temp_c'] = float(s)
            RUNTIME_TARGETS['steam_temp_k'] = float(s) + 273.15
    except Exception:
        print('Invalid temperature input; not changed')
    # steam_power_max_kW
    try:
        s = input(f"Process heat (max), kW [{RUNTIME_TARGETS['steam_power_max_kW']}]: ").strip()
        if s != '':
            RUNTIME_TARGETS['steam_power_max_kW'] = float(s)
    except Exception:
        print('Invalid power input; not changed')
    # w_dot_net_kW
    try:
        s = input(f"Required net electric power, kW [{RUNTIME_TARGETS['w_dot_net_kW']}]: ").strip()
        if s != '':
            RUNTIME_TARGETS['w_dot_net_kW'] = float(s)
    except Exception:
        print('Invalid power input; not changed')
    print('\nUpdated runtime targets:')
    for k, v in RUNTIME_TARGETS.items():
        print(f'  {k}: {v}')


def parse_power_input(s: str):
    """Parse a user power input string and return kW as float.

    Behavior:
    - blank/empty -> return None (no scaling)
    - bare number (e.g. '6') -> interpret as MW (6 -> 6000 kW)
    - supports suffixes: W, kW, MW, GW (case-insensitive). Examples:
        '6000' -> 6000.0 (if user types raw number with suffix omitted treat as MW)
        '6' -> 6000.0 (MW default for bare number)
        '6MW' -> 6000.0
        '6000kW' -> 6000.0
        '6e3' -> 6000.0 (scientific notation allowed)
    - commas are ignored
    """
    if s is None:
        return None
    s = s.strip()
    if s == '':
        return None
    # remove commas and whitespace
    s2 = s.replace(',', '').replace(' ', '')
    # detect unit suffix
    unit = None
    for u in ('gw', 'mw', 'kw', 'w'):
        if s2.lower().endswith(u):
            unit = u
            num = s2[:-len(u)]
            break
    else:
        num = s2

    if num == '':
        raise ValueError('No numeric value provided')

    # parse numeric portion
    try:
        val = float(num)
    except Exception:
        raise

    # apply units: default for bare numbers is MW (per your request)
    if unit is None:
        # bare number -> treat as MW
        return float(val) * 1000.0
    unit = unit.lower()
    if unit == 'w':
        return float(val) / 1000.0
    if unit == 'kw':
        return float(val)
    if unit == 'mw':
        return float(val) * 1000.0
    if unit == 'gw':
        return float(val) * 1e6
    # fallback
    return float(val)


def coolprop_available():
    """Wrapper to the centrally-managed availability check in `env.py`.

    The env helper prints diagnostics and returns boolean.
    """
    return env_coolprop_available()


def run_steam_cycle(config: Optional[Dict] = None) -> Dict:
    """Run a simple smoke workflow for the steam cycle.

    Args:
        config: optional dict with keys used by the simple runner. If None, uses defaults and prompts.

    Returns:
        dict with keys: 'coolprop_ok' (bool) and 'config' (the configuration used)
    """
    if config is None:
        config = default_config()

    # Call SteamCycle's sanity function; it may return False but should not raise
    coolprop_ok = False
    try:
        coolprop_ok = SteamCycle.coolprop_available()
    except Exception:
        coolprop_ok = False

    # For now, simply return the status and used config so tests can inspect it
    result = {
        'coolprop_ok': bool(coolprop_ok),
        'config': config,
    }
    return result


def launch_builder():
    """Launch the interactive cycle builder wizard."""
    cycle_builder.run_builder_cli()


def _list_example_jsons(folder: str = 'examples'):
    import os
    js = []
    if not os.path.isdir(folder):
        return js
    for fn in sorted(os.listdir(folder)):
        if fn.lower().endswith('.json'):
            js.append(os.path.join(folder, fn))
    return js


def _select_files_menu(files: list) -> list:
    """Number files 1..n and allow the user to select single or CSV list (e.g., 1,3-5)."""
    if not files:
        print('No JSON examples found.')
        return []
    print('Available example JSONs:')
    for i, f in enumerate(files, start=1):
        print(f'  {i}) {f}')
    sel = input('Enter numbers (e.g. 1 or 1,3 or 2-4) or blank to cancel: ').strip()
    if not sel:
        return []
    picks = set()
    parts = [p.strip() for p in sel.split(',') if p.strip()]
    for p in parts:
        if '-' in p:
            lo, hi = p.split('-', 1)
            try:
                rlo = int(lo); rhi = int(hi)
            except Exception:
                continue
            for v in range(max(1, rlo), min(len(files), rhi) + 1):
                picks.add(v - 1)
        else:
            try:
                idx = int(p)
                if 1 <= idx <= len(files):
                    picks.add(idx - 1)
            except Exception:
                continue
    return [files[i] for i in sorted(picks)]


def _parse_numeric_selection(s: str, options: list) -> list:
    """Parse comma-separated numeric selection like '1' or '1,3' into option names.
    If the user typed names instead (contains letters), return the raw list of names.
    """
    if not s:
        return []
    s = s.strip()
    # If contains letters assume names provided
    if any(c.isalpha() for c in s):
        return [p.strip() for p in s.split(',') if p.strip()]
    picks = []
    for part in [p.strip() for p in s.split(',') if p.strip()]:
        try:
            idx = int(part)
        except Exception:
            continue
        if 1 <= idx <= len(options):
            name = options[idx - 1]
            if name not in picks:
                picks.append(name)
    return picks


def main_cli():
    """Interactive main menu: create new cycle or run existing JSONs."""
    print('Thermo_Sim main menu')
    while True:
        print('\nOptions:')
        print('  1) Create new cycle (builder)')
        print('  2) Run existing example cycles (examples/)')
        print('  3) View / edit runtime targets')
        print('  4) Manage reports (move existing reports / run cleanup)')
        print('  0) Quit')
        ch = input('Choose: ').strip()
        if ch == '1':
            # run builder and return a CycleBuilder instance
            builder = cycle_builder.run_builder_cli()
            if builder is None:
                print('Builder exited without a cycle')
                continue
            # after building, ask whether to run the simulation
            run_now = input('Run simulation for built cycle now? (y/N): ').strip().lower()
            if run_now == 'y':
                _PropsSI = PropsSI
                if _PropsSI is None:
                    print('CoolProp not available; cannot run simulation')
                    continue
                # Prompt for optional target power (blank => use runtime default)
                default_kW = RUNTIME_TARGETS.get('w_dot_net_kW')
                tgt = input(f'Enter target power (e.g. 6, 6000kW, 6MW) or blank to use default ({default_kW} kW), type "per-kg" for per-kg: ').strip()
                try:
                    if tgt == '':
                        # use runtime default
                        tgtv = float(default_kW)
                        print(f'Using runtime default target power: {tgtv:.3f} kW')
                    elif tgt.lower() in ('per-kg', 'perkg', 'none'):
                        tgtv = None
                        print('Requested per-kg results (no scaling).')
                    else:
                        tgtv = parse_power_input(tgt)
                        if tgtv is None:
                            print('No scaling selected.')
                        else:
                            # show kW and note when bare number assumed MW
                            stripped = tgt.replace(',', '').strip()
                            if stripped and (stripped[-1].isdigit() or stripped[-1] in '.eE') and not any(u in stripped.lower() for u in ('kw','mw','gw','w')):
                                print(f"Interpreting '{tgt}' as MW (default units). Using {tgtv:.3f} kW")
                            else:
                                print(f"Using target power: {tgtv:.3f} kW")
                except Exception:
                    print('Invalid power input; using runtime default')
                    tgtv = float(default_kW)
                res = builder.close_and_solve(_PropsSI, target_power_kW=tgtv)
                if not res.get('ok'):
                    print('Solve failed:', res.get('issues'))
                else:
                    print('Simulation report:')
                    from pprint import pprint
                    pprint(res['report'])
                    save = input('Save report JSON? (y/N): ').strip().lower()
                    if save == 'y':
                        # default to reports/ directory to avoid mixing reports with source/example files
                        default_reports_dir = 'reports'
                        import os
                        os.makedirs(default_reports_dir, exist_ok=True)
                        default_name = os.path.join(default_reports_dir, 'report.json')
                        fname = input(f'Filename (default {default_name}): ').strip() or default_name
                        try:
                            with open(fname, 'w') as f:
                                import json
                                json.dump(res['report'], f, indent=2)
                            print('Saved to', fname)
                        except Exception as e:
                            print('Save failed:', e)
        elif ch == '2':
            files = _list_example_jsons('examples')
            picks = _select_files_menu(files)
            if not picks:
                continue
            for fn in picks:
                print('Running', fn)
                try:
                    import json
                    with open(fn, 'r') as f:
                        data = json.load(f)
                    b = cycle_builder.CycleBuilder.from_dict(data)
                    _PropsSI = PropsSI
                    if _PropsSI is None:
                        print('CoolProp not available; cannot run simulation')
                        break
                    default_kW = RUNTIME_TARGETS.get('w_dot_net_kW')
                    tgt = input(f'Enter target power for this run (e.g. 6, 6000kW, 6MW; blank uses default {default_kW} kW, type "per-kg" for per-kg): ').strip()
                    try:
                        if tgt == '':
                            tgtv = float(default_kW)
                            print(f'Using runtime default target power: {tgtv:.3f} kW')
                        elif tgt.lower() in ('per-kg', 'perkg', 'none'):
                            tgtv = None
                            print('Requested per-kg results (no scaling).')
                        else:
                            tgtv = parse_power_input(tgt)
                            if tgtv is None:
                                print('No scaling selected.')
                            else:
                                stripped = tgt.replace(',', '').strip()
                                if stripped and (stripped[-1].isdigit() or stripped[-1] in '.eE') and not any(u in stripped.lower() for u in ('kw','mw','gw','w')):
                                    print(f"Interpreting '{tgt}' as MW (default units). Using {tgtv:.3f} kW")
                                else:
                                    print(f"Using target power: {tgtv:.3f} kW")
                    except Exception:
                        print('Invalid power input; using runtime default')
                        tgtv = float(default_kW)
                    res = b.close_and_solve(_PropsSI, tgtv)
                    if not res.get('ok'):
                        print('Run failed:', res.get('issues'))
                    else:
                        from pprint import pprint
                        pprint(res['report'])
                        import os
                        reports_dir = 'reports'
                        os.makedirs(reports_dir, exist_ok=True)
                        base = os.path.basename(fn)
                        outname = os.path.join(reports_dir, base.rsplit('.', 1)[0] + '_report.json')
                        with open(outname, 'w') as f:
                            import json
                            json.dump(res['report'], f, indent=2)
                        print('Saved report to', outname)
                except Exception as e:
                    print('Error running', fn, e)
            # After running selected examples, offer to run the sweep tool
            try:
                run_sweep = input('\nRun sweep and plot tool now for example cases? (y/N): ').strip().lower()
                if run_sweep == 'y':
                    import sys
                    # collect a few simple sweep options
                    pb = input('Boiler pressure points (blank=default): ').strip()
                    tsh = input('Superheat points (blank=default): ').strip()
                    # show the catalog so the user can pick numbers
                    outputs_catalog = [
                        'Q_fuel_req_kW', 'm_dot_req',
                        'eta_u_nom', 'Q_fuel_kW',
                        'm_dot_kg_s', 'eta_u_scaled',
                        'W_out_kW', 'W_out_req_kW',
                    ]
                    print('\nAvailable outputs to plot:')
                    for i, name in enumerate(outputs_catalog, start=1):
                        print(f' {i:2d}) {name}')
                    outputs = input('Outputs to plot (comma-separated, blank=eta_u_scaled). You can enter numbers (e.g. 1 or 1,3) or names: ').strip()
                    # If the user provided a numeric selection like '1' or '1,3', translate to names
                    if outputs and not any(c.isalpha() for c in outputs):
                        parsed = _parse_numeric_selection(outputs, outputs_catalog)
                        if parsed:
                            outputs = ','.join(parsed)
                    open_plots = input('Open plots after generation? (y/N): ').strip().lower()
                    args = []
                    if pb:
                        args += ['--pb-points', pb]
                    if tsh:
                        args += ['--tsh-points', tsh]
                    if outputs:
                        args += ['--outputs', outputs]
                    if open_plots == 'y':
                        args += ['--open']
                    # launch using the same Python interpreter so venv is used
                    cmd = f"\"{sys.executable}\" examples/sweep_and_plot.py {' '.join(args)}"
                    print('Launching sweep tool:', cmd)
                    # run in a terminal so users can see output; non-blocking
                    try:
                        from subprocess import run
                        # run and wait so control returns to the menu when sweep finishes
                        run(cmd, shell=True)
                    except Exception:
                        # fallback: run and wait (may block)
                        import os
                        os.system(cmd)
            except Exception:
                # ignore sweep launcher errors and continue
                pass
        elif ch == '3':
            _edit_runtime_targets()
        elif ch == '4':
            # Reports management submenu
            print('\nReports manager:')
            print('  1) Move existing report files into reports/manual/')
            print('  2) Cleanup old reports (manual run)')
            print('  0) Back')
            rch = input('Choose: ').strip()
            if rch == '1':
                # move files into reports/manual/
                import glob, shutil, os
                reports_manual = os.path.join('reports', 'manual')
                os.makedirs(reports_manual, exist_ok=True)
                moved = []
                # find JSON report files in examples/ and repository root
                patterns = ['examples/*_report.json', '*_report.json']
                for pat in patterns:
                    for fn in glob.glob(pat):
                        # skip reports already in reports/
                        if os.path.commonpath([os.path.abspath(fn), os.path.abspath(reports_manual)]) == os.path.abspath(reports_manual):
                            continue
                        try:
                            base = os.path.basename(fn)
                            dst = os.path.join(reports_manual, base)
                            shutil.move(fn, dst)
                            moved.append(dst)
                        except Exception as e:
                            print('Failed to move', fn, e)
                if moved:
                    print('Moved reports:')
                    for m in moved:
                        print(' ', m)
                else:
                    print('No report files found to move.')
            elif rch == '2':
                # cleanup routine: ask user for age threshold and delete older files
                import os, time, glob
                thresh_days = input('Delete reports older than how many days? [365]: ').strip()
                try:
                    days = int(thresh_days) if thresh_days else 365
                except Exception:
                    days = 365
                cutoff = time.time() - days * 86400
                reports_root = 'reports'
                removed = []
                for fn in glob.glob(os.path.join(reports_root, '**', '*.json'), recursive=True):
                    try:
                        if os.path.getmtime(fn) < cutoff:
                            os.remove(fn)
                            removed.append(fn)
                    except Exception:
                        pass
                if removed:
                    print('Removed reports:')
                    for r in removed:
                        print(' ', r)
                else:
                    print('No reports older than', days, 'days were found.')
            else:
                continue
        elif ch == '0':
            print('Goodbye')
            break
        else:
            print('Unknown choice')


if __name__ == '__main__':
    main_cli()
