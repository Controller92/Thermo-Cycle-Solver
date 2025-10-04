
# Updated script with adjusted P_boiler range for steam (0.5-5 MPa) to enable valid designs.
# This allows variability in the porkchop plot by avoiding invalid regions.
# Other models unchanged.

import numpy as np
import matplotlib.pyplot as plt

try:
    from CoolProp.CoolProp import PropsSI
except ImportError:
    print("CoolProp not installed. Install with 'pip install CoolProp' for steam/combined calculations.")
    PropsSI = None

# Common constants
POWER_REQ = 6000  # kW
PROCESS_HEAT_REQ = 30000  # kW
LHV_FUEL = 50000  # kJ/kg
ETA_COMB = 0.98

# --------------------
# Gas Turbine Model (standalone)
# --------------------
def gas_turbine_cogen(r, T3, T1=300, T_stack=423, gamma=1.4, cp=1.005, eta_comb=ETA_COMB):
    k = (gamma - 1) / gamma
    T2 = T1 * r ** k
    T4 = T3 / r ** k
    w_net = cp * ((T3 - T4) - (T2 - T1))
    q_exh = cp * (T4 - T_stack)
    q_in = cp * (T3 - T2) / eta_comb

    if q_exh <= 0:
        return 0, 0, 0, 0

    m_air = PROCESS_HEAT_REQ / q_exh
    power = m_air * w_net
    Q_fuel = m_air * q_in
    util_eff = (power + PROCESS_HEAT_REQ) / Q_fuel if Q_fuel > 0 else 0

    return power, util_eff, m_air, Q_fuel

def optimize_gas_turbine(plot=False, resolution=20):
    r_values = np.linspace(4, 25, resolution)
    T3_values = np.linspace(1100, 1900, resolution)
    
    eff_matrix = np.zeros((len(T3_values), len(r_values)))
    power_matrix = np.zeros((len(T3_values), len(r_values)))
    
    best_eff = 0
    best_params = None
    
    for i, T3 in enumerate(T3_values):
        for j, r in enumerate(r_values):
            power, util_eff, _, _ = gas_turbine_cogen(r, T3)
            eff_matrix[i, j] = util_eff
            power_matrix[i, j] = power
            if abs(power - POWER_REQ) < 200 and util_eff > best_eff:
                best_eff = util_eff
                best_params = (r, T3)
                print(f"Gas: r={r:.1f}, T3={T3:.0f} K, Power={power:.0f} kW, Eff={util_eff:.3f}")

    if best_params:
        print(f"Gas Best: r={best_params[0]:.1f}, T3={best_params[1]:.0f} K, Eff={best_eff:.3f}")
    
    if plot:
        fig, ax = plt.subplots(1, 2, figsize=(14, 6))
        X, Y = np.meshgrid(r_values, T3_values)
        ax[0].contourf(X, Y, eff_matrix, levels=20, cmap='viridis')
        ax[0].set_xlabel('Pressure Ratio (r)')
        ax[0].set_ylabel('TIT (T3, K)')
        ax[0].set_title('Gas Util Eff')
        fig.colorbar(ax[0].contourf(X, Y, eff_matrix, levels=20, cmap='viridis'), ax=ax[0])
        
        ax[1].contourf(X, Y, power_matrix / 1000, levels=20, cmap='plasma')
        ax[1].set_xlabel('Pressure Ratio (r)')
        ax[1].set_ylabel('TIT (T3, K)')
        ax[1].set_title('Gas Power (MW)')
        fig.colorbar(ax[1].contourf(X, Y, power_matrix / 1000, levels=20, cmap='plasma'), ax=ax[1])
        
        plt.savefig('gas_porkchop.png')
        plt.close()
        print("Saved 'gas_porkchop.png'")

