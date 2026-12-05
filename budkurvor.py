#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Budkurvor för mFRR nedreglering i SE3, skattade per kalenderkvartal.

CM (kapacitet):  P = f(Q)          stigande, P = CM-pris ned (EUR/MW/h),
                                   Q = upphandlad nedvolym i priskopplade zoner (MW)
Energi (RKM/EAM): S − P = g(Q)     stigande, S = spot SE3, P = nedregleringspris (EUR/MWh),
                                   Q = aktiverad nedvolym i priskopplade zoner (MW)

Energikurvan skattas på spot minus nedpris eftersom nedpriset aldrig överstiger
spot och mycket av variationen i P bara är spotnivån.

Skattning: monoton (isoton) regression per kvartal (och per marknad, eftersom
RKM var timvis och EAM är 15-minuters). Kurvorna fylls i så att de täcker hela
volymaxeln:
  - under minsta observerade volym: linjärt från (0, 0)
    (första megawatten kostar nära noll i CM; i energimarknaden ligger de
     första nedbuden nära spot, dvs. S − P nära 0)
  - över största observerade volym: platt på sista värdet

Kör filen direkt för att rita de kompletta kurvorna (figurer/).
"""
import csv
import datetime as dt
import os
from collections import defaultdict

import numpy as np

HAR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HAR, "cache")
ZON = ("SN1", "SN2", "SN3", "SN4")
MODELL_START = "2024-01-01"   # simuleringen startar här; tidigare kvartal skattas inte


# ---------------------------------------------------------------- kurvor
def isoton(x, y):
    """Icke-avtagande stegkurva (pool adjacent violators). Returnerar (xs, ys)."""
    o = np.argsort(x, kind="stable")
    x, y = np.asarray(x, float)[o], np.asarray(y, float)[o]
    ux, idx = np.unique(x, return_inverse=True)
    w = np.bincount(idx).astype(float)
    m = np.bincount(idx, weights=y) / w
    bx, by, bw = [], [], []
    for xi, mi, wi in zip(ux, m, w):
        bx.append([xi]); by.append(mi); bw.append(wi)
        while len(by) > 1 and by[-2] > by[-1]:
            by[-2] = (by[-2] * bw[-2] + by[-1] * bw[-1]) / (bw[-2] + bw[-1])
            bx[-2] += bx[-1]; bw[-2] += bw[-1]
            bx.pop(); by.pop(); bw.pop()
    return np.array([np.mean(b) for b in bx]), np.array(by)


class Kurva:
    """Monoton kurva ifylld från Q = 0 (linjärt från origo) och platt över Qmax."""

    def __init__(self, q, y):
        xs, ys = isoton(q, y)
        ys = np.maximum(ys, 0.0)
        self.qmin, self.qmax, self.n = float(xs[0]), float(xs[-1]), len(q)
        if xs[0] > 0:
            xs, ys = np.r_[0.0, xs], np.r_[0.0, ys]
        self.xs, self.ys = xs, ys

    def __call__(self, q):
        return np.interp(np.maximum(q, 0.0), self.xs, self.ys)   # platt över Qmax

    def paverkan(self, q, v):
        """Hur mycket kurvan sjunker när v MW nytt utbud läggs in vid volymen q."""
        return self(q) - self(np.maximum(np.asarray(q, float) - v, 0.0))


def kvartal(t):
    """'2024-07-01 10:00...' (UTC) -> '2024 Q3'"""
    return f"{t[:4]} Q{(int(t[5:7]) - 1) // 3 + 1}"


# ---------------------------------------------------------------- data
def kopplad_volym(v, pris_ix, vol_ix):
    p3 = v["SN3"][pris_ix]
    return sum(v[z][vol_ix] for z in ZON if z in v and v[z][pris_ix] is not None
               and abs(v[z][pris_ix] - p3) < 1e-9)


def las_cm():
    """Lista med timmar: {'t': 'YYYY-MM-DD HH:MM' UTC, 'p': SE3 CM-pris ned, 'q': kopplad volym}."""
    H = defaultdict(dict)
    with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            p = d["mFRR Ned Pris (EUR/MW)"]
            H[d["time_utc"][:16]][d["Elområde"]] = (float(p) if p != "" else None,
                                                     float(d["mFRR Ned Volym (MW)"] or 0))
    ut = []
    for t, v in sorted(H.items()):
        if t < MODELL_START or "SN3" not in v or v["SN3"][0] is None or v["SN3"][1] <= 0:
            continue
        ut.append({"t": t, "p": v["SN3"][0], "q": kopplad_volym(v, 0, 1)})
    return ut


def las_spot():
    s15, s60 = {}, {}
    with open(os.path.join(CACHE, "entsoe_spotpris_SE1-4.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if d["elomrade"] == "SN3":
                (s15 if d["upplosning_min"] == "15" else s60)[d["time_utc"][:16]] = float(d["pris_EUR_MWh"])

    def spot(t):
        return s15.get(t, s60.get(t[:14] + "00"))
    return spot


def las_energi(spot=None):
    """Perioder med nedreglering i SE3 (RKM timvis t.o.m. 2025-03-04, EAM 15 min därefter):
    {'t', 'min' (60/15), 'marknad', 'p' nedpris, 'q' kopplad volym, 's' spot}."""
    spot = spot or las_spot()
    H = defaultdict(dict)
    meta = {}
    with open(os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if t < MODELL_START:
                continue
            p = d["ned_pris"]
            H[t][d["elomrade"]] = (float(p) if p != "" else None, float(d["ned_volym_MW"] or 0))
            meta[t] = (int(d["upplosning_min"]), d["marknad"])
    ut = []
    for t, v in sorted(H.items()):
        if "SN3" not in v or v["SN3"][0] is None or v["SN3"][1] <= 0:
            continue
        s = spot(t)
        if s is None:
            continue
        # i RKM-datan är nedpriset = spot när ingen reglering skett; vi har redan filtrerat på volym > 0
        ut.append({"t": t, "min": meta[t][0], "marknad": meta[t][1], "p": v["SN3"][0],
                   "q": kopplad_volym(v, 0, 1), "s": s})
    return ut


def skatta(rader, y):
    """En Kurva per (kvartal, marknad). y: funktion rad -> värde att anpassa."""
    g = defaultdict(list)
    for r in rader:
        g[(kvartal(r["t"]), r.get("marknad", "CM"))].append(r)
    return {k: Kurva(np.array([r["q"] for r in rs]), np.array([y(r) for r in rs])) for k, rs in g.items()}


def cm_kurvor(rader=None):
    return skatta(rader or las_cm(), lambda r: r["p"])


def energi_kurvor(rader=None):
    return skatta(rader or las_energi(), lambda r: r["s"] - r["p"])


# ---------------------------------------------------------------- figurer
def rita():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#888780", "axes.grid": True, "grid.color": "#e1e0d9",
                         "legend.frameon": False, "savefig.dpi": 170})
    ut = os.path.join(HAR, "figurer")
    os.makedirs(ut, exist_ok=True)

    def panel(rader, kurvor, y, fil, titel, ylabel, xlabel, ylim, xmax):
        nycklar = sorted(kurvor)
        kol = 4
        rad = -(-len(nycklar) // kol)
        fig, ax = plt.subplots(rad, kol, figsize=(16, 3.0 * rad + 0.8), sharex=True, sharey=True)
        ax = ax.ravel()
        per = defaultdict(list)
        for r in rader:
            per[(kvartal(r["t"]), r.get("marknad", "CM"))].append(r)
        for a, k in zip(ax, nycklar):
            K = kurvor[k]
            rs = per[k]
            a.scatter([r["q"] for r in rs], [y(r) for r in rs], s=3, color="#888780", alpha=0.18, linewidths=0)
            x = np.linspace(0, xmax, 600)
            obs = (x >= K.qmin) & (x <= K.qmax)
            a.plot(x[obs], K(x[obs]), color="#d85a30", lw=2, label="fitted (observed range)")
            a.plot(x[x <= K.qmin], K(x[x <= K.qmin]), color="#d85a30", lw=1.6, ls=(0, (3, 2)), label="filled in")
            a.plot(x[x >= K.qmax], K(x[x >= K.qmax]), color="#d85a30", lw=1.6, ls=(0, (3, 2)))
            namn = k[0] + ("" if k[1] == "CM" else f" ({k[1]})")
            a.set_title(f"{namn}  n={K.n}", loc="left", fontsize=10)
        for a in ax[len(nycklar):]:
            a.axis("off")
        ax[0].set_ylim(*ylim); ax[0].set_xlim(0, xmax)
        ax[0].legend(fontsize=8, loc="upper left")
        fig.supxlabel(xlabel); fig.supylabel(ylabel)
        fig.suptitle(titel, x=0.01, ha="left")
        fig.tight_layout()
        fig.savefig(os.path.join(ut, fil))
        plt.close(fig)
        print("Sparad:", os.path.join(ut, fil))

    cm = las_cm()
    panel(cm, cm_kurvor(cm), lambda r: r["p"], "model_bid_curves_cm_down_SE3.png",
          "Model input: complete mFRR CM down bid curves per quarter, SE3 "
          "(solid = monotone fit on observed hours, dashed = filled in: linear from 0, flat above max)",
          "CM down price (EUR/MW/h, clipped at 40)", "Procured down capacity, price-coupled zones (MW)",
          (0, 40), 1100)
    en = las_energi()
    panel(en, energi_kurvor(en), lambda r: r["s"] - r["p"], "model_bid_curves_energy_down_SE3.png",
          "Model input: complete down-regulation energy curves per quarter, SE3, as spot − down price "
          "(RKM hourly until Mar 2025, EAM 15-min after; dashed = filled in)",
          "Spot − down price (EUR/MWh, clipped at 150)", "Activated down volume, price-coupled zones (MW)",
          (0, 150), 1100)


if __name__ == "__main__":
    rita()
