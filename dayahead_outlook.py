"""Outlook: F3 offers its top 240 MW day-ahead at price B (produces them only when spot >= B),
and sells 59 MW EAM up-regulation from the lower level. Compared with the base case.
Run: python dayahead_outlook.py  ->  figurer/analysis/outlook_day_ahead_bid.png"""
import sys, os, csv
sys.path.insert(0, os.getcwd()); sys.path.insert(0, os.path.join(os.getcwd(), "utforskning"))
from collections import defaultdict
import simulering as sim, analyser as an
u = sim.Underlag(); kost = sim.standardkostnad(); s = an.las_spot_alla()
up = defaultdict(list)
with open(os.path.join(an.CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
    for d in csv.DictReader(f):
        t = d["time_utc"][:16]
        if d["elomrade"] == "SN3" and t >= "2024-01-01" and float(d["upp_volym_MW"] or 0) > 0 and d["upp_pris"]:
            up[t[:13]].append((int(d["upplosning_min"]) / 60, float(d["upp_pris"])))
dP = 240.0
red = set(); R = defaultdict(lambda: defaultdict(float))
for h in u.timmar:
    if u.f3.get(h, 0) < 1000: continue
    sp = s(h, "SN3")
    if sp is None: continue
    tt = u.timme(h)[1]; y = tt.year; B = sim.B_eur(kost[y], u.eta(tt)); es = kost[y]["eur_sek"]/1e6
    if sp >= B: continue
    red.add(h[:13]); r = R[y]
    r["timmar"] += 1; r["GWh"] += dP/1e3
    r["da"] += (B - sp)*dP*es
    r["upp"] += sum((p-B)*59.0*dt for dt,p in up.get(h[:13],[]) if p > B)*es
    r["upp_kv"] += sum(1 for dt,p in up.get(h[:13],[]) if p > B)
# base case, and what it loses in reduced hours (assume no down-regulation from the reduced level)
per, cmt = sim.simulera(u, kost, "bas", "B", True)
for p in per:
    if p["akt_MW"] > 0:
        y = int(p["t"][:4]); v = p["MWh_el"]*(p["B"]-p["p_ny"])*kost[y]["eur_sek"]/1e6
        R[y]["bas_eam"] += v
        if p["t"][:13] in red: R[y]["tapp_eam"] += v
for c in cmt:
    if c["akt_MW"] > 0:
        y = int(c["t"][:4]); v = c["akt_MW"]*c["p_ny"]*kost[y]["eur_sek"]/1e6
        R[y]["bas_cm"] += v
        if c["t"][:13] in red: R[y]["tapp_cm"] += v
for y in sorted(R):
    r = R[y]; bas = r["bas_eam"]+r["bas_cm"]; ny = bas - r["tapp_eam"] - r["tapp_cm"] + r["da"] + r["upp"]
    print(y, {k: round(v,1) for k,v in r.items()}, "bas", round(bas,1), "outlook", round(ny,1))

# ---- figure: no regulation vs base vs base + DA price bid
import numpy as np, matplotlib.pyplot as plt
import plotta as pl
ar = sorted(R); x = np.arange(len(ar)); w = 0.26
fig, ax = plt.subplots(figsize=(13, 6.3))
g = lambda k: np.array([R[a][k] for a in ar])
ax.bar(x - w, np.zeros(len(ar)) + 0.6, w*0.92, color=pl.GRA)
cm, eam = g("bas_cm"), g("bas_eam")
ax.bar(x, cm, w*0.92, color=pl.MORKBLA); ax.bar(x, eam, w*0.92, bottom=cm, color=pl.MORKBLA, alpha=0.55)
cm2, eam2 = cm - g("tapp_cm"), eam - g("tapp_eam")
b = 0
for v, c, a in [(cm2, pl.MORKBLA, 1), (eam2, pl.MORKBLA, 0.55), (g("da"), "#D9692A", 1), (g("upp"), "#D9692A", 0.5)]:
    ax.bar(x + w, v, w*0.92, bottom=b, color=c, alpha=a); b = b + v
for xi, t in [(x - w, np.zeros(len(ar))), (x, cm + eam), (x + w, b)]:
    for xx, tt in zip(xi, t):
        ax.annotate(f"{tt:.0f}", (xx, tt), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=12)
ax.set_xticks(x, [f"{a}" + (" (to Nov)" if a == ar[-1] else "") for a in ar])
ax.set_ylabel("MSEK per year (extra vs. no regulation)")
ax.set_title("Outlook: adding a day-ahead price bid of 240 MW at B", loc="left", pad=12)
from matplotlib.patches import Patch
ax.legend(handles=[Patch(color=pl.GRA, label="No regulation (reference, 0)"),
                   Patch(color=pl.MORKBLA, label="Base: mFRR down, 59 MW (CM solid, EAM light)"),
                   Patch(color="#D9692A", label="Day-ahead: produce less when spot < B"),
                   Patch(color="#D9692A", alpha=0.5, label="EAM up-regulation from the lower level (59 MW)")],
          loc="upper left", fontsize=10)
ax.set_ylim(0, ax.get_ylim()[1] * 1.15)
pl.notis(fig, "F3 offers its top 240 MW in the day-ahead auction at price B, so it only produces them when spot ≥ B. "
              "In those hours it is at 80 % and loses the base case's mFRR down, but can sell 59 MW EAM up-regulation above B (observed ramp). "
              "Price taker; CM up not included (bought before day-ahead); load-following fuel cost (Elforsk) not included.", 150)
fig.tight_layout(rect=(0, 0.09, 1, 1))
fig.savefig(os.path.join("figurer", "analysis", "outlook_day_ahead_bid.png"), dpi=200)
