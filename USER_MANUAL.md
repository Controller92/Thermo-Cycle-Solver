# Thermo_Sim — User Manual (short)

This short manual explains how to get started, the interactive workflow, the JSON schema used for batch runs, and quick troubleshooting tips.

## 1) Quick setup

1. Create and activate a virtual environment (Windows PowerShell):

```powershell
python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
```

2. Run the sample scripts and tests:

```powershell
& '.\.venv\Scripts\python.exe' -m pytest -q
& '.\.venv\Scripts\python.exe' examples/run_sample_cycle.py
```

The sample runner writes a JSON report into `reports/`.

## 2) Interactive builder (text wizard)

Launch the interactive builder:

```powershell
& '.\.venv\Scripts\python.exe' main.py
```

Flow summary:
- You can `add` components (Boiler, Turbine, Pump, Condenser, Reheater, OpenFWH, ClosedFWH, Mixer, ProcessLoad).
- When adding, the wizard prompts per-parameter with unit hints and realistic defaults.
- You may cancel input at any time (the wizard supports cancel) and the builder will return to the main menu.
- Use `list` to view the current component chain and `remove <index>` to remove a component.
- When ready, `close` or `solve` to run a non-fatal quick solve or a full solve respectively. `solve` accepts an optional target power (kW) to scale flows.
- The builder prints an ASCII diagram of the assembled chain before attempting solves.

## 3) Batch runs with JSON

Place or edit a JSON file in `examples/` following the schema below and run:

```powershell
& '.\.venv\Scripts\python.exe' cycle_builder.py examples/your_cycle.json [target_kW]
```

Minimal JSON structure:

```json
{
  "components": [
    { "type": "Boiler", "params": { "P": 8.0, "T": 813.15 } },
    { "type": "Turbine", "params": { "P_out": 0.5, "eta": 0.88 } },
    { "type": "Condenser", "params": { "P": 0.01 } },
    { "type": "Pump", "params": { "P_in": 0.01, "P_out": 8.0, "eta": 0.85 } }
  ]
}
```

Notes:
- Temperatures in example JSONs use Kelvin. The interactive builder accepts °C (shows unit hints) and converts to Kelvin for internal storage.
- Pressures are MPa in JSON examples.

## 4) Troubleshooting

- "PropsSI not available" or similar: ensure CoolProp is installed in the venv. Run:

```powershell
& '.\.venv\Scripts\python.exe' -m pip install CoolProp
```

- If a pump or turbine input is rejected as two-phase: make sure the inlet state is single-phase liquid for pumps and single-phase (or superheated) for turbines. The solver enforces these safety checks.

- If saturation property queries fail, the solver has conservative fallbacks and will warn but attempt to continue.

## 5) Developer notes

- `env.py` centralizes CoolProp availability (`env.coolprop_available()`) and provides `env.PropsSI` to the rest of the code. Prefer `env.PropsSI` in new modules.
- `SteamCycle.py` contains thermodynamic primitives. `cycle_builder.py` contains the interactive wizard and solver orchestration.

## 7) Sweep & plot tool (multi-dimensional scans)

We added `examples/sweep_and_plot.py` to help explore design tradeoffs and produce porkchop/contour plots. It supports both simple and advanced usage:

Simple (backwards-compatible):

```powershell
& '.\.venv\Scripts\python.exe' examples/sweep_and_plot.py --pb-points 6 --tsh-points 6
```

Advanced (multi-dimensional scans):

--scan accepts repeated values in the form `Component.Param,start,end,points`.

Example: sweep Boiler pressure (MPa) and superheat (°C) with 6 points each:

```powershell
& '.\.venv\Scripts\python.exe' examples/sweep_and_plot.py --scan "Boiler.P,6,15,6" --scan "Boiler.T,450,540,6"
```

Selecting outputs to plot: use `--outputs` with a comma-separated list of result keys. Available keys include `eta_u_scaled`, `eta_u_nom`, `Q_fuel_req_kW`, `W_out_kW`, `m_dot_req`, etc. Default is `eta_u_scaled`.

```powershell
& '.\.venv\Scripts\python.exe' examples/sweep_and_plot.py --scan "Boiler.P,6,15,6" --scan "Boiler.T,450,540,6" --outputs eta_u_scaled,Q_fuel_req_kW
```

Open plots after generation (Windows-only convenience):

```powershell
& '.\.venv\Scripts\python.exe' examples/sweep_and_plot.py --pb-points 4 --tsh-points 4 --open
```

Outputs are written to `examples/sweep_outputs/` as CSV, JSON, and PNG files. The tool prints progress and skips invalid grid points (e.g., points where the solver fails due to two-phase inlets or invalid states).

## 6) Want more?

If you'd like I can:
- Add CI configuration that installs CoolProp and runs the full test suite.
- Produce a short video or animated GIF of the interactive builder.
- Split the builder into UI vs solver modules for clearer separation.

If you want any of these, tell me which and I'll implement it next.
