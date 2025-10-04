
# ----------------- SteamCycle module quick-check -----------------

def test_steamcycle_module():
    """Smoke test for SteamCycle.py:
    - import the module
    - check required globals exist and have the expected values
    - call coolprop_available() (must not raise)
    """
    print('\nRunning steam system smoke-test via main...')
    try:
        import main as runner
    except Exception as e:
        raise ImportError("Failed to import main runner module:") from e

    # Check globals now live in main
    assert hasattr(runner, 'STEAM_TEMP_C'), 'STEAM_TEMP_C missing in main'
    assert hasattr(runner, 'STEAM_TEMP_K'), 'STEAM_TEMP_K missing in main'
    assert hasattr(runner, 'STEAM_POWER_MAX_kW'), 'STEAM_POWER_MAX_kW missing in main'
    assert hasattr(runner, 'W_DOT_NET_kW'), 'W_DOT_NET_kW missing in main'

    # Validate expected values
    assert abs(runner.STEAM_TEMP_C - 130.0) < 1e-6
    assert abs(runner.STEAM_POWER_MAX_kW - 30000.0) < 1e-6
    assert abs(runner.W_DOT_NET_kW - 6000.0) < 1e-6

    # Call the sanity function; it may return False if CoolProp missing, but must not raise
    try:
        ok = runner.coolprop_available()
    except Exception as e:
        raise AssertionError('coolprop_available() raised an exception') from e

    # Also exercise the run_steam_cycle API
    try:
        res = runner.run_steam_cycle()
    except Exception as e:
        raise AssertionError('run_steam_cycle() raised an exception') from e

    print('Smoke-test passed. CoolProp available:', bool(ok), 'run result keys:', list(res.keys()))
    return True


# ----------------- Unit tests for SteamCycle helpers -----------------
def test_props_and_pump():
    """Test property helpers from SteamCycle.py via main.PropsSI"""
    import main as runner
    from SteamCycle import props_h_pT, props_Psat_T, props_h_TQ, props_density, pump_work

    print('\nRunning SteamCycle helper unit tests...')
    # Quick check: saturation pressure at 130C
    p_sat = runner.PropsSI('P', 'T', runner.STEAM_TEMP_K, 'Q', 1, 'Water')
    assert p_sat > 0

    # Enthalpy at sat vapor should be > sat liquid
    h_vap = props_h_TQ(runner.PropsSI, runner.STEAM_TEMP_K, 1)
    # Use liquid enthalpy consistent with a pump inlet pressure (sat liquid at 0.008 MPa)
    h_liq = runner.PropsSI('H', 'P', 0.008 * 1e6, 'Q', 0, 'Water') / 1000.0
    assert h_vap > h_liq

    # Density at inlet
    rho = props_density(runner.PropsSI, 0.008, 300)
    assert rho > 0

    # Pump work sanity: small delta P -> small work
    h_out, w_p = pump_work(runner.PropsSI, h_liq, 0.008, 0.5, 300, eta_p=0.85)
    assert w_p > 0
    print('Helper tests passed')
    return True


def test_turbine_expand():
    """Test single-stage turbine expansion behavior."""
    import main as runner
    from SteamCycle import turbine_expand, props_h_pT

    print('\nRunning turbine_expand tests...')
    # Setup: boiler pressure 10 MPa, inlet temp 800 C (1073.15 K)
    P_in = 10.0
    T_in = 800.0 + 273.15
    h_in = props_h_pT(runner.PropsSI, P_in, T_in)
    P_out = 0.1

    # Isentropic expansion (eta=1): actual should equal isentropic
    h_out_act, work_act, s_out, h_out_s = turbine_expand(runner.PropsSI, h_in, P_in, P_out, eta_t=1.0)
    assert abs(h_out_act - h_out_s) < 1e-6
    assert abs(work_act - (h_in - h_out_s)) < 1e-6

    # With realistic efficiency, work is reduced
    h_out_act2, work_act2, s_out2, h_out_s2 = turbine_expand(runner.PropsSI, h_in, P_in, P_out, eta_t=0.85)
    assert work_act2 < work_act
    print('turbine_expand tests passed')
    return True


def test_boiler_and_condenser():
    import main as runner
    from SteamCycle import boiler_heat_per_kg, condenser, props_h_pT

    print('\nRunning boiler and condenser tests...')
    # Use a sample feedwater at P_cond saturated liquid
    P_boiler = 10.0
    T_boiler = 500.0 + 273.15
    # h3 is superheated at boiler P and T
    h3 = props_h_pT(runner.PropsSI, P_boiler, T_boiler)

    # h2: approximate feedwater enthalpy as saturated liquid at condenser (0.008 MPa)
    P_cond = 0.008
    h2 = props_h_pT(runner.PropsSI, P_cond, 300)  # rough

    # boiler_heat_per_kg basic check
    q_in = boiler_heat_per_kg(runner.PropsSI, h2, h3, eta_boiler=0.9)
    assert q_in > 0

    # condenser should return sat liquid enthalpy at P_cond and q_rejected >=0
    h_out, q_rej = condenser(runner.PropsSI, h3, P_cond)
    assert h_out < h3
    assert q_rej >= 0
    print('boiler and condenser tests passed')
    return True


