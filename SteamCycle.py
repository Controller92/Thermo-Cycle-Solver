"""
Steam cycle tools for Design Project I.
Build the program function-by-function. Start: imports and global variables.
"""
# This module should contain pure steam-cycle functions only.
# Global configuration and third-party imports (CoolProp, numpy) are now located
# in `main.py`. Keep this file focused on computational functions that accept
# inputs rather than relying on module-level globals.

__all__ = [
    'props_h_pT',
    'props_s_pT',
    'props_h_ps',
    'props_Psat_T',
    'props_h_TQ',
    'props_density',
    'pump_work',
    'turbine_expand',
    'boiler_heat_per_kg',
    'condenser',
    'mix_open',
    'turbine_expand_to_T',
    'closed_fwh_y_for_feed',
    'closed_fwh_y_for_feed_T',
    'reheat_state',
    'multi_stage_turbine',
]

# --- Property helper wrappers (unit-converted) -----------------
def props_h_pT(PropsSI, P_MPa, T_K):
    """Return specific enthalpy in kJ/kg at pressure P (MPa) and temperature T (K)."""
    h = PropsSI('H', 'P', P_MPa * 1e6, 'T', T_K, 'Water')
    return h / 1000.0


def props_s_pT(PropsSI, P_MPa, T_K):
    """Return specific entropy in kJ/kg/K at pressure P (MPa) and temperature T (K)."""
    s = PropsSI('S', 'P', P_MPa * 1e6, 'T', T_K, 'Water')
    return s / 1000.0


def props_h_ps(PropsSI, P_MPa, s_kJkgK):
    """Return enthalpy (kJ/kg) at pressure P (MPa) and entropy s (kJ/kg/K)."""
    h = PropsSI('H', 'P', P_MPa * 1e6, 'S', s_kJkgK * 1000.0, 'Water')
    return h / 1000.0


def props_Psat_T(PropsSI, T_K):
    """Return saturation pressure in MPa at temperature T (K)."""
    p = PropsSI('P', 'T', T_K, 'Q', 1, 'Water')
    return p / 1e6


def props_h_TQ(PropsSI, T_K, Q):
    """Return enthalpy (kJ/kg) at temperature T (K) and quality Q (0-1)."""
    h = PropsSI('H', 'T', T_K, 'Q', Q, 'Water')
    return h / 1000.0


def props_density(PropsSI, P_MPa, T_K, Q=None):
    """Return density (kg/m3). If Q provided, use Q; otherwise use P,T.

    Note: PropsSI expects Pa for P.
    """
    if Q is not None:
        rho = PropsSI('D', 'P', P_MPa * 1e6, 'Q', Q, 'Water')
    else:
        rho = PropsSI('D', 'P', P_MPa * 1e6, 'T', T_K, 'Water')
    return rho


