#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Vilka svenska reaktorer sänker effekten vid låga priser, och syns mFRR-liknande dippar?

  python nedladdning/nedladdning_entsoe_enheter.py 2023-10-01 2026-12-01   (först, > 100 MB, ej i git)
  python analys/svenska_reaktorer.py

För varje reaktor: andel timmar > 8 % under normal effekt (rullande 7-dygns 90:e percentil)
per spotnivå, och antal korta dippar (≥ 20 MW per kvart som återhämtar sig inom 1 h).
ENTSO-E:s per-enhetsdata är timvärden, så korta mFRR-aktiveringar syns i praktiken inte.

Figur: figurer/bakgrund/swedish_reactors_vs_spot.png
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROT, "data")
UT = os.path.join(ROT, "figurer", "bakgrund")
BINS = [-500, 0, 5, 10, 15, 20, 30, 50, 1000]


def main():
    d = pd.read_csv(os.path.join(DATA, "entsoe_produktion_per_enhet_SE.csv"), parse_dates=["time_utc"])
    d = d[d.kraftslag == "Kärnkraft"]
    d["block"] = d.enhet_namn.str.replace(r"\s*G\d+$", "", regex=True)
    q = d.groupby(["block", "time_utc"]).MW.sum().unstack(0).sort_index()
    q.index = pd.to_datetime(q.index, utc=True)
    q15 = q.resample("15min").mean()
    h = q.resample("1h").mean()
    sp = pd.read_csv(os.path.join(DATA, "entsoe_spotpris_SE1-4.csv"))
    sp = sp[sp.elomrade == "SN3"]
    sp["t"] = pd.to_datetime(sp.time_utc, utc=True)
    spot = sp.set_index("t").pris_EUR_MWh.sort_index()
    h = h.join(spot[~spot.index.duplicated()].resample("1h").mean().rename("spot"), how="left")

    rader, kurvor = [], {}
    for b in q.columns:
        x = h[[b, "spot"]].dropna()
        ref = x[b].rolling("7D", center=True, min_periods=24).quantile(0.9)
        y = pd.DataFrame({"red": (x[b] - ref) / ref < -0.08, "spot": x.spot})[(x[b] > 0.5 * ref) & (ref > 300)]
        y["bin"] = pd.cut(y.spot, BINS)
        kurvor[b] = y.groupby("bin", observed=True).red.mean() * 100
        for ar, g in y.groupby(y.index.year):
            z = q15[b][str(ar)]
            dz = z.diff()
            dippar = sum(1 for i in np.where(dz < -20)[0]
                         if 0 < i and i + 4 < len(z) and z.iloc[i + 1:i + 5].max() >= z.iloc[i - 1] - 5)
            rader.append({"block": b, "year": ar, "reduced_h": int(g.red.sum()), "dips": dippar})
    t = pd.DataFrame(rader)
    print(t.to_string(index=False))

    fig, ax = plt.subplots(1, 2, figsize=(15, 5.5))
    cm = plt.get_cmap("tab10")
    for i, (b, c) in enumerate(kurvor.items()):
        ax[0].plot(range(len(c)), c.values, marker="o", color=cm(i), label=b)
    ax[0].set_xticks(range(len(BINS) - 1), ["<0", "0–5", "5–10", "10–15", "15–20", "20–30", "30–50", ">50"])
    ax[0].set_xlabel("SE3 spot price (EUR/MWh, hourly)")
    ax[0].set_ylabel("Share of hours > 8 % below normal (%)")
    ax[0].set_title("Which Swedish reactors reduce at low prices?", loc="left")
    ax[0].legend(fontsize=9)
    t.pivot(index="block", columns="year", values="dips").plot.bar(ax=ax[1], rot=20)
    ax[1].set_ylabel("Count")
    ax[1].set_title("Short dips ≥ 20 MW that recover within 1 h (mFRR-like)", loc="left")
    fig.tight_layout()
    os.makedirs(UT, exist_ok=True)
    fig.savefig(os.path.join(UT, "swedish_reactors_vs_spot.png"), dpi=140)


if __name__ == "__main__":
    main()