# --------------------
# Steam Turbine Model (standalone)
# --------------------
def steam_turbine_cogen(P_boiler_MPa, T3_K,
                        eta_t1=0.88, eta_t2=0.88,
                        eta_p=0.85, eta_gen=0.97, eta_comb=0.98,
                        P_cond_MPa=0.008, T_ext_K=403.15):
    """
    Extraction/condensing steam turbine with process steam at 130 C (saturated vapor).
    Units: MPa, K, kJ/kg, kW. Uses CoolProp (SI internally).
    Returns: (P_e, util_eff, m_dot, Q_in, valid)
    """
    if PropsSI is None:
        return 0, 0, 0, 0, False

    P_b = P_boiler_MPa * 1e6
    P_cond = P_cond_MPa * 1e6
    P_ext = PropsSI('P', 'T', T_ext_K, 'Q', 1, 'Water')  # sat at 130 C

    # Quick validity checks
    if not (P_b > P_ext > P_cond):
        return 0, 0, 0, 0, False

    # Require superheat at boiler pressure
    T_sat_boiler = PropsSI('T', 'P', P_b, 'Q', 1, 'Water')
    if T3_K <= T_sat_boiler:
        return 0, 0, 0, 0, False

    # State 3: superheated inlet
    h3 = PropsSI('H', 'P', P_b, 'T', T3_K, 'Water') / 1000.0
    s3 = PropsSI('S', 'P', P_b, 'T', T3_K, 'Water')

    # Stage 1: expand to P_ext
    h4s = PropsSI('H', 'P', P_ext, 'S', s3, 'Water') / 1000.0
    h4a = h3 - eta_t1 * (h3 - h4s)

    # Stage 2: remaining flow expands to condenser
    s4a = PropsSI('S', 'P', P_ext, 'H', h4a * 1000.0, 'Water')
    h5s = PropsSI('H', 'P', P_cond, 'S', s4a, 'Water') / 1000.0
    h5 = h4a - eta_t2 * (h4a - h5s)

    # Process steam thermodynamics (130 C saturated vapor -> return as saturated liquid)
    h_g_ext = PropsSI('H', 'T', T_ext_K, 'Q', 1, 'Water') / 1000.0
    h_f_ext = PropsSI('H', 'T', T_ext_K, 'Q', 0, 'Water') / 1000.0
    delta_h_proc = h_g_ext - h_f_ext
    if delta_h_proc <= 0:
        return 0, 0, 0, 0, False

    m_ext = PROCESS_HEAT_REQ / delta_h_proc  # kg/s required by process

    # Pump the two liquid returns up to boiler pressure and mix (open heater at boiler P)
    h1 = PropsSI('H', 'P', P_cond, 'Q', 0, 'Water') / 1000.0
    v1 = 1.0 / PropsSI('D', 'P', P_cond, 'Q', 0, 'Water')   # m^3/kg
    h1p = h1 + (P_b - P_cond) * v1 / 1000.0 / eta_p        # kJ/kg

    h6 = h_f_ext
    v6 = 1.0 / PropsSI('D', 'T', T_ext_K, 'Q', 0, 'Water')
    h6p = h6 + (P_b - P_ext) * v6 / 1000.0 / eta_p

    # Mass flow that meets 6 MW electric:
    # P/eta_gen = m_dot*(h3 - h4a) + (m_dot - m_ext)*(h4a - h5)
    A = (h3 - h4a) + (h4a - h5)
    rhs = POWER_REQ / eta_gen + m_ext * (h5 - h4a)
    m_dot = rhs / A
    if not np.isfinite(m_dot) or m_dot <= m_ext:
        return 0, 0, 0, 0, False

    # Mixed feedwater enthalpy at boiler pressure
    h2_mix = ((m_dot - m_ext) * h1p + m_ext * h6p) / m_dot

    # Boiler heat input and utilization efficiency
    Q_in = m_dot * (h3 - h2_mix) / eta_comb             # kW (since kJ/kg * kg/s)
    util_eff = (POWER_REQ + PROCESS_HEAT_REQ) / Q_in if Q_in > 0 else 0

    return POWER_REQ, util_eff, m_dot, Q_in, True