# --- Pump work utility -----------------------------------------
def pump_work(PropsSI, h_in_kJkg, P_in_MPa, P_out_MPa, T_for_rho_K, eta_p=0.85):
    """Compute pump outlet enthalpy and pump work per kg (kJ/kg).

    Uses approximation w_p = v * deltaP / eta_p where v is liquid specific volume.
    h_out = h_in + w_p

    Args:
        PropsSI: function (e.g., CoolProp.PropsSI) to fetch properties.
        h_in_kJkg: inlet specific enthalpy (kJ/kg) of liquid.
        P_in_MPa: inlet pressure (MPa).
        P_out_MPa: outlet pressure (MPa).
        T_for_rho_K: temperature (K) at which to evaluate liquid density.
        eta_p: pump efficiency (0-1).

    Returns:
        (h_out_kJkg, w_p_kJkg)
    """
    # density at inlet
    # First, ensure the inlet is liquid (avoid pumping a two-phase mix)
    try:
        rho = PropsSI('D', 'P', P_in_MPa * 1e6, 'T', T_for_rho_K, 'Water')
    except Exception:
        # fallback to saturated liquid at inlet pressure
        rho = PropsSI('D', 'P', P_in_MPa * 1e6, 'Q', 0, 'Water')

    if rho <= 0 or not (rho == rho):
        raise ValueError('Invalid density returned from PropsSI')

    # basic sanity: ensure density is liquid-like by comparing to saturated liquid
    try:
        rho_sat_liq = PropsSI('D', 'P', P_in_MPa * 1e6, 'Q', 0, 'Water')
        # require at least 50% of saturated liquid density to be conservative
        if rho < 0.5 * rho_sat_liq:
            raise ValueError(f'Inlet density {rho:.3f} kg/m3 too low for a liquid pump inlet; check state')
    except Exception:
        # if PropsSI for saturation fails for some reason, fallback to simple threshold
        if rho < 100.0:
            raise ValueError(f'Inlet density {rho:.3f} kg/m3 too low for a liquid pump inlet; check state')

    # Also check the inlet quality from (P_in, h_in). If it's a finite two-phase quality,
    # reject the state (pumps should not receive a two-phase mixture).
    # Try to get quality from PropsSI; if PropsSI fails, continue and use enthalpy/density checks
    try:
        q_in = PropsSI('Q', 'P', P_in_MPa * 1e6, 'H', h_in_kJkg * 1000.0, 'Water')
    except Exception:
        q_in = float('nan')

    import math
    # reject only strictly two-phase mixtures (0 < Q < 1). Allow Q==0 (saturated liquid).
    if math.isfinite(q_in) and 0.0 < q_in < 1.0:
        raise ValueError(f'Inlet quality {q_in:.4f} indicates two-phase mixture; pump inlet must be liquid')

    # Also attempt enthalpy-based two-phase detection (covers cases where Q returns sentinel values)
    try:
        h_f = PropsSI('H', 'P', P_in_MPa * 1e6, 'Q', 0, 'Water') / 1000.0
        h_g = PropsSI('H', 'P', P_in_MPa * 1e6, 'Q', 1, 'Water') / 1000.0
        if h_f < h_in_kJkg < h_g:
            raise ValueError(f'Inlet enthalpy {h_in_kJkg:.3f} kJ/kg lies in two-phase range at P={P_in_MPa} MPa')
    except Exception:
        # if this check fails due to PropsSI issues, rely on density/quality checks above
        pass

    v = 1.0 / rho  # m3/kg
    deltaP = (P_out_MPa - P_in_MPa) * 1e6  # Pa
    w_p_Jkg = v * deltaP / eta_p  # J/kg
    w_p_kJkg = w_p_Jkg / 1000.0
    h_out = h_in_kJkg + w_p_kJkg
    return h_out, w_p_kJkg


def turbine_expand(PropsSI, h_in_kJkg, P_in_MPa, P_out_MPa, eta_t=0.88, s_in_kJkgK=None):
    """Single-stage turbine expansion.

    Args:
        PropsSI: function to fetch properties (CoolProp.PropsSI)
        h_in_kJkg: inlet enthalpy in kJ/kg
        P_in_MPa: inlet pressure in MPa
        P_out_MPa: outlet pressure in MPa
        eta_t: turbine (polytropic/isentropic) efficiency (0-1)
        s_in_kJkgK: optional inlet entropy (kJ/kg/K). If None, it's computed from h_in and P_in.

    Returns:
        (h_out_actual_kJkg, work_kJkg, s_out_kJkgK, h_out_isentropic_kJkg)

    Notes:
        h_out_isentropic is the enthalpy at P_out for the isentropic expansion from s_in.
        The actual outlet enthalpy is computed as:
            h_out = h_in - eta_t * (h_in - h_out_isentropic)
        work = h_in - h_out
    """
    # ensure pressures make sense
    if P_out_MPa <= 0 or P_in_MPa <= 0:
        raise ValueError('Pressures must be positive (MPa)')

    # compute inlet entropy if not provided
    if s_in_kJkgK is None:
        s_in = PropsSI('S', 'P', P_in_MPa * 1e6, 'H', h_in_kJkg * 1000.0, 'Water') / 1000.0
    else:
        s_in = s_in_kJkgK

    # Prevent a saturated/wet mixture at the turbine inlet. Turbines expect dry or
    # superheated steam at the inlet; a significant liquid fraction can damage blades.
    try:
        q_in = PropsSI('Q', 'P', P_in_MPa * 1e6, 'H', h_in_kJkg * 1000.0, 'Water')
    except Exception:
        q_in = float('nan')

    # If quality is a finite number in [0,1), it's two-phase; require near-dry steam.
    # CoolProp may return sentinel values (e.g. -1) for undefined quality in superheated
    # or compressed liquid states; treat those as acceptable. Only reject clearly
    # two-phase inlets with quality < 0.99.
    import math
    if math.isfinite(q_in):
        # only consider 0 <= q < 0.99 as wet two-phase
        if 0.0 <= q_in < 0.99:
            raise ValueError(f'Turbine inlet appears wet (quality={q_in:.4f}). Require dry or superheated steam at inlet')

    # isentropic outlet enthalpy at P_out
    h_out_s = PropsSI('H', 'P', P_out_MPa * 1e6, 'S', s_in * 1000.0, 'Water') / 1000.0

    # actual outlet enthalpy using turbine efficiency
    h_out = h_in_kJkg - eta_t * (h_in_kJkg - h_out_s)

    # compute outlet entropy for actual state (may be > s_in)
    s_out = PropsSI('S', 'P', P_out_MPa * 1e6, 'H', h_out * 1000.0, 'Water') / 1000.0

    work = h_in_kJkg - h_out
    return h_out, work, s_out, h_out_s


