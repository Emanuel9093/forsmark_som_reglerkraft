#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Utforskning: hur ser den implicita budkurvan för mFRR CM ned i SE3 ut över tid,
och vilket skattningsfönster ska modellen använda?

Varje timme ger en punkt (upphandlad volym Q, marginalpris P) där SvK:s efterfrågan
skär budtrappan. En monoton (isoton) regression P = f(Q) skattar trappan.

Figurer (utforskning/figurer/, versionshanteras inte):
  cm_kvartal_smamultiplar.png   en panel per kvartal: timmar + monoton kurva
  cm_kvartal_overlagg.png       alla kvartalskurvor i samma diagram
  cm_slumpdagar.png             9 slumpdagar: dagens punkter, dagens kurva, föregående 28 dagars kurva
  cm_backtest.png               prognosfel per fönsterlängd

Backtest: för varje dag D skattas kurvan på dagarna före D (inget tittande framåt)
och används för att prognosticera P för varje timme i D givet dess faktiska Q.
Jämförs mot en platt kurva (medianpriset i fönstret, oberoende av Q).

Volymdefinitioner: "SE3" = bara SE3:s volym, "kopplad" = summan över alla zoner
med samma pris som SE3 den timmen.
"""
import csv
import datetime as dt
import os
import random
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HAR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HAR, "..", "cache")
UT = os.path.join(HAR, "figurer")
ZON = ("SN1", "SN2", "SN3", "SN4")
F3_MW = 31          # Forsmarks möjliga nedregleringsbud

plt.rcParams.update({
    "font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#888780", "axes.grid": True, "grid.color": "#e1e0d9",
    "legend.frameon": False, "savefig.dpi": 130,
})


# ---------- data ----------
def las():
    H = defaultdict(dict)
    lokal = {}
    with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            H[t][d["Elområde"]] = (float(d["mFRR Ned Pris (EUR/MW)"] or "nan"),
                                   float(d["mFRR Ned Volym (MW)"] or 0))
            lokal[t] = d["period_local"]
    rader = []
    for t, v in sorted(H.items()):
        if "SN3" not in v:
            continue
        p3, q3 = v["SN3"]
        if not (q3 > 0 and p3 == p3):
            continue
        qc = sum(v[z][1] for z in ZON if z in v and abs(v[z][0] - p3) < 1e-9)
        rader.append({"dag": dt.date.fromisoformat(lokal[t][:10]), "tim": lokal[t][11:16],
                      "p": p3, "SE3": q3, "kopplad": qc})
    return rader


# ---------- monoton regression (pool adjacent violators) ----------
def isoton(x, y):
    """Returnerar (xs, ys) för en icke-avtagande stegkurva, en punkt per block."""
    o = np.argsort(x, kind="stable")
    x, y = np.asarray(x, float)[o], np.asarray(y, float)[o]
    # slå ihop lika x först
    ux, idx = np.unique(x, return_inverse=True)
    w = np.bincount(idx).astype(float)
    m = np.bincount(idx, weights=y) / w
    bx, by, bw = [], [], []
    for xi, mi, wi in zip(ux, m, w):
        bx.append([xi]); by.append(mi); bw.append(wi)
        while len(by) > 1 and by[-2] > by[-1]:
            ny = (by[-2] * bw[-2] + by[-1] * bw[-1]) / (bw[-2] + bw[-1])
            bx[-2] += bx[-1]; by[-2] = ny; bw[-2] += bw[-1]
            bx.pop(); by.pop(); bw.pop()
    xs = np.array([np.mean(b) for b in bx])
    return xs, np.array(by)


def prognos(kurva, q):
    xs, ys = kurva
    return np.interp(q, xs, ys)


# ---------- figurer ----------
def kvartal(d):
    return f"{d.year} Q{(d.month - 1) // 3 + 1}"


def fig_kvartal(rader, vol):
    grupper = defaultdict(list)
    for r in rader:
        grupper[kvartal(r["dag"])].append(r)
    nycklar = sorted(grupper)
    n = len(nycklar)
    kol = 4
    rad = -(-n // kol)
    fig, ax = plt.subplots(rad, kol, figsize=(16, 3.3 * rad), sharex=True, sharey=True)
    ax = ax.ravel()
    kurvor = {}
    for i, k in enumerate(nycklar):
        g = grupper[k]
        q = np.array([r[vol] for r in g]); p = np.array([r["p"] for r in g])
        kurvor[k] = isoton(q, p)
        ax[i].scatter(q, p, s=4, color="#888780", alpha=0.25, linewidths=0)
        ax[i].plot(*kurvor[k], color="#d85a30", lw=2, drawstyle="steps-mid")
        ax[i].set_title(f"{k}  (n={len(g)}, median {np.median(p):.1f})", fontsize=11, loc="left")
    for j in range(n, len(ax)):
        ax[j].axis("off")
    ax[0].set_ylim(0, 40); ax[0].set_xlim(0, 900 if vol == "kopplad" else 450)
    fig.supxlabel(f"Procured down volume, {'price-coupled zones' if vol == 'kopplad' else 'SE3 only'} (MW)")
    fig.supylabel("CM down price SE3 (EUR/MW/h, clipped at 40)")
    fig.suptitle(f"mFRR CM down SE3 – monotone bid curve per quarter (volume: {vol})", x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(os.path.join(UT, f"cm_kvartal_smamultiplar_{vol}.png"))
    plt.close(fig)

    fig, a = plt.subplots(figsize=(11, 6))
    cmap = plt.get_cmap("viridis")
    for i, k in enumerate(nycklar):
        a.plot(*kurvor[k], color=cmap(i / max(n - 1, 1)), lw=1.8, label=k, drawstyle="steps-mid")
    a.set_yscale("log"); a.set_ylim(0.3, 100)
    a.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    a.set_xlabel(f"Procured down volume, {vol} (MW)"); a.set_ylabel("CM down price (EUR/MW/h, log)")
    a.set_title(f"Quarterly monotone bid curves, SE3 down (volume: {vol}) – dark = old, yellow = new", loc="left")
    a.legend(ncol=2, fontsize=9, loc="upper left")
    fig.tight_layout()
    fig.savefig(os.path.join(UT, f"cm_kvartal_overlagg_{vol}.png"))
    plt.close(fig)


def fig_slumpdagar(rader, vol, fonster=28, antal=9, fro=7):
    per_dag = defaultdict(list)
    for r in rader:
        per_dag[r["dag"]].append(r)
    dagar = sorted(d for d in per_dag if d >= min(per_dag) + dt.timedelta(days=fonster) and len(per_dag[d]) >= 20)
    random.seed(fro)
    valda = sorted(random.sample(dagar, antal))
    fig, ax = plt.subplots(3, 3, figsize=(15, 11))
    for a, d in zip(ax.ravel(), valda):
        g = per_dag[d]
        hist = [r for r in rader if d - dt.timedelta(days=fonster) <= r["dag"] < d]
        qh = np.array([r[vol] for r in hist]); ph = np.array([r["p"] for r in hist])
        q = np.array([r[vol] for r in g]); p = np.array([r["p"] for r in g])
        a.scatter(qh, ph, s=4, color="#b4b2a9", alpha=0.3, linewidths=0, label=f"previous {fonster} days")
        a.plot(*isoton(qh, ph), color="#2a78d6", lw=2, drawstyle="steps-mid", label=f"{fonster}-day curve (prior)")
        a.plot(*isoton(q, p), color="#d85a30", lw=2, drawstyle="steps-mid", label="same-day curve")
        a.scatter(q, p, s=28, color="#d85a30", edgecolor="white", zorder=3, label="hours of the day")
        hi = max(np.percentile(np.concatenate([ph, p]), 97) * 1.2, 3)
        a.set_ylim(0, hi)
        a.set_xlim(0, max(qh.max(), q.max()) * 1.05)
        a.set_title(f"{d}  ({d:%a})", loc="left")
    ax[0, 0].legend(fontsize=8, loc="upper left")
    fig.supxlabel(f"Procured down volume, {vol} (MW)")
    fig.supylabel("CM down price SE3 (EUR/MW/h)")
    fig.suptitle(f"Random days: same-day vs prior {fonster}-day monotone curve (volume: {vol})", x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(os.path.join(UT, f"cm_slumpdagar_{vol}.png"))
    plt.close(fig)


# ---------- backtest ----------
def backtest(rader, vol, fonster=(1, 3, 7, 14, 28, 56, 90, 10000), start=dt.date(2024, 1, 1)):
    per_dag = defaultdict(list)
    for r in rader:
        per_dag[r["dag"]].append(r)
    dagar = sorted(per_dag)
    fel = {f: {"kurva": [], "platt": [], "paverkan": []} for f in fonster}
    for i, d in enumerate(dagar):
        if d < start:
            continue
        g = per_dag[d]
        q = np.array([r[vol] for r in g]); p = np.array([r["p"] for r in g])
        for f in fonster:
            hist = [r for dd in dagar[max(0, i - f):i] if (d - dd).days <= f for r in per_dag[dd]]
            if len(hist) < 12:
                continue
            qh = np.array([r[vol] for r in hist]); ph = np.array([r["p"] for r in hist])
            k = isoton(qh, ph)
            fel[f]["kurva"].extend(np.abs(prognos(k, q) - p))
            fel[f]["platt"].extend(np.abs(np.median(ph) - p))
            # prisfall om F3 lägger till 31 MW utbud: f(Q) - f(Q-31)
            fel[f]["paverkan"].extend(prognos(k, q) - prognos(k, np.maximum(q - F3_MW, 0)))
    return fel


def main():
    os.makedirs(UT, exist_ok=True)
    rader = las()
    print(f"{len(rader)} timmar, {rader[0]['dag']} – {rader[-1]['dag']}")
    for vol in ("SE3", "kopplad"):
        fig_kvartal(rader, vol)
        fig_slumpdagar(rader, vol)

    resultat = {}
    print("\nBacktest 2024-01-01 – slut (prognosfel för CM-pris, EUR/MW/h)")
    print(f"{'volym':8} {'fönster':>8} {'MAE kurva':>10} {'MAE platt':>10} {'median |fel|':>13} {'prisfall 31 MW':>15}")
    for vol in ("SE3", "kopplad"):
        fel = backtest(rader, vol)
        resultat[vol] = fel
        for f, v in fel.items():
            namn = "alla" if f >= 10000 else f"{f} d"
            print(f"{vol:8} {namn:>8} {np.mean(v['kurva']):10.2f} {np.mean(v['platt']):10.2f} "
                  f"{np.median(v['kurva']):13.2f} {np.mean(v['paverkan']):15.2f}")

    fig, a = plt.subplots(figsize=(10, 5.5))
    for vol, c in (("SE3", "#2a78d6"), ("kopplad", "#1baf7a")):
        fel = resultat[vol]
        x = list(range(len(fel)))
        a.plot(x, [np.mean(v["kurva"]) for v in fel.values()], color=c, marker="o", lw=2, label=f"monotone curve, volume {vol}")
        a.plot(x, [np.mean(v["platt"]) for v in fel.values()], color=c, marker="s", lw=1.2, ls="--", label=f"flat (window median), {vol}")
    a.set_xticks(x, ["all" if f >= 10000 else f"{f} d" for f in resultat["SE3"]])
    a.set_xlabel("Estimation window (days before the forecast day)")
    a.set_ylabel("Mean absolute error, CM down price (EUR/MW/h)")
    a.set_title("Out-of-sample backtest 2024–2026: which window predicts the hourly CM price best?", loc="left")
    a.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(UT, "cm_backtest.png"))
    plt.close(fig)
    print("Figurer i", os.path.abspath(UT))


if __name__ == "__main__":
    main()
