import numpy as np
import matplotlib.pyplot as plt

P_nom = 1200.0
P_low = 1100.0
Tf_nom = 1000.0
Void_nom = 40.0

alpha_D = -4.0       # pcm/K
alpha_V = -100.0     # pcm/% void
alpha_Xe = -0.5      # pcm per Xe-enhet

dTf_dP = 0.50        # K/MW
dVoid_dP = 0.03      # procentenheter/MW
tau_fuel = 2.0       # min
tau_void = 1.0       # min

# Jod och Xenon
yield_I = 0.06
yield_Xe = 0.003
lambda_I = np.log(2) / (6.57 * 60)
lambda_Xe = np.log(2) / (9.14 * 60)

# Antagen effektiv utbränningskonstant vid nominell effekt.
burnup_nom = 0.003


# Styrstavar
rod_rate_limit = 20.0    # pcm/min
rod_max = 2000.0         # pcm

# Punkt Kinetik
beta_eff = 650.0         # pcm
kinetics_gain = 0.002

# Reglering
power_rate_limit = 2.0   # maximal önskad effektändring, MW/min
Kp_power = 0.08          # regulatorförstärkning, 1/min

# Tidsinställningar
dt = 1.0                 # min
hours = 60
start_down = 2 * 60      # min: börja sänka effektmålet
start_up = 5 * 60        # min: återställ effektmålet
N = int(hours * 60 / dt) + 1
time = np.arange(N) * dt

# Arrayer
P = np.zeros(N)
Tf = np.zeros(N)
Void = np.zeros(N)
I = np.zeros(N)
Xe = np.zeros(N)

rho_xe = np.zeros(N)
rho_void = np.zeros(N)
rho_doppler = np.zeros(N)
rho_rods = np.zeros(N)
rho_total = np.zeros(N)

# Initialtillstånd
P[0] = P_nom
Tf[0] = Tf_nom
Void[0] = Void_nom

# Initiala jämviktsvärden för jod och xenon
I[0] = yield_I * P_nom / lambda_I
Xe[0] = (yield_Xe * P_nom + lambda_I * I[0]) / (lambda_Xe + burnup_nom)
Xe_ref = Xe[0]


def power_target(t_min):
    if start_down <= t_min < start_up:
        return P_low
    return P_nom



for k in range(1, N):

    target = power_target(time[k])
    error = target - P[k - 1]


    desired_dPdt = Kp_power * error
    desired_dPdt = np.clip(
        desired_dPdt,
        -power_rate_limit,
        power_rate_limit
    )


    rho_D_prev = alpha_D * (Tf[k - 1] - Tf_nom)
    rho_V_prev = alpha_V * (Void[k - 1] - Void_nom)
    rho_Xe_prev = alpha_Xe * (Xe[k - 1] - Xe_ref)

    # Styrstavsreglering
    # dP/dt = kinetics_gain * rho_total * P / beta_eff

    rho_required = (
        desired_dPdt * beta_eff
        / (kinetics_gain * max(P[k - 1], 1.0))
    )

    rho_rods_target = (
        rho_required - rho_D_prev - rho_V_prev - rho_Xe_prev
    )

    rho_rods_target = np.clip(
        rho_rods_target,
        -rod_max,
        rod_max
    )

    # Begränsa hur snabbt styrstavarnas reaktivitet får ändras.
    delta_rho_rods = rho_rods_target - rho_rods[k - 1]
    max_change = rod_rate_limit * dt
    delta_rho_rods = np.clip(
        delta_rho_rods,
        -max_change,
        max_change
    )

    rho_rods[k] = rho_rods[k - 1] + delta_rho_rods

    # Bränsletemperatur
    Tf_eq = Tf_nom + dTf_dP * (P[k - 1] - P_nom)
    dTfdt = (Tf_eq - Tf[k - 1]) / tau_fuel
    Tf[k] = Tf[k - 1] + dTfdt * dt

    # Void
    Void_eq = Void_nom + dVoid_dP * (P[k - 1] - P_nom)
    dVoiddt = (Void_eq - Void[k - 1]) / tau_void
    Void[k] = max(Void[k - 1] + dVoiddt * dt, 0.0)

    # Jod
    dIdt = yield_I * P[k - 1] - lambda_I * I[k - 1]
    I[k] = I[k - 1] + dIdt * dt

    # Xenon
    # Antag att det relativa neutronflödet följer relativ effekt.
    burnup = burnup_nom * P[k - 1] / P_nom
    dXedt = (
        yield_Xe * P[k - 1]
        + lambda_I * I[k - 1]
        - lambda_Xe * Xe[k - 1]
        - burnup * Xe[k - 1]
    )
    Xe[k] = Xe[k - 1] + dXedt * dt

    rho_doppler[k] = alpha_D * (Tf[k] - Tf_nom)
    rho_void[k] = alpha_V * (Void[k] - Void_nom)
    rho_xe[k] = alpha_Xe * (Xe[k] - Xe_ref)

    rho_total[k] = (
        rho_rods[k]
        + rho_doppler[k]
        + rho_void[k]
        + rho_xe[k]
    )


    dPdt = (
        kinetics_gain
        * rho_total[k]
        * P[k - 1]
        / beta_eff
    )

    P[k] = max(P[k - 1] + dPdt * dt, 0.0)


# RESULTAT
# Halterna anges relativt initial jämvikt
I_rel = 100 * I / I[0]
Xe_rel = 100 * Xe / Xe[0]
peak = np.argmax(Xe_rel)

# Regleringstider mäts när effekten ligger inom 1 MW från målet.
down_idx = np.flatnonzero((time >= start_down) & (time < start_up) & (np.abs(P - P_low) <= 1))
up_idx = np.flatnonzero((time >= start_up) & (np.abs(P - P_nom) <= 1))
t_down = time[down_idx[0]] - start_down if down_idx.size else np.nan
t_up = time[up_idx[0]] - start_up if up_idx.size else np.nan

# Genomsnittlig regleringshastighet

down_rate = (P_nom - P_low) / t_down
up_rate = (P_nom - P_low) / t_up



print("RESULTAT")
print(f"Genomsnittlig nedregleringshastighet: {down_rate:.2f} MW/min")
print(f"Genomsnittlig uppregleringshastighet: {up_rate:.2f} MW/min")
print(f"Nedregleringstid (±1 MW): {t_down:.1f} min")
print(f"Uppregleringstid (±1 MW): {t_up:.1f} min")
print(f"Minsta effekt: {P.min():.2f} MW")
print(f"Största relativa xenonhalt: {Xe_rel[peak]:.2f} %")
print(f"Tid för xenonmaximum: {time[peak]/60:.2f} h")
print(f"Minsta relativa jodhalt: {I_rel.min():.2f} %")

plt.figure(figsize=(10, 5))
plt.plot(time/60, P, label="Reaktoreffekt")
plt.axhline(P_low, color="gray", linestyle="--", label="Lågt effektmål")
plt.xlabel("Tid [h]")
plt.ylabel("Effekt [MW]")
plt.title("Reaktoreffekt över tid")
plt.legend()
plt.grid()
plt.tight_layout()
plt.show()

plt.figure(figsize=(10, 5))
plt.plot(time/60, Xe_rel, color="red", label="Xenon-135")
plt.plot(time/60, I_rel, color="blue", label="Jod-135")
plt.axhline(100, color="gray", linestyle="--", label="Initial jämvikt")
plt.xlabel("Tid [h]")
plt.ylabel("Relativ halt [%]")
plt.title("Relativ xenon- och jodhalt över tid")
plt.legend()
plt.grid()
plt.tight_layout()
plt.show()