def turbine_expand_to_T(PropsSI, h_in_kJkg, P_in_MPa, T_out_K, eta_t=0.88, tol=1e-6, maxiter=60):
    """Expand a turbine to reach a target outlet temperature T_out_K.

    The solver finds P_out (MPa) such that the actual outlet temperature (from
    the actual enthalpy after applying efficiency) equals T_out_K. Returns a
    tuple (h_out_actual_kJkg, work_kJkg, s_out_kJkgK, h_out_isentropic_kJkg, P_out_MPa).

    Notes:
    - This assumes single-stage expansion behaviour similar to `turbine_expand`.
    - The routine uses bisection on P_out between Psat(T_out) and P_in.
    - Raises ValueError if the target temperature is unattainable.
    """
    import math

    if T_out_K <= 0:
        raise ValueError('T_out_K must be positive')
    if P_in_MPa <= 0:
        raise ValueError('P_in_MPa must be positive')

    # compute inlet entropy from h_in and P_in
    s_in = PropsSI('S', 'P', P_in_MPa * 1e6, 'H', h_in_kJkg * 1000.0, 'Water') / 1000.0

    # lower bound: saturation pressure at T_out (so steam can be superheated at T_out)
    p_sat_target = PropsSI('P', 'T', T_out_K, 'Q', 1, 'Water') / 1e6
    # numerical safety
    p_low = max(p_sat_target * 0.999999, 1e-8)
    p_high = max(min(P_in_MPa * 0.999999, P_in_MPa - 1e-9), p_low * 1.000001)

    if p_low >= p_high:
        raise ValueError('Target temperature cannot be reached: saturation pressure >= inlet pressure')

    def T_residual(P_out_MPa):
        try:
            # isentropic enthalpy at P_out
            h_out_s = PropsSI('H', 'P', P_out_MPa * 1e6, 'S', s_in * 1000.0, 'Water') / 1000.0
            # actual enthalpy after efficiency
            h_out = h_in_kJkg - eta_t * (h_in_kJkg - h_out_s)
            # compute temperature for that (P_out, h_out)
            T_calc = PropsSI('T', 'P', P_out_MPa * 1e6, 'H', h_out * 1000.0, 'Water')
            return T_calc - T_out_K
        except Exception:
            return float('nan')

    # Scan pressures linearly to locate a best-fit pressure
    import numpy as _np
    nscan = 800
    ps = _np.linspace(1e-8, p_high, nscan)
    fs = _np.empty_like(ps)
    for i, p in enumerate(ps):
        fs[i] = T_residual(p)
    # ignore NaNs
    valid_idx = _np.isfinite(fs)
    if not valid_idx.any():
        raise ValueError('No valid thermodynamic states found while scanning pressures')

    # pick pressure with smallest absolute residual
    idx_min = int(_np.nanargmin(_np.abs(fs)))
    f_min = float(fs[idx_min])
    P_best = float(ps[idx_min])

    # tightened temperature tolerance (Kelvin)
    tol_T = max(tol, 1e-3)

    # If initial scan good, accept
    if abs(f_min) <= tol_T:
        P_out = P_best
    else:
        # Newton-style refinement with finite-difference derivative and safeguarded steps
        P_cur = P_best
        P_lo = float(ps[valid_idx.nonzero()[0].min()])
        P_hi = float(ps[valid_idx.nonzero()[0].max()])
        P_out = None
        for it in range(maxiter):
            f_cur = T_residual(P_cur)
            if not _np.isfinite(f_cur):
                break
            # FD derivative (central), use relative dp
            dp = max(1e-6 * max(P_cur, 1e-6), 1e-8)
            f_plus = T_residual(P_cur + dp)
            f_minus = T_residual(max(P_cur - dp, 1e-12))
            if not (_np.isfinite(f_plus) and _np.isfinite(f_minus)):
                # fallback to secant between P_lo and P_hi if derivative unavailable
                try_p = 0.5 * (P_lo + P_hi)
                f_try = T_residual(try_p)
                if not _np.isfinite(f_try):
                    break
                P_cur = try_p
                if abs(f_try) <= tol_T:
                    P_out = P_cur
                    break
                # shrink bracket depending on sign
                if f_try * f_cur < 0:
                    P_hi = P_cur
                else:
                    P_lo = P_cur
                continue
            df = (f_plus - f_minus) / (2.0 * dp)
            if df == 0 or not _np.isfinite(df):
                # cannot do Newton step, fallback to midpoint
                P_new = 0.5 * (P_lo + P_hi)
            else:
                P_new = P_cur - f_cur / df
            # safeguard: keep in bracket
            if P_new <= P_lo or P_new >= P_hi or not _np.isfinite(P_new):
                P_new = 0.5 * (P_cur + 0.5 * (P_lo + P_hi))

            f_new = T_residual(P_new)
            if not _np.isfinite(f_new):
                # shrink bracket and continue
                if f_cur > 0:
                    P_lo = min(P_lo, P_new)
                else:
                    P_hi = max(P_hi, P_new)
                P_cur = 0.5 * (P_lo + P_hi)
                continue

            # accept if good
            if abs(f_new) <= tol_T:
                P_out = P_new
                break

            # update bracket: choose side where sign change occurs
            if f_new * f_cur < 0:
                # root lies between P_cur and P_new
                if P_new > P_cur:
                    P_lo = P_cur
                    P_hi = P_new
                else:
                    P_lo = P_new
                    P_hi = P_cur
            else:
                # no sign change, advance current bracket towards smaller residual
                if abs(f_new) < abs(f_cur):
                    P_cur = P_new
                else:
                    # shrink interval around best of the two
                    if abs(f_plus) < abs(f_minus):
                        P_cur = P_cur + dp
                    else:
                        P_cur = max(P_cur - dp, 1e-12)
            # prepare for next iteration
            # ensure bracket sanity
            P_lo = max(P_lo, 1e-12)
            P_hi = min(P_hi, P_high := p_high)

        if P_out is None:
            raise ValueError('Unable to refine solution for target T; target may be unattainable')

    # compute final state at P_out
    h_out_s = PropsSI('H', 'P', P_out * 1e6, 'S', s_in * 1000.0, 'Water') / 1000.0
    h_out = h_in_kJkg - eta_t * (h_in_kJkg - h_out_s)
    s_out = PropsSI('S', 'P', P_out * 1e6, 'H', h_out * 1000.0, 'Water') / 1000.0
    work = h_in_kJkg - h_out
    return h_out, work, s_out, h_out_s, P_out


