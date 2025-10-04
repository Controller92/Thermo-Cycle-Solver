"""
Main runner for the Steam cycle project.
Provides run_steam_cycle(config=None) which accepts a dict of inputs for automated tests
or prompts the user interactively when run without config.
"""
from typing import Optional, Dict

import numpy as np

try:
    from CoolProp.CoolProp import PropsSI
except Exception:
    PropsSI = None

import SteamCycle
import cycle_builder

# Global targets / requirements (units are noted)
STEAM_TEMP_C = 130            # Target steam temperature in degrees Celsius
STEAM_TEMP_K = STEAM_TEMP_C + 273.15  # Kelvin
STEAM_POWER_MAX_kW = 30000    # Maximum steam thermal power / heat rate in kW (30 MJ/s)
W_DOT_NET_kW = 6000          # Required net electric power output in kW (6 MW)


def default_config() -> Dict:
    """Return a default configuration dict for early testing.
    Tests can supply their own dicts.
    """
    return {
        'steam_temp_c': STEAM_TEMP_C,
        'steam_temp_k': STEAM_TEMP_K,
        'steam_power_max_kW': STEAM_POWER_MAX_kW,
        'w_dot_net_kW': W_DOT_NET_kW,
    }


def coolprop_available():
    """Return True if CoolProp is available and a basic call works.

    This lives in `main` now because it's part of program setup rather than core
    thermodynamic functions.
    """
    if PropsSI is None:
        print("CoolProp not available. Install with: pip install CoolProp")
        return False
    try:
        p_sat = PropsSI('P', 'T', STEAM_TEMP_K, 'Q', 1, 'Water')
        print(f"CoolProp OK — saturation pressure at {STEAM_TEMP_C} °C is {p_sat/1e5:.3f} bar")
        return True
    except Exception as e:
        print("CoolProp imported but call failed:", e)
        return False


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


if __name__ == '__main__':
    res = run_steam_cycle()
    print('Run result:', res)
