"""Run a few cogeneration case examples and print summary metrics.

This script will:
- load three example cycles (basic, reheat, regenerative FWH)
- solve each scaled to provide 6 MW electric output (if possible)
- print per-case summaries including m_dot, Q_in, W_out, thermal efficiency
- estimate whether process heat (30 MJ/s = 30000 kW) can be met from cycle waste heat (Q_rejected) + extracted heater power

Note: This is a heuristic check to exercise the code, not a full thermoeconomic analysis.
"""
import json
from pprint import pprint
import os

import os
import sys

# Ensure project root is importable when running this script directly
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cycle_builder import CycleBuilder
from env import PropsSI

CASES = [
    ('Basic', 'examples/cog_basic.json'),
    ('Reheat', 'examples/cog_reheat.json'),
    ('RegenFWH', 'examples/cog_regen_fwh.json'),
]

TARGET_POWER_kW = 6000.0
PROCESS_HEAT_kW = 30000.0  # 30 MJ/s

for name, fn in CASES:
    print('\n===', name, '===')
    with open(fn, 'r') as f:
        data = json.load(f)
    cb = CycleBuilder.from_dict(data)
    # run solver scaled to TARGET_POWER_kW
    res = cb.close_and_solve(PropsSI, TARGET_POWER_kW)
    if not res.get('ok'):
        print('Solve failed:', res.get('issues'))
        continue
    rpt = res['report']
    per = rpt['per_kg']
    summ = rpt['summary']
    pprint({'m_dot_kg_s': summ.get('m_dot_kg_s'), 'Q_in_kW': summ.get('Q_in_kW'), 'W_out_kW': summ.get('W_out_kW'), 'thermal_eff': summ.get('thermal_efficiency')})
    # Heuristic: can process heat be met from Q_rejected + available extractions?
    q_rej_total_kW = summ.get('Q_in_kW') - summ.get('W_out_kW') if summ.get('Q_in_kW') and summ.get('W_out_kW') else None
    extractions = per.get('extractions', [])
    ext_Q_kW = 0.0
    for ex in extractions:
        # if the closed FWH provides a 'h_cond_kJkg' we can treat that as available process energy per kg
        y = ex.get('y_per_feed_kg_per_kg')
        if y is None:
            continue
        # convert to kg/s using m_dot
        m_dot = summ.get('m_dot_kg_s', 0.0)
        # per-kg available enthalpy difference: (h_fw_out - h_cond) approximated by h_fw_out - h_cond_kJkg
        h_fw_out = ex.get('h_fw_out_kJkg') or 0.0
        h_cond = ex.get('h_cond_kJkg') or 0.0
        ext_Q_kW += y * m_dot * max(0.0, (h_fw_out - h_cond))
    print('Waste heat available (approx):', q_rej_total_kW, 'kW')
    print('Extraction heat (approx):', ext_Q_kW, 'kW')
    available = (q_rej_total_kW or 0.0) + ext_Q_kW
    print('Total available for process:', available, 'kW')
    if available >= PROCESS_HEAT_kW:
        print('Process heat requirement CAN be met from cycle outputs (approx)')
    else:
        print('Process heat requirement NOT met; additional boiler duty required')
    # Compute required mass flow to meet both process heat and power simultaneously
    q_in_per_kg = None
    net_work_per_kg = None
    try:
        # derive per-kg numbers
        m_dot_current = summ.get('m_dot_kg_s')
        q_in_per_kg = summ.get('Q_in_kW') / m_dot_current
        net_work_per_kg = summ.get('W_out_kW') / m_dot_current
        # m_dot required to meet power=TARGET_POWER_kW
        m_dot_for_power = TARGET_POWER_kW / net_work_per_kg
        # m_dot required to meet process heat = PROCESS_HEAT_kW using (q_in - net_work)
        denom = (q_in_per_kg - net_work_per_kg)
        if denom <= 0:
            m_dot_for_process = float('inf')
        else:
            m_dot_for_process = PROCESS_HEAT_kW / denom
        m_dot_req = max(m_dot_for_power, m_dot_for_process)
        W_out_at_req = net_work_per_kg * m_dot_req
        Q_in_at_req = q_in_per_kg * m_dot_req
        print('\nMass flow tradeoffs:')
        print(' m_dot for power only:', f'{m_dot_for_power:.3f}', 'kg/s')
        print(' m_dot for process only:', f'{m_dot_for_process:.3f}', 'kg/s')
        print(' m_dot required to meet both (max):', f'{m_dot_req:.3f}', 'kg/s')
        print(' Resulting W_out at that m_dot:', f'{W_out_at_req:.0f}', 'kW')
        print(' Resulting Q_in at that m_dot:', f'{Q_in_at_req:.0f}', 'kW')
        if W_out_at_req >= TARGET_POWER_kW:
            print(' If scaled to meet process heat, the plant would produce at least the required electrical power (excess can be exported).')
        else:
            print(' Even scaled for process heat, the plant would not meet the electrical demand simultaneously. Consider redesign.')
    except Exception:
        pass
    outname = fn.rsplit('.', 1)[0] + f'_report_{int(TARGET_POWER_kW)}kW.json'
    with open(outname, 'w') as f:
        json.dump(rpt, f, indent=2)
    print('Saved report to', outname)
