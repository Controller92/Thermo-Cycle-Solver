"""Run a sample Rankine cycle programmatically to exercise close_and_solve.

This script builds a simple Boiler -> Turbine -> Condenser -> Pump sequence with
reasonable default parameters and calls close_and_solve twice:
 - once without scaling (per-kg results)
 - once with scaling to a small power target (e.g., 6000 kW)

It prints the reports for quick inspection.
"""
from pprint import pprint
import json
import os
import sys

# Make sure the project root is importable when running this script directly
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cycle_builder import CycleBuilder

# reasonable sample cycle
cb = CycleBuilder()
cb.add('Boiler', {'P': 8.0, 'T': 813.15, 'eta': 0.9})   # 8 MPa, 540 C
cb.add('Turbine', {'P_out': 1.0, 'eta': 0.88})           # first stage to 1 MPa
cb.add('Turbine', {'P_out': 0.01, 'eta': 0.88})          # second stage to condenser
cb.add('Condenser', {'P': 0.01})                        # condenser at 10 kPa
cb.add('Pump', {'P_in': 0.01, 'P_out': 8.0, 'eta': 0.85, 'T': 293.15})

print('Built sample cycle:')
for i, c in enumerate(cb.list_components()):
    print(i, c['type'], c['params'])

# try close (per-kg)
print('\nRunning close (per-kg)')
res = cb.close_and_solve(None, target_power_kW=None)
if not res.get('ok'):
    print('Close failed:', res.get('issues'))
else:
    pprint(res['report'])

# now scale to a small electric target to exercise scaling
print('\nRunning close & solve (scale to 6000 kW)')
res2 = cb.close_and_solve(None, target_power_kW=6000)
if not res2.get('ok'):
    print('Solve failed:', res2.get('issues'))
else:
    pprint(res2['report'])
    # save a JSON report for convenience
    with open('sample_cycle_report.json', 'w') as f:
        json.dump(res2['report'], f, indent=2)
    print('\nSaved scaled report to sample_cycle_report.json')
