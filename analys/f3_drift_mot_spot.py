#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Sänker F3 redan sin effekt när spotpriset är lågt? (reservbilder i presentationen)

  python analys/f3_drift_mot_spot.py

Jämför varje timmes effekt med F3:s "normala" effekt (rullande 7-dygns 90:e percentil).
En sänkning = minst 80 MW under normalt. Sänkningar nära en UMM-anmälan (6 h före till
48 h efter) räknas som tekniska; övriga som troligen prisdrivna.

Figurer (figurer/bakgrund/):
  f3_output_vs_spot.png            medelavvikelse per spotnivå + våren/sommaren 2024
  f3_price_driven_reductions.png   hur ofta, hur länge, vilken veckodag och vilket klockslag
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROT)
import simulering as sim  # noqa: E402

UT = os.path.join(ROT, "figurer", "bakgrund")
LILA, BLA, ORANGE, ROD = "#5B4FCF", "#1F77D0", "#D9692A", "#D9442A"


def las():
    u = sim.Underlag()
    rader = [(pd.Timestamp(h, tz="UTC"), u.f3[h], sim.spot_timme(u, h), bool(u.karens.get(h, False)))
             for h in sorted(u.f3) if h >= "2018-01-01"]
    d = pd.DataFrame(rader, columns=["t", "P", "spot", "ok"]).set_index("t").sort_index()
    d["ref"] = d.P.rolling("7D", center=True, min_periods=24).quantile(0.9)
    d["dev"] = d.P - d.ref
    e = pd.read_csv(os.path.join(sim.CACHE, "forsmark3_handelser.csv"))
    e["start"] = pd.to_datetime(e.start, utc=True)
    e["stop"] = pd.to_datetime(e.stop, utc=True)
    return d, e


def fig_avvikelse(d, e):
    v = d[d.ok & (d.P > 650) & d.spot.notna() & (d.ref > 1000)].copy()
    fig, ax = plt.subplots(2, 1, figsize=(13, 8.5), gridspec_kw={"height_ratios": [1, 1.2]})
    v["bin"] = pd.cut(v.spot, [-60, -5, 0, 5, 10, 15, 20, 30, 50, 100, 400])
    g = v.groupby("bin", observed=True).dev.agg(["mean", "size"])
    ax[0].bar(range(len(g)), g["mean"], color=LILA)
    for i, (m, n) in enumerate(zip(g["mean"], g["size"])):
        ax[0].text(i, m - 3, f"n={n}", ha="center", va="top", fontsize=9)
    ax[0].set_xticks(range(len(g)), [f"{b.left:.0f}–{b.right:.0f}" for b in g.index])
    ax[0].set_xlabel("SE3 spot price (EUR/MWh, hourly)")
    ax[0].set_ylabel("Mean output vs 7-day normal (MW)")
    ax[0].set_title(f"F3 produces less when the spot price is low ({v.index[0]:%b %Y} – {v.index[-1]:%b %Y}, "
                    "outages excluded)", loc="left")
    ax[0].set_ylim(min(g["mean"]) - 25, 5)
    w = d["2024-04-01":"2024-09-01"]
    a2, a2b = ax[1], ax[1].twinx()
    a2.plot(w.index, w.P, color=LILA, lw=1, label="F3 output")
    a2b.plot(w.index, w.spot, color=BLA, lw=0.8, alpha=0.7, label="Spot SE3")
    a2b.axhline(14, color=ROD, ls="--", lw=1, label="B ≈ 14 EUR/MWh")
    for r in e[(e.stop >= "2024-04-01") & (e.start <= "2024-09-01")].itertuples():
        a2.axvspan(max(r.start, w.index[0]), min(r.stop, w.index[-1]), color="grey", alpha=0.2, lw=0)
    a2.set_ylabel("F3 output (MW)")
    a2b.set_ylabel("Spot (EUR/MWh)")
    a2.set_ylim(0, 1300)
    a2b.set_ylim(-20, 150)
    a2.set_title("Spring–summer 2024: repeated night/weekend reductions when spot is near zero (grey = UMM)",
                 loc="left")
    h1, l1 = a2.get_legend_handles_labels()
    h2, l2 = a2b.get_legend_handles_labels()
    a2.legend(h1 + h2, l1 + l2, loc="lower left", fontsize=9, ncol=3)
    fig.tight_layout()
    fig.savefig(os.path.join(UT, "f3_output_vs_spot.png"), dpi=150)


