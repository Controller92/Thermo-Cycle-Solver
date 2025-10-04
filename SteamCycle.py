"""
Steam cycle tools for Design Project I.
Build the program function-by-function. Start: imports and global variables.
"""

import numpy as np

# Try to import CoolProp and provide a friendly alias `fcoolprop` (per your request)
try:
    import CoolProp.CoolProp as fcoolprop
except Exception as e:
    fcoolprop = None

# Global targets / requirements (units are noted)
STEAM_TEMP_C = 130            # Target steam temperature in degrees Celsius
STEAM_TEMP_K = STEAM_TEMP_C + 273.15  # Kelvin
STEAM_POWER_MAX_kW = 30000    # Maximum steam thermal power / heat rate in kW (30 MJ/s)
W_DOT_NET_kW = 6000          # Required net electric power output in kW (6 MW)

# Additional useful globals
R_WATER = 461.5  # J/(kg K) placeholder for water gas-constant if needed (rarely used)

# Notes: We'll use CoolProp functions (e.g., PropsSI) via `fcoolprop` when available.


def coolprop_available():
    """Return True if CoolProp was imported successfully and basic calls work."""
    if fcoolprop is None:
        print("CoolProp not available. Install with: pip install CoolProp")
        return False
    try:
        # Quick sanity check: saturation pressure at STEAM_TEMP_C (dew/liq at 130C)
        p_sat = fcoolprop.PropsSI('P', 'T', STEAM_TEMP_K, 'Q', 1, 'Water')
        print(f"CoolProp OK — saturation pressure at {STEAM_TEMP_C} °C is {p_sat/1e5:.3f} bar")
        return True
    except Exception as e:
        print("CoolProp imported but call failed:", e)
        return False


if __name__ == '__main__':
    print('Module loaded. Run functions from this module to stepwise build the model.')
    coolprop_available()