def multi_stage_turbine(PropsSI, h_in_kJkg, P_in_MPa, P_stage_list, eta_stage_list, extraction=None):
    """Simple multi-stage turbine with optional single extraction integrated with closed FWH.

    Args:
        PropsSI: property function
        h_in_kJkg: inlet enthalpy (kJ/kg)
        P_in_MPa: inlet pressure (MPa)
        P_stage_list: list of outlet pressures for each stage (MPa). Length N.
        eta_stage_list: list of efficiencies per stage (len N)
        extraction: optional dict with keys:
            'stage': index (0-based) of stage where extraction condenses
            'P_fwh_MPa': heater pressure (should equal stage outlet pressure)
            'h_fw_in_kJkg', 'h_fw_out_kJkg' - feedwater enthalpy in/out

    Returns:
        dict with keys: 'stages' (list of stage dicts), 'y' (extraction mass per feedwater kg or None),
        'h_cond' (condensate enthalpy) and 'total_work' (kJ/kg of main steam)
    """
    if len(P_stage_list) != len(eta_stage_list):
        raise ValueError('P_stage_list and eta_stage_list must be same length')

    stages = []
    h_prev = h_in_kJkg
    P_prev = P_in_MPa
    total_work = 0.0
    y = None
    h_cond = None

    for i, (P_out, eta) in enumerate(zip(P_stage_list, eta_stage_list)):
        # expand from P_prev to P_out
        h_out, work, s_out, h_out_s = turbine_expand(PropsSI, h_prev, P_prev, P_out, eta_t=eta)
        stages.append({'stage': i, 'P_in': P_prev, 'P_out': P_out, 'h_in': h_prev, 'h_out': h_out, 'work': work})
        total_work += work

        # check for extraction at this stage
        if extraction is not None and extraction.get('stage') == i:
            P_fwh = extraction.get('P_fwh_MPa', P_out)
            # compute closed_fwh y based on enthalpies
            y_calc, h_cond = closed_fwh_y_for_feed(PropsSI, P_fwh, extraction['h_fw_in_kJkg'], extraction['h_fw_out_kJkg'])
            y = y_calc
            # extraction removes mass y from the main flow; we return y per kg main steam basis
        # advance
        h_prev = h_out
        P_prev = P_out

    return {'stages': stages, 'y': y, 'h_cond': h_cond, 'total_work': total_work}


