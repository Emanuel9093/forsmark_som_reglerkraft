#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Budkurvor för mFRR nedreglering i SE3, skattade per kalenderkvartal.

CM (kapacitet):  P = f(Q)          stigande, P = CM-pris ned (EUR/MW/h),
                                   Q = upphandlad nedvolym i priskopplade zoner (MW)
Energi (RKM/EAM): S − P = g(Q)     stigande, S = spot SE3, P = nedregleringspris (EUR/MWh),
                                   Q = aktiverad nedvolym i priskopplade zoner (MW)

Energi upp (RKM/EAM): P − S = h(Q) stigande, P = uppregleringspris, Q = aktiverad uppvolym
                                   i priskopplade zoner (MW). Används för F3:s uppbud från
                                   80 %-nivån inne i day-ahead-blocken.

Energikurvan skattas på spot minus nedpris eftersom nedpriset aldrig överstiger
spot och mycket av variationen i P bara är spotnivån.

Skattning: monoton (isoton) regression per kvartal (och per marknad, eftersom
RKM var timvis och EAM är 15-minuters). Kurvorna fylls i så att de täcker hela
volymaxeln:
  - under minsta observerade volym: linjärt från (0, 0)
    (första megawatten kostar nära noll i CM; i energimarknaden ligger de
     första nedbuden nära spot, dvs. S − P nära 0)
  - över största observerade volym: platt på sista värdet

Figurerna ritas i plotta.py.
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


def las_cm(start=MODELL_START):
    """Lista med timmar: {'t': 'YYYY-MM-DD HH:MM' UTC, 'p': SE3 CM-pris ned, 'q': kopplad volym}."""
    H = defaultdict(dict)
    with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            p = d["mFRR Ned Pris (EUR/MW)"]
            H[d["time_utc"][:16]][d["Elområde"]] = (float(p) if p != "" else None,
                                                     float(d["mFRR Ned Volym (MW)"] or 0))
    ut = []
    for t, v in sorted(H.items()):
        if t < start or "SN3" not in v or v["SN3"][0] is None or v["SN3"][1] <= 0:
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


def las_energi(spot=None, start=MODELL_START):
    """Perioder med nedreglering i SE3 (RKM timvis t.o.m. 2025-03-04, EAM 15 min därefter):
    {'t', 'min' (60/15), 'marknad', 'p' nedpris, 'q' kopplad volym, 's' spot}."""
    spot = spot or las_spot()
    H = defaultdict(dict)
    meta = {}
    with open(os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if t < start:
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


def las_energi_upp(spot=None, start=MODELL_START):
    """Perioder med uppreglering i SE3, samma format som las_energi men 'p' = uppris."""
    spot = spot or las_spot()
    H = defaultdict(dict)
    meta = {}
    with open(os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if t < start:
                continue
            p = d["upp_pris"]
            H[t][d["elomrade"]] = (float(p) if p != "" else None, float(d["upp_volym_MW"] or 0))
            meta[t] = (int(d["upplosning_min"]), d["marknad"])
    ut = []
    for t, v in sorted(H.items()):
        if "SN3" not in v or v["SN3"][0] is None or v["SN3"][1] <= 0:
            continue
        s = spot(t)
        if s is None:
            continue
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


def energi_kurvor_upp(rader=None):
    return skatta(rader or las_energi_upp(), lambda r: r["p"] - r["s"])
