#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ritar implicita budkurvor för mFRR nedreglering i SE3 som PNG (för presentation).

  figurer/cm_down_bid_curve_SE3.png     CM-pris ned mot upphandlad volym
  figurer/eam_down_bid_curve_SE3.png    EAM-pris ned mot aktiverad volym
  figurer/spot_minus_eam_down_SE3.png   spot − EAM-pris ned mot aktiverad volym

Volym = summan över alla elområden som har samma pris som SE3 just den
perioden (samma pris => ingen flaskhals => i praktiken en gemensam marknad).

Indata (cache/): mimer_mFRR_CM.csv, mimer_mFRR_EAM.csv, entsoe_spotpris_SE1-4.csv
Kräver matplotlib.  Text i figurerna är på engelska.
"""
import csv
import datetime as dt
import os
import statistics as st
import textwrap
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HAR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HAR, "cache")
UT = os.path.join(HAR, "figurer")
ZON = ("SN1", "SN2", "SN3", "SN4")
FARG = {"2023–24": "#2a78d6", "2025 H1": "#eb6834", "2025 H2": "#1baf7a", "2026": "#6250d6"}
MARK = {"2023–24": "o", "2025 H1": "^", "2025 H2": "s", "2026": "D"}

plt.rcParams.update({
    "font.size": 13, "axes.titlesize": 16, "axes.labelsize": 13,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#888780", "axes.grid": True, "grid.color": "#e1e0d9",
    "grid.linewidth": 0.8, "xtick.color": "#52514e", "ytick.color": "#52514e",
    "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200,
})


def period(t):
    y, m = int(t[:4]), int(t[5:7])
    if y <= 2024:
        return "2023–24"
    if y == 2025:
        return "2025 H1" if m <= 6 else "2025 H2"
    return "2026"


def kopplad_volym(v):
    """v: {zon: (pris, volym)} -> summerad volym för zoner med samma pris som SN3."""
    p3 = v["SN3"][0]
    return sum(v[z][1] for z in ZON if z in v and v[z][0] is not None and abs(v[z][0] - p3) < 1e-9)


def las(fil, pkol, vkol):
    H = defaultdict(dict)
    with open(os.path.join(CACHE, fil), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            p = float(d[pkol]) if d[pkol] != "" else None
            vol = sum(float(d[k]) for k in vkol if d[k] != "")
            H[d["time_utc"]][d["Elområde"]] = (p, vol)
    return H


def medianer(rader, bredd, minst):
    fack = defaultdict(list)
    for q, y in rader:
        fack[int(q // bredd) * bredd + bredd / 2].append(y)
    ut = []
    for k in sorted(fack):
        v = sorted(fack[k])
        if len(v) >= minst:
            ut.append((k, st.median(v), v[int(len(v) * .25)], v[int(len(v) * .75)]))
    return ut


def rita(per_period, titel, ylabel, xlabel, fil, logy=False, ylim=None, xlim=None,
         bredd=20, notis="", reflinjer=()):
    fig, ax = plt.subplots(figsize=(11, 6.2))
    for P, rader in per_period.items():
        if not rader:
            continue
        c = FARG[P]
        steg = max(1, len(rader) // 1500)
        prov = rader[::steg]
        ax.scatter([r[0] for r in prov], [r[1] for r in prov], s=7, color=c, alpha=0.13,
                   marker=MARK[P], linewidths=0, zorder=1)
        m = []
        for r in medianer(rader, bredd, 20):
            if m and r[0] - m[-1][0] > bredd:      # bryt linjen över tomma volymintervall
                m.append((m[-1][0] + bredd / 2, float("nan"), float("nan"), float("nan")))
            m.append(r)
        x = [r[0] for r in m]
        ax.fill_between(x, [r[2] for r in m], [r[3] for r in m], color=c, alpha=0.12, linewidth=0, zorder=2)
        ax.plot(x, [r[1] for r in m], color=c, lw=2.4, marker=MARK[P], ms=5, zorder=3,
                label=f"{P}  (n = {len(rader):,})".replace(",", " "))
    for y, txt in reflinjer:
        ax.axhline(y, color="#888780", lw=1.2, ls=(0, (2, 3)), zorder=0)
        if txt:
            ax.annotate(txt, xy=(1, y), xycoords=("axes fraction", "data"), xytext=(-4, 4),
                        textcoords="offset points", ha="right", va="bottom", fontsize=11, color="#52514e")
    if logy:
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    if ylim:
        ax.set_ylim(*ylim)
    if xlim:
        ax.set_xlim(*xlim)
    ax.set_title(titel, loc="left", pad=12)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.legend(loc="upper left" if not logy else "lower right", fontsize=12)
    if notis:
        fig.text(0.01, 0.01, textwrap.fill(notis, 135), fontsize=10, color="#898781",
                 ha="left", va="bottom", linespacing=1.4)
    fig.tight_layout(rect=(0, 0.08 if notis else 0, 1, 1))
    os.makedirs(UT, exist_ok=True)
    fig.savefig(os.path.join(UT, fil))
    plt.close(fig)
    print("Sparad:", os.path.join(UT, fil))


def cm():
    H = las("mimer_mFRR_CM.csv", "mFRR Ned Pris (EUR/MW)", ["mFRR Ned Volym (MW)"])
    pp = defaultdict(list)
    for t, v in H.items():
        if "SN3" not in v or v["SN3"][0] is None:
            continue
        q, p = kopplad_volym(v), v["SN3"][0]
        if q > 0 and p > 0:
            pp[period(t)].append((q, p))
    rita({P: pp[P] for P in FARG}, "mFRR capacity market (CM), down-regulation – SE3",
         "Capacity price (EUR/MW/h, log scale)", "Procured down capacity in price-coupled zones (MW)",
         "cm_down_bid_curve_SE3.png", logy=True, ylim=(0.2, 200), xlim=(0, 900), bredd=25,
         notis="Hourly results Oct 2023 – Nov 2026. Line: median per 25 MW bin, band: 25–75 %. "
               "Volume = sum over all zones with the same down price as SE3. Source: Svenska kraftnät Mimer.")


def eam_rader():
    H = las("mimer_mFRR_EAM.csv", "mFRR Ner Pris", ["mFRR Ner Volym SA (MW)", "mFRR Ner Volym DA (MW)"])
    ut = []
    for t, v in H.items():
        if "SN3" not in v or v["SN3"][0] is None or v["SN3"][1] <= 0:
            continue
        ut.append((t, kopplad_volym(v), v["SN3"][0]))
    return ut


def eam(rader):
    pp = defaultdict(list)
    for t, q, p in rader:
        pp[period(t)].append((q, p))
    rita({P: pp[P] for P in FARG if P != "2023–24"}, "mFRR energy activation market (EAM), down-regulation – SE3",
         "Marginal down price (EUR/MWh)", "Activated down volume in price-coupled zones (MW)",
         "eam_down_bid_curve_SE3.png", ylim=(-100, 150), xlim=(0, 900), bredd=25,
         reflinjer=((0, ""), (10, "Forsmark marginal cost B ≈ 10 EUR/MWh")),
         notis="15-min periods with down activation in SE3, Mar 2025 – Nov 2026. Line: median per 25 MW bin, "
               "band: 25–75 %. Y-axis clipped. Source: Svenska kraftnät Mimer.")


def spot_minus_eam(rader):
    fil = os.path.join(CACHE, "entsoe_spotpris_SE1-4.csv")
    if not os.path.exists(fil):
        print("Spotpriser saknas – hoppar över spot - EAM.")
        return
    spot15, spot60 = {}, {}
    with open(fil, encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if d["elomrade"] != "SN3":
                continue
            (spot15 if d["upplosning_min"] == "15" else spot60)[d["time_utc"][:16]] = float(d["pris_EUR_MWh"])
    pp = defaultdict(list)
    saknas = 0
    for t, q, p in rader:
        k = t[:16]
        s = spot15.get(k, spot60.get(k[:14] + "00"))
        if s is None:
            saknas += 1
            continue
        pp[period(t)].append((q, s - p))
    print(f"spot - EAM: {saknas} kvartar utan spotpris")
    rita({P: pp[P] for P in FARG if P != "2023–24"},
         "Spot minus EAM down price – SE3 (what a down-regulator earns per MWh vs. spot)",
         "Day-ahead price − EAM down price (EUR/MWh)", "Activated down volume in price-coupled zones (MW)",
         "spot_minus_eam_down_SE3.png", ylim=(-5, 150), xlim=(0, 900), bredd=25,
         reflinjer=((0, ""),),
         notis="15-min periods with down activation in SE3, Mar 2025 – Nov 2026. Day-ahead SE3 from ENTSO-E "
               "(hourly before 1 Oct 2025, 15-min after). Line: median per 25 MW bin, band: 25–75 %.")


if __name__ == "__main__":
    cm()
    r = eam_rader()
    eam(r)
    spot_minus_eam(r)