def closed_fwh_y_for_feed(PropsSI, P_fwh_MPa, h_fw_in_kJkg, h_fw_out_kJkg, h_steam_in_kJkg=None):
    """Closed feedwater heater: compute steam condensed per kg feedwater.

    Energy balance per kg of feedwater:
        h_fw_out = h_fw_in + y * (h_steam_in - h_condensate)
    => y = (h_fw_out - h_fw_in) / (h_steam_in - h_condensate)

    Args:
        PropsSI: property function
        P_fwh_MPa: heater pressure (MPa)
        h_fw_in_kJkg: feedwater inlet enthalpy (kJ/kg)
        h_fw_out_kJkg: desired feedwater outlet enthalpy (kJ/kg)
        h_steam_in_kJkg: enthalpy of the extracted steam (kJ/kg). If None,
            saturated vapor enthalpy at P_fwh is used.

    Returns:
        y: kg of steam condensed per kg feedwater (>=0)
        h_condensate_kJkg: saturated liquid enthalpy at P_fwh (kJ/kg)

    Raises:
        ValueError for invalid inputs (non-positive pressure, non-physical enthalpy)
    """
    if P_fwh_MPa <= 0:
        raise ValueError('P_fwh_MPa must be positive')
    if h_fw_out_kJkg <= h_fw_in_kJkg:
        raise ValueError('h_fw_out_kJkg must be greater than h_fw_in_kJkg')

    # saturated liquid enthalpy at heater pressure
    h_cond = PropsSI('H', 'P', P_fwh_MPa * 1e6, 'Q', 0, 'Water') / 1000.0

    if h_steam_in_kJkg is None:
        # use saturated vapor enthalpy at heater pressure
        h_steam = PropsSI('H', 'P', P_fwh_MPa * 1e6, 'Q', 1, 'Water') / 1000.0
    else:
        h_steam = h_steam_in_kJkg

    denom = (h_steam - h_cond)
    if denom <= 0:
        raise ValueError('Steam enthalpy must be greater than condensate enthalpy')

    y = (h_fw_out_kJkg - h_fw_in_kJkg) / denom
    if y < 0:
        raise ValueError('Computed negative steam mass per feedwater; inputs inconsistent')
    return y, h_cond