def optimize_steam_turbine(plot=False, resolution=20):
    P_boiler_values = np.linspace(0.5, 5, resolution)  # Adjusted lower range for valid designs
    T3_values = np.linspace(700, 900, resolution)
    
    eff_matrix = np.zeros((len(T3_values), len(P_boiler_values)))
    
    best_eff = 0
    best_params = None
    
    for i, T3 in enumerate(T3_values):
        for j, P_boiler in enumerate(P_boiler_values):
            try:
                power, util_eff, m_dot, Q_in, valid = steam_turbine_cogen(P_boiler, T3)
                if valid:
                    eff_matrix[i, j] = util_eff
                    print(f"Steam: P_boiler={P_boiler:.1f} MPa, T3={T3-273:.0f}°C, m_dot={m_dot:.1f} kg/s, m_ext={(PROCESS_HEAT_REQ / (PropsSI('H', 'P', PropsSI('P', 'T', 403.15, 'Q', 1, 'Water'), 'Q', 0, 'Water') / 1000 - PropsSI('H', 'P', PropsSI('P', 'T', 403.15, 'Q', 1, 'Water'), 'T', T3, 'Water') / 1000)):.1f} kg/s, Q_in={Q_in:.0f} kW, Util Eff={util_eff:.3f}")  # Added m_ext print
                    if util_eff > best_eff:
                        best_eff = util_eff
                        best_params = (P_boiler, T3)
                else:
                    eff_matrix[i, j] = 0
            except:
                eff_matrix[i, j] = 0
    
    if best_params:
        print(f"Steam Best: P_boiler={best_params[0]:.1f} MPa, T3={best_params[1]-273:.0f}°C, Eff={best_eff:.3f}")
    
    if plot:
        fig, ax = plt.subplots(figsize=(8, 6))
        X, Y = np.meshgrid(P_boiler_values, T3_values - 273)
        ax.contourf(X, Y, eff_matrix, levels=20, cmap='viridis')
        ax.set_xlabel('Boiler Pressure (MPa)')
        ax.set_ylabel('Superheat Temp (°C)')
        ax.set_title('Steam Util Eff')
        plt.colorbar(ax.contourf(X, Y, eff_matrix, levels=20, cmap='viridis'))
        plt.tight_layout()
        plt.savefig('steam_porkchop.png')
        plt.close()
        print("Saved 'steam_porkchop.png'")

# --------------------
# Combined Cycle Model
# -------------------- (unchanged, but included for completeness)
def combined_cycle_cogen(r_gas, T3_gas, P_boiler_steam, T3_steam, T1_gas=300, gamma_gas=1.4, cp_gas=1.005, cp_exh=1.1, eta_hrsg=0.85, pinch=20, eta_t=0.9, eta_p=0.8, P_cond=0.008):
    if PropsSI is None:
        return 0, 0, 0, 0, 0, 0

    # Gas turbine part
    k = (gamma_gas - 1) / gamma_gas
    T2_gas = T1_gas * r_gas ** k
    T4_gas = T3_gas / r_gas ** k
    w_net_gas = cp_gas * ((T3_gas - T4_gas) - (T2_gas - T1_gas))
    q_in_gas = cp_gas * (T3_gas - T2_gas) / ETA_COMB

    # Exhaust available heat
    T_stack_min = PropsSI('T', 'P', P_boiler_steam * 1e6, 'Q', 1, 'Water') + pinch
    q_exh_avail = cp_exh * (T4_gas - max(T_stack_min, 423)) * eta_hrsg

    if q_exh_avail <= 0:
        return 0, 0, 0, 0, 0, 0

    # Steam cycle
    T_ext = 403.15
    P_ext = PropsSI('P', 'T', T_ext, 'Q', 1, 'Water') / 1e6

    h3 = PropsSI('H', 'P', P_boiler_steam * 1e6, 'T', T3_steam, 'Water') / 1000
    s3 = PropsSI('S', 'P', P_boiler_steam * 1e6, 'T', T3_steam, 'Water') / 1000

    h4s = PropsSI('H', 'P', P_ext * 1e6, 'S', s3 * 1000, 'Water') / 1000
    h4 = h3 - eta_t * (h3 - h4s)

    s4 = PropsSI('S', 'P', P_ext * 1e6, 'H', h4 * 1000, 'Water') / 1000
    h5s = PropsSI('H', 'P', P_cond * 1e6, 'S', s4 * 1000, 'Water') / 1000
    h5 = h4 - eta_t * (h4 - h5s)

    h1 = PropsSI('H', 'P', P_cond * 1e6, 'Q', 0, 'Water') / 1000
    h6 = PropsSI('H', 'P', P_ext * 1e6, 'Q', 0, 'Water') / 1000
    h2_approx = h1 + 0.001 * (P_boiler_steam - P_cond) * 1e6 / eta_p / 1000  

    delta_h_boiler = h3 - h2_approx  

    delta_h_process = h4 - h6
    if delta_h_process <= 0:
        return 0, 0, 0, 0, 0, 0

    m_ext = PROCESS_HEAT_REQ / delta_h_process

    v_f = 0.001
    w_p = v_f * (P_boiler_steam - P_cond) * 1e6 / eta_p / 1000

    denom = h3 - h5 - w_p
    if denom <= 0:
        return 0, 0, 0, 0, 0, 0

    a = delta_h_boiler / q_exh_avail * w_net_gas + denom

    b = m_ext * (h4 - h5)

    m_steam = (POWER_REQ + b) / a

    if m_steam <= m_ext:
        return 0, 0, 0, 0, 0, 0

    m_air = m_steam * delta_h_boiler / q_exh_avail

    power_gas = m_air * w_net_gas
    power_steam = m_steam * denom - m_ext * (h4 - h5)
    total_power = power_gas + power_steam

    Q_fuel = m_air * q_in_gas

    util_eff = (total_power + PROCESS_HEAT_REQ) / Q_fuel if Q_fuel > 0 else 0

    return total_power, util_eff, m_air, m_steam, m_ext, Q_fuel