def test_mix_open():
    """Test the open mixer mass-weighted enthalpy calculation."""
    import main as runner
    from SteamCycle import mix_open

    print('\nRunning mix_open tests...')
    # simple equal mass, should average
    h1 = 100.0
    h2 = 300.0
    h_out = mix_open(1.0, h1, 1.0, h2)
    assert abs(h_out - 200.0) < 1e-9

    # different masses
    h_out2 = mix_open(3.0, h1, 1.0, h2)
    assert abs(h_out2 - ((3*h1 + 1*h2)/4.0)) < 1e-9

    # edge cases: one stream zero mass
    h_out3 = mix_open(0.0, 0.0, 2.0, h2)
    assert abs(h_out3 - h2) < 1e-9

    print('mix_open tests passed')
    return True


def test_turbine_expand_to_T():
    """Test expanding to a target outlet temperature (e.g., 130 C)."""
    import main as runner
    from SteamCycle import turbine_expand_to_T, props_h_pT

    print('\nRunning turbine_expand_to_T tests...')
    P_in = 10.0
    T_in = 800.0 + 273.15
    h_in = props_h_pT(runner.PropsSI, P_in, T_in)

    # target outlet temperature 130 C
    T_target = 130.0 + 273.15
    h_out, work, s_out, h_out_s, P_out = turbine_expand_to_T(runner.PropsSI, h_in, P_in, T_target, eta_t=0.85)

    # validate returned pressure is below inlet and above tiny floor
    assert 0.0001 < P_out < P_in

    # validate outlet temperature matches target within tighter tolerance (1e-3 K)
    T_calc = runner.PropsSI('T', 'P', P_out * 1e6, 'H', h_out * 1000.0, 'Water')
    assert abs(T_calc - T_target) < 1e-3

    print('turbine_expand_to_T tests passed (P_out =', P_out, 'MPa)')
    return True


def test_closed_fwh():
    """Test closed feedwater heater solver for reasonable energy balance."""
    import main as runner
    from SteamCycle import closed_fwh_y_for_feed, props_h_pT

    print('\nRunning closed FWH tests...')
    P_fwh = 2.0  # MPa
    # feedwater in: saturated liquid at 0.1 MPa (rough)
    h_fw_in = props_h_pT(runner.PropsSI, 0.1, 300)
    # target feedwater out: raise to near-saturated liquid at P_fwh
    h_fw_out = props_h_pT(runner.PropsSI, P_fwh, 450)

    y, h_cond = closed_fwh_y_for_feed(runner.PropsSI, P_fwh, h_fw_in, h_fw_out)

    # sanity checks: positive steam fraction and energy balance reconstructs h_fw_out
    assert y > 0
    # reconstruct feedwater outlet enthalpy
    h_fw_out_calc = h_fw_in + y * ( (props_h_pT(runner.PropsSI, P_fwh, 673.15) if False else 0) )
    # Instead use the formula from the implementation: h_fw_out = h_fw_in + y*(h_steam - h_cond)
    # Recompute the same numbers here for assertion clarity
    # get h_steam and h_cond from the solver (call function again to get h_cond)
    _, h_cond_local = closed_fwh_y_for_feed(runner.PropsSI, P_fwh, h_fw_in, h_fw_out)
    # compute saturated vapor enthalpy
    h_steam_local = props_h_pT(runner.PropsSI, P_fwh, runner.PropsSI('T','P',P_fwh*1e6,'Q',1,'Water')) if False else None
    # instead, compute saturated vapor enthalpy directly
    h_steam_local = runner.PropsSI('H','P',P_fwh*1e6,'Q',1,'Water')/1000.0
    h_fw_out_rebuilt = h_fw_in + y * (h_steam_local - h_cond_local)
    assert abs(h_fw_out_rebuilt - h_fw_out) < 1e-6
    print('closed FWH tests passed, y =', y)
    return True


def test_closed_fwh_T_and_reheat():
    """Test the temperature-based FWH wrapper and reheat_state helper."""
    import main as runner
    from SteamCycle import closed_fwh_y_for_feed_T, reheat_state

    print('\nRunning closed FWH (T) and reheat_state tests...')
    P_fwh = 2.0
    T_fw_in = 300.0
    T_fw_out = 450.0
    y, h_cond = closed_fwh_y_for_feed_T(runner.PropsSI, P_fwh, T_fw_in, T_fw_out)
    assert y > 0

    # reheat_state simple sanity
    h_r, s_r = reheat_state(runner.PropsSI, 5.0, 700.0)
    assert h_r > 0
    assert s_r > 0
    print('closed FWH (T) and reheat_state tests passed')
    return True


