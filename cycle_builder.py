"""Simple cycle builder module.

Provides a programmatic `CycleBuilder` and a small text-based wizard (`run_builder_cli`).

The builder stores a sequence of "gadgets" (components) along with their parameter dicts.
This is intentionally lightweight and focused on assembly + basic validation. Later we can
hook these gadgets to the thermodynamic primitives in `SteamCycle` to compute flows and
energetics when the cycle is "closed".
"""
from typing import List, Dict, Any, Tuple
import json
import math
from pprint import pprint

import SteamCycle
import sys


class UserCancel(Exception):
    """Raised when user cancels interactive input and wants to return to main menu."""



AVAILABLE_GADGETS = [
    'Boiler',
    'Turbine',
    'Reheater',
    'Pump',
    'Condenser',
    'OpenFWH',
    'ClosedFWH',
    'Mixer',
    'ProcessLoad',
]


def _prev_output_state(prev_params: Dict[str, Any]) -> Dict[str, Any]:
    """Extract likely output pressure (MPa) and temperature (K) from previous component params.

    Returns a dict with optional keys 'P' (MPa) and 'T' (K).
    """
    out = {}
    if not prev_params:
        return out
    # Pressure: look for common output keys
    for key in ('P_out', 'P', 'P_fwh_MPa', 'P_p_out', 'P_cond'):
        if key in prev_params:
            try:
                out['P'] = float(prev_params[key])
                break
            except Exception:
                pass
    # Temperature: look for common T keys (stored in K)
    for key in ('T', 'T_fw_out_K', 'T_steam_in_K', 'T_reheat_K'):
        if key in prev_params:
            try:
                out['T'] = float(prev_params[key])
                break
            except Exception:
                pass
    # Some saved cycles may store temperatures in C under T_C; handle that
    if 'T' not in out and 'T_C' in prev_params:
        try:
            out['T'] = float(prev_params['T_C']) + 273.15
        except Exception:
            pass
    return out


# Reasonable defaults for common gadgets when no previous state exists
REALISTIC_DEFAULTS = {
    'Boiler': {'P': 8.0, 'T': 813.15},   # 8 MPa, 540°C
    'Reheater': {'P': 1.0, 'T': 773.15},  # 1 MPa, 500°C
    'Condenser': {'P': 0.01, 'T': 293.15}, # 0.01 MPa (~10 kPa), 20°C
    'Pump': {'P_in': 0.01, 'P_out': 8.0},
    'Turbine': {'P_out': 0.01},
}


def _merge_defaults(gadget: str, prev_defaults: Dict[str, Any]) -> Dict[str, Any]:
    """Return a defaults dict combining previous state and realistic defaults.

    prev_defaults may be None. Gadget-specific realistic defaults are used
    when prev_defaults doesn't provide a value.
    """
    out = {}
    if prev_defaults:
        out.update(prev_defaults)
    r = REALISTIC_DEFAULTS.get(gadget, {})
    for k, v in r.items():
        if k not in out or out.get(k) is None:
            out[k] = v
    return out

# Parameter schema per gadget. Each entry is a list of tuples:
# (param_key, prompt_text, type, extra)
# type is 'float', 'int', or 'str'. extra may contain conversion or unit info.
GADGET_PARAM_SCHEMA = {
    'Boiler': [
        ('P', 'Enter Boiler Pressure (MPa)', 'float', None),
        # allow user to choose whether to specify temperature or enthalpy in the prompt flow
        ('T_C', 'Enter Boiler Temperature (°C)', 'float', 'to_K'),
        ('eta', 'Enter Boiler efficiency (0-1) [default 0.9]', 'float', {'default':0.9}),
    ],
    'Turbine': [
        ('P_out', 'Enter Turbine outlet pressure (MPa)', 'float', None),
        ('T_out_C', 'Optional: Enter Turbine outlet temperature (°C) to target instead of pressure (°C)', 'float', {'optional': True, 'to_K': True}),
        ('eta', 'Enter Turbine isentropic efficiency (0-1) [default 0.88]', 'float', {'default':0.88}),
    ],
    'Reheater': [
        ('P', 'Enter Reheater pressure (MPa)', 'float', None),
        ('T_C', 'Enter Reheater Temperature (°C)', 'float', 'to_K'),
    ],
    'Pump': [
        ('P_in', 'Enter Pump inlet pressure (MPa)', 'float', None),
        ('P_out', 'Enter Pump outlet pressure (MPa)', 'float', None),
        ('eta', 'Enter Pump efficiency (0-1) [default 0.85]', 'float', {'default':0.85}),
        ('T_C', 'Enter temperature to evaluate liquid density (°C) [default 20°C]', 'float', {'default':20.0, 'to_K': True}),
    ],
    'Condenser': [
        ('P', 'Enter Condenser pressure (MPa)', 'float', None),
    ],
    'ClosedFWH': [
        ('stage', 'Enter ClosedFWH stage index (integer)', 'int', None),
        ('P_fwh_MPa', 'Enter FWH pressure (MPa)', 'float', None),
        ('mode', 'Provide feedwater by (1) enthalpy (kJ/kg) or (2) temperature (°C)? Enter 1 or 2', 'int', None),
        # further fields handled dynamically based on mode
    ],
    'OpenFWH': [
        ('stage', 'Enter OpenFWH stage index (integer)', 'int', None),
        ('P_fwh_MPa', 'Enter FWH pressure (MPa)', 'float', None),
    ],
    'Mixer': [
        ('note', 'Optional note for Mixer (string)', 'str', {'optional': True}),
    ],
    'ProcessLoad': [
        ('Q_proc_kW', 'Enter process heat required (kW)', 'float', None),
    ],
}


