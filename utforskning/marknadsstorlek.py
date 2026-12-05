#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hur stora (i euro) var mFRR CM och mFRR-energimarknaden 2024 – idag, per elområde och år?

CM (timvis i Mimer):          sum(volym × pris × 1 h)                      EUR
Energi ned (RKM/EAM):         sum(volym × (spot − nedpris) × Δt)           EUR
Energi upp (RKM/EAM):         sum(volym × (upppris − spot) × Δt)           EUR
  Δt = 1 h (RKM t.o.m. 2025-03-04), 0,25 h (EAM därefter).
Energin redovisas även utan perioder med |pris| > 1000 EUR/MWh (kan justeras i efterhand av SvK).
"""
import csv
import os
import sys
from collections import defaultdict

HAR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HAR, ".."))
import budkurvor as bk  # noqa: E402

CACHE = bk.CACHE
START = "2024-01-01"
ZON = bk.ZON


def main():
    cm = defaultdict(float)                      # (år, zon, riktning) -> EUR
    with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"]
            if t < START:
                continue
            for rikt, pk, vk in (("ned", "mFRR Ned Pris (EUR/MW)", "mFRR Ned Volym (MW)"),
                                 ("upp", "mFRR Upp Pris (EUR/MW)", "mFRR Upp Volym (MW)")):
                if d[pk] and d[vk]:
                    cm[(t[:4], d["Elområde"], rikt)] += float(d[pk]) * float(d[vk])

    spot = {}
    with open(os.path.join(CACHE, "entsoe_spotpris_SE1-4.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            spot[(d["time_utc"][:16], d["elomrade"], d["upplosning_min"])] = float(d["pris_EUR_MWh"])

    def s(t, z):
        return spot.get((t, z, "15"), spot.get((t[:14] + "00", z, "60")))

    en = defaultdict(float)                      # (år, zon, riktning, 'alla'/'exkl') -> EUR
    vol = defaultdict(float)                     # (år, zon, riktning) -> MWh
    saknas = 0
    with open(os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if t < START:
                continue
            z = d["elomrade"]
            dt = int(d["upplosning_min"]) / 60
            sp = s(t, z)
            for rikt, pk, vk, tecken in (("ned", "ned_pris", "ned_volym_MW", 1), ("upp", "upp_pris", "upp_volym_MW", -1)):
                v = float(d[vk] or 0)
                if v <= 0 or d[pk] == "":
                    continue
                if sp is None:
                    saknas += 1
                    continue
                p = float(d[pk])
                belopp = v * tecken * (sp - p) * dt
                k = (t[:4], z, rikt)
                en[k + ("alla",)] += belopp
                vol[k] += v * dt
                if abs(p) <= 1000:
                    en[k + ("exkl",)] += belopp
    if saknas:
        print(f"Varning: {saknas} perioder utan spotpris")

    ar = sorted({k[0] for k in cm} | {k[0] for k in en})
    M = 1e6
    print("\nmFRR CM, betalt till leverantörer (MEUR)          [2026 t.o.m. 28 nov]")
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


if __name__ == "__main__":
    main()
