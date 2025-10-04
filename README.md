# Thermo_Sim — Steam cycle builder & solver

Thermo_Sim is an educational tool to assemble simple steam cycles (Rankine, reheat, regenerative) and run a pragmatic solver that uses CoolProp for thermophysical properties.

## Contents (updated)

- `SteamCycle.py` — thermodynamic primitives (property wrappers, pump/turbine helpers, boiler/condenser, closed-FWH helper).
- `cycle_builder.py` — programmatic `CycleBuilder` and a text-based wizard; supports batch mode: `python cycle_builder.py examples/<cycle.json> [target_kW]`.
- `main.py` — interactive launcher for the text-based builder.
- `env.py` — centralized CoolProp (`PropsSI`) access and availability helper.
- `examples/` — example cycle JSONs and sample runner (`examples/run_sample_cycle.py`).
 - `examples/` — example cycle JSONs and sample runner (`examples/run_sample_cycle.py`) and sweep tools (`examples/sweep_and_plot.py`).
- `reports/` — generated JSON/text reports from sample runs.
- `tests/` — test harness and pytest tests (`tests/TestShell.py`, `tests/test_env.py`).

## Requirements

- Python 3.10+ (a virtual environment is recommended)
- See `requirements.txt` for Python packages; current entries include CoolProp, numpy, matplotlib, fastapi, and uvicorn.

## Quick start (Windows PowerShell)

Use the repository venv Python directly. Example commands (PowerShell):

```powershell
# Create a venv (if you haven't already)
python -m venv .venv

# Install requirements into the venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt

# Run all pytest tests
& '.\.venv\Scripts\python.exe' -m pytest -q

# Batch-run a cycle from the examples and create a report
& '.\.venv\Scripts\python.exe' cycle_builder.py examples/rankine_simple.json 5000

# Launch interactive builder
& '.\.venv\Scripts\python.exe' main.py

# Run the sample runner which produces a report in reports/
& '.\.venv\Scripts\python.exe' examples/run_sample_cycle.py
```

If CoolProp is missing, the installer above will add it. The code centralizes CoolProp access in `env.py` so modules use `env.PropsSI` and `env.coolprop_available()`.

## Examples

- `examples/rankine_simple.json` — pump → boiler → turbine → condenser. Run with a 5000 kW target to compute m_dot and energetics.
- `examples/reheat_closedfwh.json` — pump + boiler + two-stage turbine + reheater + closed feedwater heater + condenser.
 - `examples/cog_basic.json`, `examples/cog_reheat.json`, `examples/cog_regen_fwh.json` — cogeneration example cases used by the sweep tool.
 - `examples/sweep_and_plot.py` — sweep and contour plotting tool. Supports multi-dimensional scans (new `--scan` option), selectable outputs, and an optional `--open` flag to open generated plots on Windows.

## Cycle JSON schema (basic)

Top-level:
```
{
  "components": [
    { "type": "Boiler", "params": { ... } },
    { "type": "Turbine", "params": { ... } },
    ...
  ]
}
```

Gadget names supported:
- `Boiler`, `Turbine`, `Reheater`, `Pump`, `Condenser`, `OpenFWH`, `ClosedFWH`, `Mixer`, `ProcessLoad`

Minimal params (examples):
- Boiler: `{ "P": <MPa>, "T": <K>, "eta": 0.9 }`
- Turbine: `{ "P_out": <MPa>, "eta": 0.88 }`
- Condenser: `{ "P": <MPa> }`
- Pump: `{ "P_in": <MPa>, "P_out": <MPa>, "eta": 0.85, "T": <K> }`
- ClosedFWH: either enthalpy-based `{ "h_fw_in_kJkg":…, "h_fw_out_kJkg":…, "stage": <int>, "P_fwh_MPa":… }` or temperature-based `{ "T_fw_in_K":…, "T_fw_out_K":…, "stage": <int>, "P_fwh_MPa":… }`

Note: the example JSONs use Kelvin for temperatures. The interactive builder accepts temperatures entered in °C and will convert them to Kelvin automatically (it will show units/hints during prompts).

## Sweep tool updates

`examples/sweep_and_plot.py` was extended to support flexible scans and selectable outputs. Key points:
- Use `--pb-points` and `--tsh-points` for simple boiler pressure and superheat grids (backwards-compatible).
- New: `--scan` accepts repeated entries of the form `Component.Param,start,end,points`. Example:

  --scan "Boiler.P,6,15,6" --scan "Boiler.T,450,540,6"

  This creates a 6x6 grid sweeping Boiler.P from 6 to 15 (MPa) and Boiler.T from 450 to 540 °C.
- New: `--outputs` lets you select which result columns to contour/plot (comma-separated). Default is `eta_u_scaled`.
- New: `--open` will attempt to open saved PNG files on Windows after generation.

The sweep tool still writes CSV and JSON summaries to `examples/sweep_outputs/` and produces PNG contour/line plots for the requested outputs.

## Current limitations

- The builder currently applies a simple linear interpretation of the components. The physical loop ordering is turbine → condenser → pump → boiler; the builder expects Pump before Boiler in the JSON for now. I can change this to accept arbitrary order and auto-assemble the loop if you want.
- Solver fallbacks: if CoolProp queries for saturated liquid enthalpy fail, the solver uses conservative fallbacks and emits a warning. This keeps the solver robust during development.
- Closed-FWH: the solver computes a feedwater heater extraction fraction when adequate inputs are supplied. Prefer enthalpy-based inputs for deterministic results.

## Testing and CI notes

- A lightweight pytest test is provided at `tests/test_env.py`. It performs a quick `PropsSI` sanity check and is written to skip if CoolProp is not installed so CI doesn't fail when CoolProp is intentionally absent. Use `& '.\.venv\Scripts\python.exe' -m pytest -q` to run tests locally.

## User manual

See `USER_MANUAL.md` for a short user manual and examples (quick start, interactive workflow, JSON schema reference, and troubleshooting).

If you'd like, I can add a short example screenshot, CI workflow, or further split the builder into UI vs solver modules.