class CycleBuilder:
    def __init__(self):
        self.components: List[Dict[str, Any]] = []

    def _render_ascii_diagram(self) -> str:
        """Return a simple ASCII/stick-figure diagram of the components in order.

        The rendering is intentionally minimal: each component is represented by
        a short label and arrows show the flow direction. For branching/mixers the
        layout is linear with annotations.
        """
        if not self.components:
            return '[empty cycle]'

        labels = []
        for c in self.components:
            t = c['type']
            if t == 'Boiler':
                labels.append('[Boiler]')
            elif t == 'Turbine':
                labels.append('[Turbine]')
            elif t == 'Reheater':
                labels.append('[Reheat]')
            elif t == 'Pump':
                labels.append('[Pump]')
            elif t == 'Condenser':
                labels.append('[Condenser]')
            elif t == 'ClosedFWH':
                labels.append('[ClosedFWH]')
            elif t == 'OpenFWH':
                labels.append('[OpenFWH]')
            elif t == 'Mixer':
                labels.append('[Mixer]')
            elif t == 'ProcessLoad':
                labels.append('[Process]')
            else:
                labels.append(f'[{t}]')

        # join labels with arrows; break line every 6 elements for readability
        parts = []
        line = ''
        for i, lab in enumerate(labels):
            if line == '':
                line = lab
            else:
                line += ' -> ' + lab
            if (i + 1) % 6 == 0 and i + 1 < len(labels):
                parts.append(line)
                line = ''
        if line:
            parts.append(line)

        return '\n'.join(parts)

    def add(self, gadget: str, params: Dict[str, Any]):
        if gadget not in AVAILABLE_GADGETS:
            raise ValueError(f'Unknown gadget: {gadget}')
        self.components.append({'type': gadget, 'params': params})

    def remove(self, index: int):
        if index < 0 or index >= len(self.components):
            raise IndexError('component index out of range')
        self.components.pop(index)

    def list_components(self) -> List[Dict[str, Any]]:
        return self.components[:]

    def to_dict(self) -> Dict[str, Any]:
        return {'components': self.list_components()}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]):
        cb = cls()
        comps = data.get('components', [])
        for c in comps:
            t = c.get('type')
            p = c.get('params', {})
            cb.add(t, p)
        return cb

    def validate(self) -> List[str]:
        """Run basic validation checks and return a list of issue messages."""
        issues: List[str] = []
        if len(self.components) == 0:
            issues.append('Cycle is empty')
            return issues

        # first component should normally be Boiler or external Source
        first = self.components[0]['type']
        if first not in ('Boiler', 'Pump', 'ProcessLoad'):
            issues.append(f'First component is {first}; expected Boiler/Pump/ProcessLoad')

        # last component should normally be Condenser, Pump (return) or ProcessLoad
        last = self.components[-1]['type']
        if last not in ('Condenser', 'ProcessLoad', 'Pump'):
            issues.append(f'Last component is {last}; expected Condenser/Pump/ProcessLoad')

        # check required params for some gadgets
        for i, comp in enumerate(self.components):
            t = comp['type']
            p = comp.get('params', {})
            if t == 'Boiler':
                if 'P' not in p or ('T' not in p and 'superheat_T' not in p):
                    issues.append(f'Boiler at index {i} missing P and/or T (provide P and T)')
            if t == 'Turbine':
                if 'P_out' not in p:
                    issues.append(f'Turbine at index {i} missing P_out')

        return issues

    def close(self) -> Dict[str, Any]:
        """Finalize the cycle: perform validation and return the assembled structure.

        This does not yet run full thermodynamic solves. It returns a dict with
        validation results and the serialized cycle description.
        """
        issues = self.validate()
        valid = len(issues) == 0
        out = {'valid': valid, 'issues': issues, 'cycle': self.to_dict()}

        # If the cycle is valid, attempt a small solve to provide a concise summary
        # This is non-fatal: failures here do not change the validation result
        if valid:
            try:
                try:
                    from main import PropsSI as _PropsSI
                except Exception:
                    _PropsSI = None
                res = self.close_and_solve(_PropsSI, target_power_kW=None)
                if res.get('ok'):
                    rpt = res['report']
                    out['close_report'] = rpt
                    # build a compact summary
                    per = rpt.get('per_kg', {})
                    summ = {}
                    summ['net_work_kJkg'] = per.get('net_work_kJkg')
                    summ['total_work_kJkg'] = per.get('total_work_kJkg')
                    summ['pump_work_kJkg'] = per.get('pump_work_kJkg', 0.0)
                    summ['h_boiler_out_kJkg'] = per.get('h_boiler_out_kJkg')
                    summ['h_feed_kJkg'] = per.get('h_feed_kJkg')
                    summ['h_cond_out_kJkg'] = per.get('h_cond_out_kJkg')
                    out['close_summary'] = summ
                    # print a small human-friendly summary
                    try:
                        print('\nCycle close summary:')
                        print(f"  net work per kg: {summ['net_work_kJkg']:.3f} kJ/kg")
                        if summ.get('pump_work_kJkg') is not None:
                            print(f"  pump work per kg: {summ['pump_work_kJkg']:.3f} kJ/kg")
                        if summ.get('h_feed_kJkg') is not None:
                            print(f"  feed enthalpy: {summ['h_feed_kJkg']:.3f} kJ/kg")
                        if summ.get('h_boiler_out_kJkg') is not None:
                            print(f"  boiler outlet enthalpy: {summ['h_boiler_out_kJkg']:.3f} kJ/kg")
                        if summ.get('h_cond_out_kJkg') is not None:
                            print(f"  condenser outlet enthalpy: {summ['h_cond_out_kJkg']:.3f} kJ/kg")
                        if rpt.get('summary') and rpt['summary'].get('warnings'):
                            print('  warnings:', '; '.join(rpt['summary']['warnings']))
                    except Exception:
                        pass
                else:
                    out['close_report_error'] = res.get('issues')
            except Exception:
                # non-fatal: do not let a solver error change the close() behavior
                pass

        return out

    def close_and_solve(self, PropsSI=None, target_power_kW: float = None) -> Dict[str, Any]:
        """Attempt to close the cycle and compute mass/energy balances.

        This implements a small, pragmatic solver covering common layouts:
          - Boiler -> Turbine -> (Reheater -> Turbine) -> Condenser
          - Optional ProcessLoad component may be used to extract steam between stages

        The function computes per-kg energetics using `SteamCycle` primitives and
        then scales a mass flow (kg/s) to meet `target_power_kW` electrical output
        (or returns per-kg values if target_power_kW is None).

        Returns a report dict containing per-kg states, energy flows, and scaled totals.
        """
        # Print a simple ASCII diagram of the assembled cycle for quick user feedback
        try:
            ascii_diagram = self._render_ascii_diagram()
            print('\nCycle diagram:')
            print(ascii_diagram)
        except Exception:
            # non-fatal if diagram rendering fails
            pass

        # Basic validation first
        issues = self.validate()
        if issues:
            return {'ok': False, 'issues': issues}

        # ensure PropsSI provided; try to import lazily if not
        if PropsSI is None:
            try:
                from main import PropsSI as _PropsSI
                PropsSI = _PropsSI
            except Exception:
                return {'ok': False, 'issues': ['PropsSI (CoolProp) not available to perform solves']}

        # Build a simplified linear interpretation of components
        comps = self.components
        # Find boiler, turbines, reheater, condenser positions
        # For now support up to two turbines with optional reheater in-between
        boiler = None
        turbines = []
        reheaters = []
        closed_fwhs = []
        condenser = None
        process_load = None
        pump = None
        for i, c in enumerate(comps):
            t = c['type']
            p = c.get('params', {})
            if t == 'Boiler':
                boiler = p
            elif t == 'Turbine':
                turbines.append(p)
            elif t == 'Reheater':
                reheaters.append(p)
            elif t == 'ClosedFWH':
                # store closed FWH params; expect keys: stage (int) and either h_fw_in_kJkg/h_fw_out_kJkg or T_fw_in_K/T_fw_out_K
                closed_fwhs.append(p)
            elif t == 'Condenser':
                condenser = p
            elif t == 'ProcessLoad':
                process_load = p
            elif t == 'Pump':
                pump = p

        if boiler is None or len(turbines) == 0 or condenser is None:
            return {'ok': False, 'issues': ['Cycle must contain Boiler, at least one Turbine, and Condenser']}

        # Use SteamCycle primitives to compute per-kg enthalpies along the main path
        report = {'per_kg': {}, 'summary': {}}

        # Boiler outlet state: expect boiler params include P (MPa) and T (K or "T")
        P_boiler = float(boiler.get('P'))
        # allow user to supply enthalpy 'h' directly
        if 'h' in boiler:
            h_boiler_out = float(boiler.get('h'))
            report['per_kg']['h_boiler_out_kJkg'] = h_boiler_out
            report['per_kg']['h_boiler_source'] = 'user_h'
            # set a nominal T_boiler as None for completeness
            T_boiler = None
        else:
            T_boiler = float(boiler.get('T')) if 'T' in boiler else None
            if T_boiler is None:
                # allow 'superheat_T' alias
                T_boiler = float(boiler.get('superheat_T'))
            h_boiler_out = SteamCycle.props_h_pT(PropsSI, P_boiler, T_boiler)
            report['per_kg']['h_boiler_out_kJkg'] = h_boiler_out
            report['per_kg']['h_boiler_source'] = 'props_from_T'

        # For inlet to first turbine assume saturated liquid feedwater at pump cond state -> boiler; 
        # keep a simple h_feed reference of saturated liquid at condenser pressure (later improved)
        P_cond = float(condenser.get('P'))
        # ensure PropsSI provided; try to import lazily if not
        if PropsSI is None:
            try:
                from main import PropsSI as _PropsSI
                PropsSI = _PropsSI
            except Exception:
                return {'ok': False, 'issues': ['PropsSI (CoolProp) not available to perform solves']}

        # saturated liquid enthalpy at condenser pressure (kJ/kg)
        h_cond_liq = None
        warnings = []
        try:
            # direct query for saturated liquid enthalpy
            h_cond_liq = PropsSI('H', 'P', P_cond * 1e6, 'Q', 0) / 1000.0
        except Exception as e1:
            try:
                # try to get saturated temperature and use props wrapper (less likely to hang)
                T_sat = PropsSI('T', 'P', P_cond * 1e6, 'Q', 0)
                h_cond_liq = SteamCycle.props_h_TQ(PropsSI, T_sat, 0)
                warnings.append('Used T_sat->h fallback for h_cond_liq')
            except Exception as e2:
                # final conservative fallback: estimate liquid enthalpy at a low temperature (20 C)
                try:
                    h_cond_liq = SteamCycle.props_h_pT(PropsSI, P_cond, 273.15 + 20)
                    warnings.append('Used conservative estimate for h_cond_liq at 20 C')
                except Exception:
                    # as absolute last resort, set a typical small value and warn
                    h_cond_liq = 100.0
                    warnings.append('Used numeric fallback h_cond_liq=100.0 kJ/kg; properties unavailable')

        # attach warnings to report later

        # Expand through turbines sequentially, compute per-kg work (kJ/kg)
        h_prev = h_boiler_out
        P_prev = P_boiler
        total_work_per_kg = 0.0
        stages = []
        extractions = []
        for idx, tparams in enumerate(turbines):
            eta = float(tparams.get('eta', 0.88))
            # support either P_out (MPa) or T_out_K target
            if 'T_out_K' in tparams:
                # user specified target outlet temperature; attempt to find P_out that meets it
                T_out_K = float(tparams.get('T_out_K'))
                try:
                    h_out, work, s_out, h_out_s, P_out_found = SteamCycle.turbine_expand_to_T(PropsSI, h_prev, P_prev, T_out_K, eta_t=eta)
                    P_out = float(P_out_found)
                except Exception as e:
                    return {'ok': False, 'issues': [f'Turbine expansion to T failed at stage {idx}: {e}']}
                # safety checks: ensure outlet is not two-phase or compressed liquid
                try:
                    q_out = PropsSI('Q', 'P', P_out * 1e6, 'H', h_out * 1000.0, 'Water')
                except Exception:
                    q_out = float('nan')
                import math
                if math.isfinite(q_out) and q_out < 0.99:
                    return {'ok': False, 'issues': [f'Turbine outlet at stage {idx} would be wet (quality={q_out}); choose a different target T or P_out']} 
                if not math.isfinite(q_out):
                    # try enthalpy-based liquid detection: compare to saturated liquid/gas
                    try:
                        h_f = PropsSI('H', 'P', P_out * 1e6, 'Q', 0, 'Water') / 1000.0
                        h_g = PropsSI('H', 'P', P_out * 1e6, 'Q', 1, 'Water') / 1000.0
                        if h_out < h_f or h_out > h_g:
                            # if h_out < h_f it's compressed liquid; if > h_g it's superheated/gas (ok)
                            if h_out < h_f:
                                return {'ok': False, 'issues': [f'Turbine outlet enthalpy indicates compressed liquid at stage {idx}; invalid T target']}
                    except Exception:
                        pass
                # record stage
                stages.append({'stage': idx, 'h_in': h_prev, 'h_out': h_out, 'work': work, 'P_in': P_prev, 'P_out': P_out})
                total_work_per_kg += work
                h_prev = h_out
                P_prev = P_out
                continue
            else:
                P_out = float(tparams.get('P_out'))
            # if there is a reheater between turbines, use reheater temp as next inlet
            if idx == 0 and len(reheaters) > 0:
                # first turbine expands to reheater pressure
                h_out, work, s_out, h_out_s = SteamCycle.turbine_expand(PropsSI, h_prev, P_prev, P_out, eta_t=eta)
                stages.append({'stage': idx, 'h_in': h_prev, 'h_out': h_out, 'work': work, 'P_in': P_prev, 'P_out': P_out})
                total_work_per_kg += work
                # apply reheater: assume reheater provides T_reheat and restores enthalpy to reheat T at next turbine inlet
                rh = reheaters[0]
                P_reheat = float(rh.get('P', P_out))
                # allow reheater to be specified by enthalpy too
                if 'h' in rh:
                    h_reheat_out = float(rh.get('h'))
                else:
                    T_reheat = float(rh.get('T'))
                    h_reheat_out = SteamCycle.props_h_pT(PropsSI, P_reheat, T_reheat)
                # set next inlet
                h_prev = h_reheat_out
                P_prev = P_reheat
                continue
            # normal expand
            h_out, work, s_out, h_out_s = SteamCycle.turbine_expand(PropsSI, h_prev, P_prev, P_out, eta_t=eta)
            stages.append({'stage': idx, 'h_in': h_prev, 'h_out': h_out, 'work': work, 'P_in': P_prev, 'P_out': P_out})
            total_work_per_kg += work
            # check for closed-FWH extraction at this stage
            for fwh in closed_fwhs:
                # allow either 'stage' or 'at_stage' naming
                stage_idx = fwh.get('stage', fwh.get('at_stage'))
                if stage_idx is None:
                    continue
                try:
                    if int(stage_idx) == idx:
                        P_fwh = float(fwh.get('P_fwh_MPa', P_out))
                        # prefer enthalpy-based inputs
                        if 'h_fw_in_kJkg' in fwh and 'h_fw_out_kJkg' in fwh:
                            y_calc, h_cond_calc = SteamCycle.closed_fwh_y_for_feed(PropsSI, P_fwh, float(fwh['h_fw_in_kJkg']), float(fwh['h_fw_out_kJkg']))
                            h_fw_out = float(fwh['h_fw_out_kJkg'])
                        elif 'T_fw_in_K' in fwh and 'T_fw_out_K' in fwh:
                            # wrapper handles temperature conversion and returns y,h_cond
                            y_calc, h_cond_calc = SteamCycle.closed_fwh_y_for_feed_T(PropsSI, P_fwh, float(fwh['T_fw_in_K']), float(fwh['T_fw_out_K']), float(fwh.get('T_steam_in_K')) if 'T_steam_in_K' in fwh else None)
                            # compute h_fw_out explicitly so we can report it and use it for feed enthalpy
                            try:
                                h_fw_out = SteamCycle.props_h_pT(PropsSI, P_fwh, float(fwh['T_fw_out_K']))
                            except Exception:
                                # fallback to enthalpy from PropsSI directly
                                h_fw_out = PropsSI('H', 'P', P_fwh * 1e6, 'T', float(fwh['T_fw_out_K'])) / 1000.0
                        else:
                            # insufficient info; skip but warn
                            y_calc = None
                            h_cond_calc = None
                            h_fw_out = None
                        extractions.append({'stage': idx, 'y_per_feed_kg_per_kg': y_calc, 'h_cond_kJkg': h_cond_calc, 'P_fwh_MPa': P_fwh, 'h_fw_out_kJkg': h_fw_out})
                except Exception as e:
                    warnings.append(f'ClosedFWH at stage {idx} failed: {e}')
            h_prev = h_out
            P_prev = P_out

        # condenser
        P_cond = float(condenser.get('P'))
        # robust saturated-liquid enthalpy lookup with multiple fallbacks
        h_cond_liq = None
        try:
            h_cond_liq = PropsSI('H', 'P', P_cond * 1e6, 'Q', 0) / 1000.0
        except Exception:
            try:
                # try saturated temperature then wrapper
                T_sat = PropsSI('T', 'P', P_cond * 1e6, 'Q', 0)
                h_cond_liq = SteamCycle.props_h_TQ(PropsSI, T_sat, 0)
            except Exception:
                try:
                    # try direct p,T enthalpy at a cool liquid temp
                    h_cond_liq = SteamCycle.props_h_pT(PropsSI, P_cond, 273.15 + 20)
                    warnings.append('Used conservative estimate for h_cond_liq at 20 C')
                except Exception:
                    h_cond_liq = 100.0
                    warnings.append('Used numeric fallback h_cond_liq=100.0 kJ/kg; properties unavailable')

        h_cond_out, q_rej = SteamCycle.condenser(PropsSI, h_prev, P_cond)

        report['per_kg']['stages'] = stages
        report['per_kg']['extractions'] = extractions
        report['per_kg']['h_cond_out_kJkg'] = h_cond_out
        report['per_kg']['q_rejected_kJkg'] = q_rej
        report['per_kg']['total_work_kJkg'] = total_work_per_kg

    # Pump work (if a Pump component provided) — pump consumes work, reduce net turbine output
        pump_work_per_kg = 0.0
        if pump is not None:
            # pump params: P_in, P_out, eta, T_for_rho
            P_p_in = float(pump.get('P_in', P_cond))
            P_p_out = float(pump.get('P_out', boiler.get('P', P_boiler)))
            eta_p = float(pump.get('eta', 0.85))
            T_for_rho = float(pump.get('T', 293.15))
            # use condenser liquid enthalpy as pump inlet enthalpy
            try:
                h_p_in = h_cond_out
                h_p_out, w_p = SteamCycle.pump_work(PropsSI, h_p_in, P_p_in, P_p_out, T_for_rho, eta_p=eta_p)
                pump_work_per_kg = w_p
                report['per_kg']['pump_h_in_kJkg'] = h_p_in
                report['per_kg']['pump_h_out_kJkg'] = h_p_out
                report['per_kg']['pump_work_kJkg'] = w_p
            except Exception as e:
                # do not fail the whole solve; record warning
                pump_work_per_kg = 0.0
                warnings.append(f'Pump work calculation failed: {e}')

    # Net work available per kg (turbine work minus pump work)
        net_work_per_kg = total_work_per_kg - pump_work_per_kg
        report['per_kg']['net_work_kJkg'] = net_work_per_kg

        # Scale mass flow to meet target_power_kW if provided. total_work_kJkg * m_dot_kg_s / 1 kW = kJ/s = kW
        if target_power_kW is None:
            report['summary']['note'] = 'No scale applied; provide target_power_kW to compute m_dot and totals.'
            if warnings:
                report['summary']['warnings'] = warnings
            return {'ok': True, 'report': report}

        # convert per-kg work from kJ/kg to kW per kg/s: 1 kg/s * kJ/kg = kJ/s = kW
        if net_work_per_kg <= 0:
            return {'ok': False, 'issues': ['Net work per kg is non-positive; cannot scale to meet power target']}

        m_dot = float(target_power_kW) / float(net_work_per_kg)
        report['summary']['m_dot_kg_s'] = m_dot
        report['summary']['power_target_kW'] = target_power_kW
        report['summary']['W_out_kW'] = net_work_per_kg * m_dot
        # Boiler heat: compute feed enthalpy h_feed ~ saturated liquid at condenser pressure
        # feed enthalpy after pump (if pump applied)
        if pump is not None and 'pump_h_out_kJkg' in report['per_kg']:
            h_feed_after_pump = report['per_kg']['pump_h_out_kJkg']
        else:
            h_feed_after_pump = h_cond_liq

        # If closed feedwater heaters provided enthalpy rise, prefer the heater outlet enthalpy
        # (select the highest h_fw_out reported among extractions)
        try:
            hwfs = [e.get('h_fw_out_kJkg') for e in extractions if e.get('h_fw_out_kJkg') is not None]
            if hwfs:
                # choose the maximum (most preheated feed)
                h_fw_out_max = max(hwfs)
                # use heater outlet enthalpy as the feed after pump (real cycle would route flows accordingly)
                h_feed_after_pump = max(h_feed_after_pump, h_fw_out_max)
                report['per_kg']['closed_fwh_feed_h_kJkg'] = h_fw_out_max
        except Exception:
            pass
        report['per_kg']['h_feed_kJkg'] = h_feed_after_pump
        # feedwater raise to boiler inlet enthalpy (includes pump rise)
        q_in_per_kg = SteamCycle.boiler_heat_per_kg(PropsSI, h_feed_after_pump, h_boiler_out, eta_boiler=float(boiler.get('eta', 0.9)))
        report['summary']['Q_in_kW'] = q_in_per_kg * m_dot
        report['summary']['thermal_efficiency'] = (report['summary']['W_out_kW'] / report['summary']['Q_in_kW']) if report['summary']['Q_in_kW'] > 0 else None
        if warnings:
            report['summary']['warnings'] = warnings

        return {'ok': True, 'report': report}


