#!/usr/bin/env python3
"""Move existing *_report.json files from root and examples/ into reports/manual/.
Prints moved files.
"""
import glob
import os
import shutil

reports_manual = os.path.join('reports', 'manual')
os.makedirs(reports_manual, exist_ok=True)
patterns = ['examples/*_report.json', '*_report.json']
moved = []
for pat in patterns:
    for fn in glob.glob(pat):
        # skip if already in reports_manual
        try:
            if os.path.commonpath([os.path.abspath(fn), os.path.abspath(reports_manual)]) == os.path.abspath(reports_manual):
                continue
        except Exception:
            pass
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
