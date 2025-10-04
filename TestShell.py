
# ----------------- SteamCycle module quick-check -----------------

def test_steamcycle_module():
    """Smoke test for SteamCycle.py:
    - import the module
    - check required globals exist and have the expected values
    - call coolprop_available() (must not raise)
    """
    print('\nRunning SteamCycle smoke-test...')
    try:
        import SteamCycle
    except Exception as e:
        raise ImportError("Failed to import SteamCycle module:") from e

    # Check globals
    assert hasattr(SteamCycle, 'STEAM_TEMP_C'), 'STEAM_TEMP_C missing'
    assert hasattr(SteamCycle, 'STEAM_TEMP_K'), 'STEAM_TEMP_K missing'
    assert hasattr(SteamCycle, 'STEAM_POWER_MAX_kW'), 'STEAM_POWER_MAX_kW missing'
    assert hasattr(SteamCycle, 'W_DOT_NET_kW'), 'W_DOT_NET_kW missing'

    # Validate expected values (allow float tolerances)
    assert abs(SteamCycle.STEAM_TEMP_C - 130.0) < 1e-6, f"Unexpected STEAM_TEMP_C: {SteamCycle.STEAM_TEMP_C}"
    assert abs(SteamCycle.STEAM_TEMP_K - (SteamCycle.STEAM_TEMP_C + 273.15)) < 1e-8, "STEAM_TEMP_K mismatch"
    assert abs(SteamCycle.STEAM_POWER_MAX_kW - 30000.0) < 1e-6, f"Unexpected STEAM_POWER_MAX_kW: {SteamCycle.STEAM_POWER_MAX_kW}"
    assert abs(SteamCycle.W_DOT_NET_kW - 6000.0) < 1e-6, f"Unexpected W_DOT_NET_kW: {SteamCycle.W_DOT_NET_kW}"

    # Call the sanity function; it may return False if CoolProp missing, but must not raise
    try:
        ok = SteamCycle.coolprop_available()
    except Exception as e:
        raise AssertionError('coolprop_available() raised an exception') from e

    print('SteamCycle smoke-test passed. CoolProp available:', bool(ok))
    return True