def _prompt_params_from_input(prompt: str) -> Dict[str, Any]:
    print(prompt)
    print('Enter parameters as key=value pairs, one per line. Blank line to finish.')
    params: Dict[str, Any] = {}
    while True:
        try:
            line = input('param> ').strip()
        except EOFError:
            break
        if line == '':
            break
        if line.lower() == 'cancel':
            raise UserCancel()
        if '=' not in line:
            print('Bad format; use key=value')
            continue
        k, v = line.split('=', 1)
        k = k.strip()
        v = v.strip()
        # try to coerce numeric types
        try:
            if '.' in v:
                val: Any = float(v)
            else:
                val = int(v)
        except Exception:
            # keep as string
            val = v
        params[k] = val
    return params


def _prompt_params_for_gadget(gadget: str, prev_defaults: Dict[str, Any] = None) -> Dict[str, Any]:
    """Prompt the user for gadget parameters one-by-one according to schema.

    Returns a params dict suitable for CycleBuilder.add().
    """
    params: Dict[str, Any] = {}
    schema = GADGET_PARAM_SCHEMA.get(gadget)
    if schema is None:
        # fallback to generic key=value input
        print(f'No structured schema for {gadget}; falling back to free-form key=value entry')
        return _prompt_params_from_input(f'Enter params for {gadget}')

    # ensure we have a defaults dict to draw from (previous state + realistic defaults)
    merged_defaults = _merge_defaults(gadget, prev_defaults)
    for entry in schema:
        key, prompt_text, ptype, extra = entry
        # handle optional defaults
        default = None
        optional = False
        to_K = False
        if isinstance(extra, dict):
            default = extra.get('default')
            optional = extra.get('optional', False)
            to_K = extra.get('to_K', False)
        elif extra == 'to_K':
            to_K = True

        # apply previous defaults for common keys
        if merged_defaults:
            if key == 'P' and 'P' in merged_defaults and default is None:
                default = merged_defaults['P']
            if key.endswith('_C') and 'T' in merged_defaults and default is None:
                # convert K back to C for prompt default
                try:
                    default = merged_defaults['T'] - 273.15
                except Exception:
                    pass

        # For Boiler and Reheater allow choosing enthalpy instead of temperature
        if gadget in ('Boiler', 'Reheater') and key == 'T_C':
            choice = input('Would you like to specify Temperature (T) or outlet enthalpy (h) for this component? Enter T or h [T] (type "cancel" to abort): ').strip().lower()
            if choice.lower() == 'cancel':
                raise UserCancel()
            if choice == '' or choice == 't':
                specify_h = False
            elif choice == 'h':
                specify_h = True
            else:
                specify_h = False
            if specify_h:
                # ask for enthalpy in kJ/kg
                while True:
                    try:
                        hval = input('Enter outlet enthalpy h (kJ/kg) (type "cancel" to abort): ').strip()
                    except EOFError:
                        hval = ''
                    if hval == '':
                        print('Value required; please enter enthalpy')
                        continue
                    if hval.lower() == 'cancel':
                        raise UserCancel()
                    try:
                        hnum = float(hval)
                        params['h'] = hnum
                        break
                    except Exception:
                        print('Bad value; enter numeric enthalpy in kJ/kg')
                # skip the normal T prompt entirely
                continue

        # prompt loop
        while True:
            if default is not None:
                # determine hint origin: previous component or typical value
                hint = ''
                origin = None
                try:
                    if prev_defaults and ((key == 'P' and 'P' in prev_defaults) or (key.endswith('_C') and 'T' in prev_defaults)):
                        origin = 'previous component'
                    elif REALISTIC_DEFAULTS.get(gadget) and ((key == 'P' and 'P' in REALISTIC_DEFAULTS[gadget]) or (key.endswith('_C') and 'T' in REALISTIC_DEFAULTS[gadget])):
                        origin = 'typical value'
                except Exception:
                    origin = None
                if origin:
                    hint = f'({origin} shown)'
                full_prompt = f"{prompt_text} [{default}] {hint}: "
            else:
                full_prompt = f"{prompt_text}: "
            try:
                val_raw = input(full_prompt).strip()
            except EOFError:
                val_raw = ''
            if val_raw.lower() == 'cancel':
                raise UserCancel()
            if val_raw == '':
                if default is not None:
                    val = default
                    break
                if optional:
                    val = None
                    break
                # user left blank and no default
                print('Value required; please enter a value')
                continue

            # coerce types
            try:
                if ptype == 'float':
                    val = float(val_raw)
                elif ptype == 'int':
                    val = int(val_raw)
                else:
                    val = val_raw
            except Exception:
                print('Bad value format; try again')
                continue

            # apply conversions
            if to_K:
                # interpret val as degrees C and convert to K
                val = float(val) + 273.15

            break

        # store special keys mapping: convert *_C to *_K for internal schema
        if key.endswith('_C') and val is not None:
            key_base = key[:-2]
            # convert Celsius input to Kelvin
            try:
                k_val = float(val) + 273.15
            except Exception:
                k_val = val
            if key == 'T_C':
                # main temperature key -> 'T'
                params['T'] = k_val
            else:
                # keep specific name, e.g. 'T_out_C' -> 'T_out_K'
                params[f'{key_base}_K'] = k_val
        else:
            # for ClosedFWH mode, handle subsequent fields
            params[key] = val

    # Post-processing for ClosedFWH: if mode selected as 1 (enthalpy) or 2 (temperature), prompt accordingly
    if gadget == 'ClosedFWH':
        mode = params.get('mode')
        if mode == 1:
            # enthalpy-based
            try:
                h_in = float(input('Enter feedwater inlet enthalpy h_fw_in (kJ/kg): ').strip())
                h_out = float(input('Enter feedwater outlet enthalpy h_fw_out (kJ/kg): ').strip())
            except Exception:
                raise ValueError('Invalid enthalpy inputs for ClosedFWH')
            params['h_fw_in_kJkg'] = h_in
            params['h_fw_out_kJkg'] = h_out
        elif mode == 2:
            try:
                t_in_C = float(input('Enter feedwater inlet temperature (°C): ').strip())
                t_out_C = float(input('Enter feedwater outlet temperature (°C): ').strip())
            except Exception:
                raise ValueError('Invalid temperature inputs for ClosedFWH')
            params['T_fw_in_K'] = t_in_C + 273.15
            params['T_fw_out_K'] = t_out_C + 273.15
            # optional steam inlet temp
            t_steam_raw = input('Optional: enter steam inlet temperature (°C) or blank to skip: ').strip()
            if t_steam_raw != '':
                try:
                    params['T_steam_in_K'] = float(t_steam_raw) + 273.15
                except Exception:
                    pass

    # remove helper keys that shouldn't be stored
    if 'mode' in params:
        params.pop('mode', None)

    return params