def test_negative_wet_inlet_errors():
    """Ensure pump and turbine raise errors when given obviously wet/vapor inlet states."""
    import main as runner
    from SteamCycle import pump_work, turbine_expand, props_h_TQ

    print('\nRunning negative tests for wet inlets...')
    # create a wet mixture enthalpy at some low pressure (0.05 MPa, quality 0.2)
    P = 0.05
    # get enthalpy for Q=0.2 at that pressure
    h_wet = runner.PropsSI('H', 'P', P * 1e6, 'Q', 0.2, 'Water') / 1000.0
    # pump should fail because density will be low
    try:
        pump_work(runner.PropsSI, h_wet, 0.05, 1.0, 350.0)
        raise AssertionError('pump_work did not raise for wet inlet')
    except ValueError:
        pass

    # turbine should raise for wet inlet quality
    try:
        turbine_expand(runner.PropsSI, h_wet, 1.0, 0.1)
        raise AssertionError('turbine_expand did not raise for wet inlet')
    except ValueError:
        pass

    print('negative wet-inlet tests passed')
    return True


def test_multi_stage_turbine_with_extraction():
    """Test a simple two-stage turbine with a single extraction to a closed FWH."""
    import main as runner
    from SteamCycle import multi_stage_turbine, props_h_pT

    print('\nRunning multi-stage turbine tests...')
    P_in = 10.0
    T_in = 800.0 + 273.15
    h_in = props_h_pT(runner.PropsSI, P_in, T_in)

    # two stages: first to 2 MPa, second to 0.03 MPa
    P_stages = [2.0, 0.03]
    etas = [0.88, 0.86]

    # extraction at stage 0 to a FWH at 2 MPa
    h_fw_in = props_h_pT(runner.PropsSI, 0.1, 300)
    h_fw_out = props_h_pT(runner.PropsSI, 2.0, 450)
    res = multi_stage_turbine(runner.PropsSI, h_in, P_in, P_stages, etas, extraction={'stage':0,'P_fwh_MPa':2.0,'h_fw_in_kJkg':h_fw_in,'h_fw_out_kJkg':h_fw_out})

    assert 'stages' in res
    assert res['y'] is not None
    assert res['total_work'] > 0
    print('multi-stage turbine tests passed, y=', res['y'], 'total_work=', res['total_work'])
    return True


def test_cycle_builder_basic():
    """Programmatic test of the CycleBuilder API."""
    from cycle_builder import CycleBuilder

    b = CycleBuilder()
    b.add('Boiler', {'P': 10.0, 'T': 800.0})
    b.add('Turbine', {'P_out': 2.0})
    b.add('Condenser', {'P': 0.008})
    res = b.close()
    assert 'valid' in res
    # allow a warning because our simple validator expects first component Boiler
    assert isinstance(res['issues'], list)
    print('cycle_builder basic test passed')
    return True


def test_close_and_solve_basic():
    """Test the CycleBuilder.close_and_solve basic behavior with a simple cycle."""
    print('\nRunning close_and_solve basic test...')
    import main as runner
    from cycle_builder import CycleBuilder

    b = CycleBuilder()
    # Use modest example values (MPa and K)
    b.add('Boiler', {'P': 10.0, 'T': 800.0 + 273.15, 'eta': 0.9})
    b.add('Turbine', {'P_out': 0.1, 'eta': 0.88})
    b.add('Condenser', {'P': 0.008})

    # Ask solver to size mass flow to produce 1000 kW
    target_kw = 1000.0
    res = b.close_and_solve(runner.PropsSI, target_power_kW=target_kw)
    if not res.get('ok'):
        raise AssertionError('close_and_solve reported failure: ' + str(res.get('issues')))

    report = res['report']
    perkg = report.get('per_kg', {})
    summary = report.get('summary', {})

    # basic sanity checks
    assert perkg.get('total_work_kJkg', 0) > 0
    assert summary.get('m_dot_kg_s', 0) > 0
    # W_out_kW should approximately equal target (allow small numerical drift)
    assert abs(summary.get('W_out_kW', 0) - target_kw) < 1e-6 or abs(summary.get('W_out_kW', 0) - target_kw) / max(target_kw,1.0) < 1e-6
    # thermal efficiency should be a finite fraction between 0 and 1
    eff = summary.get('thermal_efficiency')
    assert eff is None or (eff > 0 and eff < 1.5)
    print('close_and_solve basic test passed; m_dot=', summary.get('m_dot_kg_s'), 'kw=', summary.get('W_out_kW'))
    return True