def closed_fwh_y_for_feed_T(PropsSI, P_fwh_MPa, T_fw_in_K, T_fw_out_K, T_steam_in_K=None):
    """Temperature-based wrapper for closed feedwater heater solver.

    Converts temperatures to enthalpies and calls `closed_fwh_y_for_feed`.
    Returns (y, h_condensate_kJkg)
    """
    h_fw_in = PropsSI('H', 'T', T_fw_in_K, 'Q', 0, 'Water') / 1000.0
    # attempt to get h_fw_out from T and compressed/superheated state at P_fwh
    h_fw_out = PropsSI('H', 'P', P_fwh_MPa * 1e6, 'T', T_fw_out_K, 'Water') / 1000.0
    if T_steam_in_K is None:
        h_steam = None
    else:
        h_steam = PropsSI('H', 'T', T_steam_in_K, 'Q', 1, 'Water') / 1000.0
    return closed_fwh_y_for_feed(PropsSI, P_fwh_MPa, h_fw_in, h_fw_out, h_steam)


def reheat_state(PropsSI, P_reheat_MPa, T_reheat_K):
    """Return (h_kJkg, s_kJkgK) of reheat steam at P_reheat (MPa) and T_reheat (K)."""
    if P_reheat_MPa <= 0:
        raise ValueError('P_reheat_MPa must be positive')
    h = PropsSI('H', 'P', P_reheat_MPa * 1e6, 'T', T_reheat_K, 'Water') / 1000.0
    s = PropsSI('S', 'P', P_reheat_MPa * 1e6, 'T', T_reheat_K, 'Water') / 1000.0
    return h, s


def boiler_heat_per_kg(PropsSI, h2_kJkg, h3_kJkg, eta_boiler=0.9):
    """Compute boiler heat input per kg of steam (kJ/kg).

    q_in = (h3 - h2) / eta_boiler
    """
    if eta_boiler <= 0 or eta_boiler > 1:
        raise ValueError('eta_boiler must be in (0,1]')
    if h3_kJkg <= h2_kJkg:
        raise ValueError('h3 must be greater than h2 for heat addition')
    q_in = (h3_kJkg - h2_kJkg) / eta_boiler
    return q_in


def condenser(PropsSI, h_in_kJkg, P_cond_MPa):
    """Condense steam to saturated liquid at P_cond. Returns (h_out_kJkg, q_rejected_kJkg).

    h_out is the saturated liquid enthalpy at P_cond. q_rejected = h_in - h_out (>=0)
    """
    if P_cond_MPa <= 0:
        raise ValueError('P_cond_MPa must be positive')
    h_f = PropsSI('H', 'P', P_cond_MPa * 1e6, 'Q', 0, 'Water') / 1000.0
    q_rejected = h_in_kJkg - h_f
    if q_rejected < 0:
        # No heat rejected (input enthalpy below saturated liquid) — treat as zero
        q_rejected = 0.0
    return h_f, q_rejected


def mix_open(m1, h1_kJkg, m2, h2_kJkg):
    """Simple open feedwater mixer (mass-weighted enthalpy).

    Returns:
        h_out_kJkg: mixed specific enthalpy (kJ/kg)

    Raises:
        ValueError: if total mass <= 0 or any mass is negative.
    """
    # Validate masses
    if m1 < 0 or m2 < 0:
        raise ValueError('Mass flows must be non-negative')
    m_tot = m1 + m2
    if m_tot <= 0:
        raise ValueError('Total mass must be positive')

    h_out = (m1 * h1_kJkg + m2 * h2_kJkg) / m_tot
    return h_out