def fig_episoder(d, e):
    d = d[d.spot.notna()].copy()
    d["umm"] = False
    for r in e.itertuples():
        d.loc[r.start - pd.Timedelta("6h"): r.stop + pd.Timedelta("48h"), "umm"] = True
    v = d[d.ok & (d.P > 650) & (d.ref > 1000) & ~d.umm].copy()
    v["red"] = v.dev < -80
    ev = v[v.red].copy()
    ev["g"] = (ev.index.to_series().diff() != pd.Timedelta("1h")).cumsum()
    ep = ev.groupby("g").agg(start=("P", lambda x: x.index[0]), h=("P", "size"))
    ep = ep[ep.h >= 2]
    lokal = ep.start.dt.tz_convert("Europe/Stockholm")
    ep["wd"], ep["hr"] = lokal.dt.dayofweek, lokal.dt.hour
    timmar = v[v.red & v.index.isin(ev[ev.g.isin(ep.index)].index)]
    median = timmar.spot.median()
    print(f"Prisdrivna sänkningar: {len(ep)} st, medellängd {ep.h.mean():.0f} h, median {ep.h.median():.0f} h, "
          f"medianspot under sänkta timmar {median:.1f} EUR/MWh")
    bins = np.arange(-10, 61, 2.5)
    v["b"] = pd.cut(v.spot.clip(-9.99, 60), bins)
    pr = v.groupby("b", observed=True).red.mean()

    fig = plt.figure(figsize=(14, 13))
    gs = fig.add_gridspec(3, 3, height_ratios=[1, 1.1, 0.9])
    a = fig.add_subplot(gs[0, :2])
    a.bar([b.mid for b in pr.index], pr.values * 100, width=2.2, color=LILA)
    a.axvline(14, color=ROD, ls="--", lw=1.3, label="Our B ≈ 14 EUR/MWh")
    a.axvline(median, color=ORANGE, lw=1.6, label=f"Median spot in reduced hours: {median:.1f}")
    a.set_xlabel("SE3 spot price, hourly (EUR/MWh; ≥ 60 grouped)")
    a.set_ylabel("Share of hours F3 is reduced (%)")
    a.set_title("How often F3 runs > 80 MW below normal, by spot price (no UMM)", loc="left")
    a.legend(fontsize=10)
    a2 = fig.add_subplot(gs[0, 2])
    a2.hist(timmar.spot.clip(-10, 60), bins=bins, color=ORANGE)
    a2.axvline(14, color=ROD, ls="--", lw=1.3)
    a2.set_title("Spot in the reduced hours", loc="left")
    a2.set_xlabel("EUR/MWh")
    a2.set_ylabel("Hours")
    t = fig.add_subplot(gs[1, :])
    t.plot(d.index, d.P, color=LILA, lw=0.6)
    for r in ep.itertuples():
        t.axvspan(r.start, r.start + pd.Timedelta(hours=r.h), color=ORANGE, alpha=0.5, lw=0)
    for r in e[e.stop >= d.index[0]].itertuples():
        t.axvspan(max(r.start, d.index[0]), r.stop, color="grey", alpha=0.25, lw=0)
    t.set_xlim(d.index[0], d.index[-1])
    t.set_ylim(0, 1300)
    t.set_ylabel("F3 output (MW)")
    t.set_title(f"F3 output {d.index[0]:%b %Y} – {d.index[-1]:%b %Y}. Orange = price-driven reductions (no UMM), "
                "grey = UMM", loc="left")
    t.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    b1 = fig.add_subplot(gs[2, 0])
    b1.hist(ep.h, bins=[2, 6, 12, 24, 36, 48, 72, 100], color=LILA, edgecolor="white")
    b1.set_xlabel("Duration (h)")
    b1.set_ylabel("Episodes")
    b1.set_title(f"Duration: mean {ep.h.mean():.0f} h, median {ep.h.median():.0f} h", loc="left")
    b2 = fig.add_subplot(gs[2, 1])
    b2.bar(range(7), ep.wd.value_counts().reindex(range(7), fill_value=0), color=LILA)
    b2.set_xticks(range(7), ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])
    b2.set_title("Weekday the reduction starts (local)", loc="left")
    b2.set_ylabel("Episodes")
    b3 = fig.add_subplot(gs[2, 2])
    b3.bar(range(24), ep.hr.value_counts().reindex(range(24), fill_value=0), color=LILA)
    b3.set_xticks(range(0, 24, 3))
    b3.set_title("Start hour (local)", loc="left")
    b3.set_xlabel("Hour")
    fig.tight_layout()
    fig.savefig(os.path.join(UT, "f3_price_driven_reductions.png"), dpi=140)


if __name__ == "__main__":
    os.makedirs(UT, exist_ok=True)
    d, e = las()
    fig_avvikelse(d, e)
    fig_episoder(d, e)
    print("Sparade figurer i", UT)
