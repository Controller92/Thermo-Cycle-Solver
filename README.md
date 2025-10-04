# Thermo_Sim — Steam cycle builder & solver

A small educational tool to assemble simple steam cycles (Rankine, reheat, regenerative) and run a pragmatic solver that uses CoolProp for thermophysical properties.

## Contents

- `SteamCycle.py` — thermodynamic primitives (property wrappers, pump/turbine helpers, boiler/condenser, closed-FWH helper).
- `cycle_builder.py` — programmatic `CycleBuilder` and a text-based wizard; supports batch mode: `python cycle_builder.py cycle.json [target_kW]`.
- `TestShell.py` — quick test harness exercising primitives and the builder.
- Example cycle configs: `rankine_simple.json`, `reheat_closedfwh.json`.

## Requirements

- Python 3.10+ (a venv is recommended)
- CoolProp, numpy, matplotlib

Optional (for GUI prototype):
- Node.js + npm (for React frontend)

## Quick start (Windows PowerShell)

Use the repository venv Python directly, e.g.:

# Run tests
& '.\.venv\Scripts\python.exe' TestShell.py

# Batch-run a cycle and create report
& '.\.venv\Scripts\python.exe' cycle_builder.py rankine_simple.json 5000

# Launch interactive builder
& '.\.venv\Scripts\python.exe' main.py

If CoolProp is missing, install dependencies into the venv:

& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt

## Examples

- `rankine_simple.json` — pump → boiler → turbine → condenser. Run with a 5000 kW target to compute m_dot and energetics.
- `reheat_closedfwh.json` — pump + boiler + two-stage turbine + reheater + closed feedwater heater + condenser.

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

## Current limitations

- The builder currently applies a simple linear interpretation of the components. The physical loop ordering is turbine → condenser → pump → boiler; the builder expects Pump before Boiler in the JSON for now. I can change this to accept arbitrary order and auto-assemble the loop if you want.
- Solver fallbacks: if CoolProp queries for saturated liquid enthalpy fail, the solver uses conservative fallbacks and emits a warning. This keeps the solver robust during development.
- Closed-FWH: the solver computes a feedwater heater extraction fraction when adequate inputs are supplied. Prefer enthalpy-based inputs for deterministic results.

## Next steps (suggested)

- Add `requirements.txt` (done).
- Add sample README examples and screenshots.
- Optionally scaffold a React + FastAPI GUI for drag/drop cycle building.

If you'd like, I can also add a minimal `requirements.txt` and run a quick smoke test.
