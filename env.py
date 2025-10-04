"""
Environment helpers: centralize access to CoolProp PropsSI and a single availability check.

Other modules should import PropsSI and call coolprop_available() from here to avoid
duplicate availability checks and inconsistent behavior across modules.
"""
from typing import Optional

try:
    from CoolProp.CoolProp import PropsSI  # type: ignore
except Exception:
    PropsSI = None


def coolprop_available() -> bool:
    """Return True if CoolProp is importable and a simple call succeeds.

    Uses a conservative test: saturation pressure at 100°C (373.15 K).
    Prints a short message for diagnostics and returns boolean.
    """
    if PropsSI is None:
        print("CoolProp not available. Install with: pip install CoolProp")
        return False
    try:
        p_sat = PropsSI('P', 'T', 373.15, 'Q', 1, 'Water')
        print(f"CoolProp OK — saturation pressure at 100 °C is {p_sat/1e5:.3f} bar")
        return True
    except Exception as e:
        print("CoolProp imported but call failed:", e)
        return False