def _report_to_text(report: Dict[str, Any]) -> str:
    """Serialize a solver report dict to a readable plain-text report."""
    lines = []
    lines.append('Steam cycle report')
    lines.append('==================')
    per = report.get('per_kg', {})
    summ = report.get('summary', {})
    lines.append('\nPer-kg results:')
    for k, v in per.items():
        lines.append(f'  {k}: {v}')
    lines.append('\nSummary:')
    for k, v in summ.items():
        lines.append(f'  {k}: {v}')
    return '\n'.join(lines)


def _validate_params_for_gadget(gadget: str, params: Dict[str, Any]) -> Tuple[bool, list]:
    """Basic validation rules for gadget params. Returns (ok, issues_list).

    This is lightweight: checks numeric ranges for common fields.
    """
    issues = []
    def must_pos(key):
        v = params.get(key)
        if v is None:
            issues.append(f'{key} missing')
        else:
            try:
                if float(v) <= 0:
                    issues.append(f'{key} must be positive')
            except Exception:
                issues.append(f'{key} must be numeric')

    if gadget in ('Boiler', 'Reheater'):
        must_pos('P')
        # Accept either a temperature 'T' (Kelvin) or an enthalpy 'h' (kJ/kg)
        T = params.get('T')
        hval = params.get('h')
        if T is None and hval is None:
            issues.append('Either T (K) or h (kJ/kg) must be provided')
        if T is not None:
            try:
                if not (200.0 < float(T) < 2000.0):
                    issues.append('T looks out of expected range (K)')
            except Exception:
                issues.append('T must be numeric')
        if hval is not None:
            try:
                float(hval)
            except Exception:
                issues.append('h must be numeric (kJ/kg)')
        eta = params.get('eta')
        if eta is not None:
            try:
                if not (0.0 < float(eta) <= 1.0):
                    issues.append('eta should be between 0 and 1')
            except Exception:
                issues.append('eta must be numeric')
    if gadget == 'Turbine':
        # Accept either P_out (MPa) or T_out_K (Kelvin) target
        P_out = params.get('P_out')
        T_out = params.get('T_out_K')
        if P_out is None and T_out is None:
            issues.append('Turbine requires P_out (MPa) or T_out_C (°C)')
        eta = params.get('eta')
        if eta is not None:
            try:
                if not (0.0 < float(eta) <= 1.0):
                    issues.append('eta should be between 0 and 1')
            except Exception:
                issues.append('eta must be numeric')
    if gadget == 'Pump':
        must_pos('P_in')
        must_pos('P_out')
        eta = params.get('eta')
        if eta is not None:
            try:
                if not (0.0 < float(eta) <= 1.0):
                    issues.append('eta should be between 0 and 1')
            except Exception:
                issues.append('eta must be numeric')
    if gadget == 'Condenser':
        must_pos('P')
    if gadget == 'ClosedFWH':
        # require stage and P_fwh_MPa
        try:
            if int(params.get('stage', -1)) < 0:
                issues.append('stage must be a non-negative integer')
        except Exception:
            issues.append('stage must be integer')
        must_pos('P_fwh_MPa')
        # require either h_fw_in_kJkg & h_fw_out_kJkg OR T_fw_in_K & T_fw_out_K
        if not (('h_fw_in_kJkg' in params and 'h_fw_out_kJkg' in params) or ('T_fw_in_K' in params and 'T_fw_out_K' in params)):
            issues.append('ClosedFWH requires feedwater enthalpy or temperature inputs')

    return (len(issues) == 0, issues)


