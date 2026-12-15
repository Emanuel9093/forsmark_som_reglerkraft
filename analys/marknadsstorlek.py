#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Utforskande analyser (skriver bara ut tabeller; figurer görs i plotta.py).

  python analys/marknadsstorlek.py marknad    hur stora mFRR CM och energimarknaden var 2024 – idag
  python analys/marknadsstorlek.py upp        missar vi intäkter genom att inte buda uppreglering?
  python analys/marknadsstorlek.py            båda

Marknadsstorlek:
  CM (timvis i Mimer):   sum(volym × pris × 1 h)
  Energi ned:            sum(volym × (spot − nedpris) × Δt)
  Energi upp:            sum(volym × (upppris − spot) × Δt)
  Δt = 1 h (RKM t.o.m. 2025-03-04), 0,25 h (EAM därefter). Även utan |pris| > 1000 EUR/MWh.

Uppreglering (övre gräns, perfekt framförhållning och pristagare):
  För att buda upp måste F3 gå V MW under max. Per timme:
    alternativkostnad = max(spot − B, 0) × V          (förlorad spotmarginal)
    CM upp            = CM-upppris × V
    EAM upp           = (upppris − B) × V × Δt  i perioder med uppreglering i SE3 och upppris > max(spot, B)
  Vi håller utrymme bara de timmar där CM upp + EAM upp > alternativkostnaden.