def optimize_combined(plot=False, resolution=20):
    r_gas_values = np.linspace(4, 25, resolution)
    T3_gas_values = np.linspace(1100, 1900, resolution)
    
    eff_matrix = np.zeros((len(T3_gas_values), len(r_gas_values)))
    
    best_eff = 0
    best_params = None
    
    for i, T3_gas in enumerate(T3_gas_values):
        for j, r_gas in enumerate(r_gas_values):
            P_boiler = 10  # Fixed
            T3_steam = 800
            try:
                total_power, util_eff, m_air, m_steam, m_ext, Q_fuel = combined_cycle_cogen(r_gas, T3_gas, P_boiler, T3_steam)
                eff_matrix[i, j] = util_eff
                if abs(total_power - POWER_REQ) < 200 and util_eff > best_eff:
                    best_eff = util_eff
                    best_params = (r_gas, T3_gas, P_boiler)
                    print(f"Combined: r_gas={r_gas:.1f}, T3_gas={T3_gas:.0f} K, P_boiler={P_boiler:.1f} MPa, Power={total_power:.0f} kW, Eff={util_eff:.3f}, m_air={m_air:.1f}, m_steam={m_steam:.1f}")
            except:
                eff_matrix[i, j] = 0
    
    if best_params:
        print(f"Combined Best: r_gas={best_params[0]:.1f}, T3_gas={best_params[1]:.0f} K, P_boiler={best_params[2]:.1f} MPa, Eff={best_eff:.3f}")
    
    if plot:
        fig, ax = plt.subplots(figsize=(8, 6))
        X, Y = np.meshgrid(r_gas_values, T3_gas_values)
        ax.contourf(X, Y, eff_matrix, levels=20, cmap='viridis')
        ax.set_xlabel('Gas Pressure Ratio')
        ax.set_ylabel('Gas TIT (K)')
        ax.set_title('Combined Util Eff (fixed P_boiler=10 MPa)')
        plt.colorbar(ax.contourf(X, Y, eff_matrix, levels=20, cmap='viridis'))
        plt.tight_layout()
        plt.savefig('combined_porkchop.png')
        plt.close()
        print("Saved 'combined_porkchop.png'")

# Run all
if __name__ == "__main__":
    print("Gas Optimization:")
    optimize_gas_turbine(plot=True, resolution=20)
    print("\nSteam Optimization:")
    optimize_steam_turbine(plot=True, resolution=20)
    print("\nCombined Optimization:")
    optimize_combined(plot=True, resolution=20)