def run_builder_cli():
    """Simple interactive wizard for building a cycle on the command line."""
    builder = CycleBuilder()
    print('Welcome to the steam-cycle builder wizard')
    while True:
        print('\nCurrent components:')
        for i, c in enumerate(builder.list_components()):
            print(f'  {i}: {c["type"]} {c.get("params",{})}')

        print('\nMenu:')
        print('  1) Add gadget')
        print('  2) Remove gadget')
        print('  4) Close cycle (validate and show summary)')
        print('  5) Export JSON')
        print('  6) Close & solve (compute mass flows for target power)')
        print('  7) Import JSON')
        print('  0) Quit (discard)')
        choice = input('Choose an action: ').strip()
        if choice == '1':
            for idx, g in enumerate(AVAILABLE_GADGETS):
                print(f'  {idx}) {g}')
            sel = input('Select gadget number: ').strip()
            try:
                gi = int(sel)
                if gi < 0 or gi >= len(AVAILABLE_GADGETS):
                    print('Invalid selection')
                    continue
                gname = AVAILABLE_GADGETS[gi]
                # use structured prompts when possible
                # determine previous component outputs and provide as defaults
                prev = None
                prev_params = builder.list_components()[-1]['params'] if len(builder.list_components()) > 0 else None
                prev = _prev_output_state(prev_params) if prev_params is not None else None

                try:
                    params = _prompt_params_for_gadget(gname, prev_defaults=prev)
                except UserCancel:
                    print('Add gadget cancelled; returning to main menu')
                    continue
                except Exception as e:
                    print('Structured prompting failed, falling back to free-form entry:', e)
                    try:
                        params = _prompt_params_from_input(f'Enter params for {gname}')
                    except UserCancel:
                        print('Add gadget cancelled; returning to main menu')
                        continue

                # validate and confirm
                ok, issues = _validate_params_for_gadget(gname, params)
                if not ok:
                    print('Parameter validation issues:')
                    for it in issues:
                        print(' -', it)
                    retry = input('Retry entering parameters? (y/N): ').strip().lower()
                    if retry == 'y':
                        continue
                    else:
                        print('Aborting add gadget')
                        continue

                print('Parameters entered:')
                pprint(params)
                confirm = input('Accept and add gadget? (Y/n): ').strip().lower()
                if confirm == 'n':
                    print('Add cancelled')
                    continue
                builder.add(gname, params)
                print(f'Added {gname}')
            except Exception as e:
                print('Failed to add gadget:', e)
        elif choice == '2':
            sel = input('Index to remove: ').strip()
            try:
                idx = int(sel)
                builder.remove(idx)
                print('Removed')
            except Exception as e:
                print('Remove failed:', e)
        
        elif choice == '4':
            # Close (run solver without scaling) and show per-kg results
            try:
                from main import PropsSI as _PropsSI
            except Exception:
                _PropsSI = None

            res = builder.close_and_solve(_PropsSI, target_power_kW=None)
            if not res.get('ok'):
                print('\nClose failed. Issues:')
                for it in res.get('issues', []):
                    print(' -', it)
            else:
                print('\nClose report (per-kg results):')
                pprint(res['report']['per_kg'])
                if res['report'].get('summary'):
                    print('\nSummary:')
                    pprint(res['report']['summary'])

                save = input('Save full report JSON? (y/N): ').strip().lower()
                if save == 'y':
                    fname = input('Filename (default close_report.json): ').strip() or 'close_report.json'
                    try:
                        with open(fname, 'w') as f:
                            json.dump(res['report'], f, indent=2)
                        print('Saved to', fname)
                    except Exception as e:
                        print('Save failed:', e)

                save_txt = input('Save plain-text report (.txt)? (y/N): ').strip().lower()
                if save_txt == 'y':
                    fname = input('Filename (default close_report.txt): ').strip() or 'close_report.txt'
                    try:
                        text = _report_to_text(res['report'])
                        with open(fname, 'w') as f:
                            f.write(text)
                        print('Saved text report to', fname)
                    except Exception as e:
                        print('Save failed:', e)
        elif choice == '5':
            out = builder.to_dict()
            filename = input('Filename to save (default cycle.json): ').strip() or 'cycle.json'
            try:
                with open(filename, 'w') as f:
                    json.dump(out, f, indent=2)
                print('Saved to', filename)
            except Exception as e:
                print('Save failed:', e)
        elif choice == '6':
            # prompt for target power
            tgt = input('Target power in kW (leave blank to skip scaling): ').strip()
            try:
                target_power_kW = float(tgt) if tgt != '' else None
            except Exception:
                print('Bad target value')
                target_power_kW = None

            # pass PropsSI lazily from main if available
            try:
                from main import PropsSI as _PropsSI
            except Exception:
                _PropsSI = None
            res = builder.close_and_solve(_PropsSI, target_power_kW)
            if not res.get('ok'):
                print('Solve failed. Issues:')
                for it in res.get('issues', []):
                    print(' -', it)
            else:
                print('Solve report:')
                pprint(res['report'])
                # offer to write JSON and TXT reports
                save = input('Save report JSON? (y/N): ').strip().lower()
                if save == 'y':
                    fname = input('Filename (default report.json): ').strip() or 'report.json'
                    try:
                        with open(fname, 'w') as f:
                            json.dump(res['report'], f, indent=2)
                        print('Saved to', fname)
                    except Exception as e:
                        print('Save failed:', e)

                # offer to save a plain-text report
                save_txt = input('Save plain-text report (.txt)? (y/N): ').strip().lower()
                if save_txt == 'y':
                    fname = input('Filename (default report.txt): ').strip() or 'report.txt'
                    try:
                        text = _report_to_text(res['report'])
                        with open(fname, 'w') as f:
                            f.write(text)
                        print('Saved text report to', fname)
                    except Exception as e:
                        print('Save failed:', e)
        elif choice == '0':
            print('Exiting builder.')
            break
        elif choice == '7':
            fname = input('Filename to import (default cycle.json): ').strip() or 'cycle.json'
            try:
                with open(fname, 'r') as f:
                    data = json.load(f)
                builder = CycleBuilder.from_dict(data)
                print('Imported cycle with', len(builder.list_components()), 'components')
            except Exception as e:
                print('Import failed:', e)
        else:
            print('Unknown choice')


if __name__ == '__main__':
    # Support a non-interactive batch mode: `python cycle_builder.py cycle.json 1000`
    if len(sys.argv) > 1:
        fname = sys.argv[1]
        tgt = None
        if len(sys.argv) > 2:
            try:
                tgt = float(sys.argv[2])
            except Exception:
                tgt = None
        try:
            with open(fname, 'r') as f:
                data = json.load(f)
            b = CycleBuilder.from_dict(data)
            try:
                from main import PropsSI as _PropsSI
            except Exception:
                _PropsSI = None
            res = b.close_and_solve(_PropsSI, tgt)
            if not res.get('ok'):
                print('Solve failed:', res.get('issues'))
                sys.exit(2)
            else:
                print('Batch solve report:')
                pprint(res['report'])
                # save report next to input file
                outname = fname.rsplit('.', 1)[0] + '_report.json'
                with open(outname, 'w') as f:
                    json.dump(res['report'], f, indent=2)
                print('Saved report to', outname)
                sys.exit(0)
        except Exception as e:
            print('Batch run failed:', e)
            sys.exit(3)
    else:
        run_builder_cli()
