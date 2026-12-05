#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ritar SE3:s day-ahead-pris och Forsmark 3:s produktion 2024 – idag (två paneler,
gemensam tidsaxel) och skriver ut hur ofta spotpriset låg under marginalkostnaden B.

  figurer/se3_price_and_forsmark3_2024_2026.png

Indata (cache/): entsoe_spotpris_SE1-4.csv, forsmark3_effekt_2024.csv,
forsmark3_effekt_2025.csv, forsmark3_effekt_2026_till_20261127.csv
15-minutersvärden slås ihop till timmedel så att hela perioden har samma upplösning.
"""
import csv
import datetime as dt
import os
import textwrap
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt

HAR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HAR, "cache")
UT = os.path.join(HAR, "figurer")
START = dt.datetime(2024, 1, 1)
B = 10.0            # Forsmarks marginalkostnad, EUR/MWh (bränsle + avfallsavgift)

plt.rcParams.update({
    "font.size": 13, "axes.titlesize": 16, "axes.labelsize": 13,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#888780", "axes.grid": True, "grid.color": "#e1e0d9",
    "grid.linewidth": 0.8, "xtick.color": "#52514e", "ytick.color": "#52514e",
    "legend.frameon": False, "savefig.dpi": 200,
})


def timmedel(par):
    """[(datetime, värde)] -> {timme: medelvärde}"""
    s, n = defaultdict(float), defaultdict(int)
    for t, v in par:
        h = t.replace(minute=0)
        s[h] += v
        n[h] += 1
    return {h: s[h] / n[h] for h in s}


def tid(s):
    return dt.datetime.strptime(s[:16], "%Y-%m-%d %H:%M")


def las_spot():
    par = []
    with open(os.path.join(CACHE, "entsoe_spotpris_SE1-4.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if d["elomrade"] == "SN3":
                par.append((tid(d["time_utc"]), float(d["pris_EUR_MWh"])))
    return timmedel(par)


def las_f3():
    par = []
    for fil in ("forsmark3_effekt_2024.csv", "forsmark3_effekt_2025.csv",
                "forsmark3_effekt_2026_till_20261127.csv"):
        with open(os.path.join(CACHE, fil), encoding="utf-8") as f:
            for d in csv.DictReader(f):
                if d["P_MW"] != "":
                    par.append((tid(d["time_utc"]), float(d["P_MW"])))
    return timmedel(par)


def rullande(x, y, fonster):
    ut, s, q = [], 0.0, []
    for v in y:
        q.append(v); s += v
        if len(q) > fonster:
            s -= q.pop(0)
        ut.append(s / len(q))
    return ut


def main():
    spot, f3 = las_spot(), las_f3()
    slut = max(f3)
    timmar = sorted(h for h in spot if START <= h <= slut)
    ps = [spot[h] for h in timmar]
    tf = sorted(h for h in f3 if START <= h <= slut)
    pf = [f3[h] for h in tf]

    # Statistik per år: andel timmar med spot < B, och vad F3 producerade då
    print(f"Period {START:%Y-%m-%d} – {slut:%Y-%m-%d %H:%M} UTC")
    for ar in sorted({h.year for h in timmar}):
        hh = [h for h in timmar if h.year == ar]
        under = [h for h in hh if spot[h] < B]
        neg = [h for h in hh if spot[h] < 0]
        mwh_under = sum(f3.get(h, 0) for h in under)
        print(f"{ar}: {len(hh)} h, spot < {B:g}: {len(under)} h ({len(under)/len(hh):.0%}), "
              f"spot < 0: {len(neg)} h, medelspot {sum(spot[h] for h in hh)/len(hh):.1f} EUR/MWh, "
              f"F3 producerade {mwh_under/1e3:.0f} GWh under timmar med spot < B")

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 7.3), sharex=True,
                                 gridspec_kw={"height_ratios": [1.15, 1], "hspace": 0.12})
    a1.plot(timmar, ps, color="#2a78d6", lw=0.4, alpha=0.45, label="Hourly")
    a1.plot(timmar, rullande(timmar, ps, 24 * 7), color="#0c447c", lw=1.8, label="7-day mean")
    a1.axhline(B, color="#e34948", lw=1.3, ls=(0, (4, 3)), label=f"Forsmark marginal cost B ≈ {B:g} EUR/MWh")
    a1.set_ylim(-20, 300)
    a1.set_ylabel("SE3 day-ahead (EUR/MWh)")
    a1.set_title("SE3 day-ahead price and Forsmark 3 output, 2024 – 2026", loc="left", pad=12)
    a1.legend(loc="upper left", ncol=3, fontsize=11)

    a2.fill_between(tf, pf, color="#6250d6", alpha=0.18, lw=0, step="post")
    a2.plot(tf, pf, color="#6250d6", lw=0.7, drawstyle="steps-post")
    a2.set_ylim(0, 1350)
    a2.set_ylabel("Forsmark 3 output (MW)")
    a2.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    a2.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    a2.set_xlim(START, slut)

    notis = (f"Hourly values (15-min data averaged to hours), Jan 2024 – {slut:%d %b %Y}. Prices above "
             "300 EUR/MWh clipped. Sources: ENTSO-E Transparency (day-ahead SE3, actual generation per unit).")
    fig.text(0.01, 0.01, textwrap.fill(notis, 150), fontsize=10, color="#898781", ha="left", va="bottom")
    fig.subplots_adjust(left=0.075, right=0.985, top=0.92, bottom=0.15, hspace=0.12)
    os.makedirs(UT, exist_ok=True)
    ut = os.path.join(UT, "se3_price_and_forsmark3_2024_2026.png")
    fig.savefig(ut)
    print("Sparad:", ut)


if __name__ == "__main__":
    main()