"""
import csv
import os
import sys
from collections import defaultdict

import numpy as np

HAR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HAR, ".."))
import budkurvor as bk  # noqa: E402
import simulering as sim  # noqa: E402

CACHE = bk.CACHE
START = "2024-01-01"
ZON = bk.ZON
M = 1e6


def las_spot_alla():
    spot = {}
    with open(os.path.join(CACHE, "entsoe_spotpris_SE1-4.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            spot[(d["time_utc"][:16], d["elomrade"], d["upplosning_min"])] = float(d["pris_EUR_MWh"])
    return lambda t, z: spot.get((t, z, "15"), spot.get((t[:14] + "00", z, "60")))


def marknad():
    cm = defaultdict(float)
    with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"]
            if t < START:
                continue
            for rikt, pk, vk in (("ned", "mFRR Ned Pris (EUR/MW)", "mFRR Ned Volym (MW)"),
                                 ("upp", "mFRR Upp Pris (EUR/MW)", "mFRR Upp Volym (MW)")):
                if d[pk] and d[vk]:
                    cm[(t[:4], d["Elområde"], rikt)] += float(d[pk]) * float(d[vk])
    s = las_spot_alla()
    en, vol = defaultdict(float), defaultdict(float)
    with open(os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if t < START:
                continue
            z, dt_h, sp = d["elomrade"], int(d["upplosning_min"]) / 60, s(d["time_utc"][:16], d["elomrade"])
            for rikt, pk, vk, tecken in (("ned", "ned_pris", "ned_volym_MW", 1), ("upp", "upp_pris", "upp_volym_MW", -1)):
                v = float(d[vk] or 0)
                if v <= 0 or d[pk] == "" or sp is None:
                    continue
                p = float(d[pk])
                belopp = v * tecken * (sp - p) * dt_h
                k = (t[:4], z, rikt)
                en[k + ("alla",)] += belopp
                vol[k] += v * dt_h
                if abs(p) <= 1000:
                    en[k + ("exkl",)] += belopp
    ar = sorted({k[0] for k in cm})
    print("\nmFRR CM, betalt till leverantörer (MEUR)")
    print(f"{'år':5} {'riktn':5} " + " ".join(f"{z:>7}" for z in ZON) + f" {'Sverige':>8}")
    for a in ar:
        for r in ("ned", "upp"):
            v = [cm[(a, z, r)] / M for z in ZON]
            print(f"{a:5} {r:5} " + " ".join(f"{x:7.1f}" for x in v) + f" {sum(v):8.1f}")
    print("\nmFRR energi, spread mot spot (MEUR), inom parentes utan |pris| > 1000")
    print(f"{'år':5} {'riktn':5} " + " ".join(f"{z:>15}" for z in ZON) + f" {'Sverige':>17} {'GWh Sverige':>11}")
    for a in ar:
        for r in ("ned", "upp"):
            v = [(en[(a, z, r, 'alla')] / M, en[(a, z, r, 'exkl')] / M) for z in ZON]
            g = sum(vol[(a, z, r)] for z in ZON) / 1e3
            print(f"{a:5} {r:5} " + " ".join(f"{x:6.1f} ({y:5.1f})" for x, y in v)
                  + f" {sum(x for x, _ in v):7.1f} ({sum(y for _, y in v):6.1f}) {g:11.0f}")


def upp(V=59.0):
    u = sim.Underlag()
    kost = sim.standardkostnad()
    s = las_spot_alla()
    cmupp = {}
    with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if d["Elområde"] == "SN3" and d["mFRR Upp Pris (EUR/MW)"]:
                cmupp[d["time_utc"][:13] + ":00"] = float(d["mFRR Upp Pris (EUR/MW)"])
    eam = defaultdict(list)            # timme -> [(dt_h, upppris, spot)]
    with open(os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if d["elomrade"] == "SN3" and t >= START and float(d["upp_volym_MW"] or 0) > 0 and d["upp_pris"]:
                sp = s(t, "SN3")
                if sp is not None:
                    eam[t[:13] + ":00"].append((int(d["upplosning_min"]) / 60, float(d["upp_pris"]), sp))
    res = defaultdict(lambda: defaultdict(float))
    spread = defaultdict(list)
    for h in u.timmar:
        if u.budvolym(h, u.timme(h)[1], V, 0.90) < V:      # bara timmar då F3 går nära full effekt
            continue
        tt = u.timme(h)[1]
        B = sim.B_eur(kost[tt.year], u.eta(tt))
        sp = s(h, "SN3")
        if sp is None:
            continue
        alt = max(sp - B, 0) * V
        cm = cmupp.get(h, 0.0) * V
        en = sum((p - B) * V * dth for dth, p, spq in eam.get(h, []) if p > max(spq, B))
        for dth, p, spq in eam.get(h, []):
            spread[min(int(spq // 25) * 25, 150)].append(p - spq)
        x = res[h[:4]]
        x["timmar"] += 1
        if cm > alt:                                    # realistisk regel: beslut D-1 på CM-priset
            x["cm_valda"] += 1
            x["cm_netto"] += cm + en - alt
        if cm + en > alt:
            x["valda_timmar"] += 1
            x["netto"] += cm + en - alt
            x["cm"] += cm
            x["eam"] += en
            x["alt"] += alt
    print(f"\nUppreglering, övre gräns för {V:.0f} MW (perfekt framförhållning, pristagare, F3 nära full effekt)")
    print("  perfekt = håller utrymme när CM + EAM upp > förlorad spotmarginal (känner aktiveringarna i förväg)")
    print("  D-1-regel = håller utrymme när CM-upppriset > förlorad spotmarginal, tar sedan de EAM-aktiveringar som kommer")
    print(f"{'år':5} {'timmar':>7} {'valda':>6} {'CM upp':>8} {'EAM upp':>8} {'förlorad spot':>13} {'netto':>8}"
          f" | {'D-1 valda':>9} {'D-1 netto':>9}  (MEUR)")
    for a, x in sorted(res.items()):
        print(f"{a:5} {x['timmar']:7.0f} {x['valda_timmar']:6.0f} {x['cm'] / M:8.2f} {x['eam'] / M:8.2f} "
              f"{x['alt'] / M:13.2f} {x['netto'] / M:8.2f} | {x['cm_valda']:9.0f} {x['cm_netto'] / M:9.2f}")
    print("\nEAM upp i SE3: upppris − spot per spotnivå (perioder med uppreglering, 2024 – idag)")
    print(f"{'spot EUR/MWh':>13} {'n':>6} {'median':>7} {'p90':>7}")
    for k in sorted(spread):
        v = np.array(spread[k])
        print(f"{f'{k}–{k + 25}' if k < 150 else '150+':>13} {len(v):6d} {np.median(v):7.1f} {np.percentile(v, 90):7.1f}")


if __name__ == "__main__":
    val = sys.argv[1:] or ["marknad", "upp"]
    if "marknad" in val:
        marknad()
    if "upp" in val:
        upp()
