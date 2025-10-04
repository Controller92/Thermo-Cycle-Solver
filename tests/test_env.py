import pytest


def test_coolprop_available_and_propssi():
    import env

    if env.PropsSI is None:
        pytest.skip("CoolProp not available in this environment; skipping PropsSI test")

    # Basic PropsSI sanity check: saturation pressure of water at 100 °C
    Psat = env.PropsSI('P', 'T', 373.15, 'Q', 0, 'Water')
    assert Psat > 1e5 - 1e4 and Psat < 1.2e5, f"Psat unexpected: {Psat}"
