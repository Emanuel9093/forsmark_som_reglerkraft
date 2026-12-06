#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Ritar alla våra figurer (text i figurerna på engelska).

  python plotta.py                 alla aktuella figurer
  python plotta.py marknad modell  bara vissa grupper
  python plotta.py gamla           ritar om de gamla figurerna i figurer/old_pictures/

Mappar:
  figurer/resultat/       resultat från simuleringen (basfallet: 59 MW, bud = B, med CM)
  figurer/analysis/       marknadsanalys och modellens indata/metod
  figurer/old_pictures/   figurer som ersatts av en bättre figur eller inte längre används

Grupper och filer:
  marknad      analysis/cm_down_bid_curves_over_time_SE3.png CM-budkurva per kvartal (variation över tid)
               analysis/eam_down_bid_curve_SE3.png        EAM-pris ned mot volym per halvår (variation över tid)
               analysis/eam_up_spread_vs_spot_SE3.png     upppris − spot per spotnivå
               analysis/se3_price_and_forsmark3_2024_2026.png
  modell       analysis/model_bid_curves_cm_down_SE3.png  kompletta kvartalskurvor (modellens indata)
               analysis/model_bid_curves_energy_down_SE3.png
               analysis/f3_efficiency_seasonal.png        verkningsgrad η(t) och termisk effekt
               analysis/clearing_example_plateau.png      hur vårt bud läggs in som en platå
  resultat     resultat/results_annual_scenarios.png      intäkter per år och scenario
               resultat/results_monthly_base.png          basfallet per månad
               resultat/prices_with_and_without_F3.png    CM- och nedpris med/utan oss + aktiveringar
               resultat/activation_price_histogram.png    vilket nedpris vi betalar
               resultat/zoom_day_most_activations.png     ett dygn med många aktiveringar, med ramper
               resultat/fuel_saved_cumulative.png         sparat uran och sparad kostnad
  gamla        old_pictures/spot_minus_eam_down_SE3.png   (samma information som eam_down_bid_curve)
               old_pictures/cm_down_bid_curve_SE3.png     (CM-moln; ritas av "marknad", ersatt av kvartalskurvorna)
               old_pictures/cm_*.png                      utforskning inför valet av budkurva

Volym = summan över alla elområden som har samma pris som SE3 den perioden.
"""
import datetime as dt
import os
import random
import sys
import textwrap
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np

import budkurvor as bk
import simulering as sim

HAR = os.path.dirname(os.path.abspath(__file__))
UT = os.path.join(HAR, "figurer")
UT_RES = os.path.join(UT, "resultat")
UT_ANA = os.path.join(UT, "analysis")
UT_OLD = os.path.join(UT, "old_pictures")

BLA, MORKBLA, ORANGE, GRON, LILA, ROD, GRA = "#2a78d6", "#0c447c", "#eb6834", "#1baf7a", "#6250d6", "#e34948", "#888780"
FARG = {"2024": BLA, "2025 H1": ORANGE, "2025 H2": GRON, "2026": LILA}
MARK = {"2024": "o", "2025 H1": "^", "2025 H2": "s", "2026": "D"}

plt.rcParams.update({
    "font.size": 13, "axes.titlesize": 16, "axes.labelsize": 13,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": GRA, "axes.grid": True, "grid.color": "#e1e0d9",
    "grid.linewidth": 0.8, "xtick.color": "#52514e", "ytick.color": "#52514e",
    "legend.frameon": False, "figure.dpi": 100, "savefig.dpi": 200,
})


# ================================================================ hjälp
def spara(fig, fil, mapp=UT_ANA):
    os.makedirs(mapp, exist_ok=True)
    fig.savefig(os.path.join(mapp, fil))
    plt.close(fig)
    print("Sparad:", os.path.relpath(os.path.join(mapp, fil), HAR))


def notis(fig, text, bredd=150):
    fig.text(0.01, 0.01, textwrap.fill(text, bredd), fontsize=10, color="#898781",
             ha="left", va="bottom", linespacing=1.4)


def tid(t):
    return dt.datetime.strptime(t[:16], "%Y-%m-%d %H:%M")


def period(t):
    y, m = int(t[:4]), int(t[5:7])
    if y <= 2024:
        return "2024"
    if y == 2025:
        return "2025 H1" if m <= 6 else "2025 H2"
    return "2026"


def medianer(rader, bredd, minst):
    fack = defaultdict(list)
    for q, y in rader:
        fack[int(q // bredd) * bredd + bredd / 2].append(y)
    ut = []
    for k in sorted(fack):
        v = np.sort(fack[k])
        if len(v) >= minst:
            ut.append((k, float(np.median(v)), v[int(len(v) * .25)], v[int(len(v) * .75)]))
    return ut


def B_typ():
    k = sim.standardkostnad()[2025]
    return sim.B_eur(k, 0.36)


# ================================================================ marknad
def rita_budmoln(per_period, titel, ylabel, xlabel, fil, logy=False, ylim=None, xlim=None,
                 bredd=25, text="", reflinjer=(), mapp=UT_ANA):
    fig, ax = plt.subplots(figsize=(11, 6.2))
    for P, rader in per_period.items():
        if not rader:
            continue
        c = FARG[P]
        prov = rader[::max(1, len(rader) // 1500)]
        ax.scatter([r[0] for r in prov], [r[1] for r in prov], s=7, color=c, alpha=0.13,
                   marker=MARK[P], linewidths=0, zorder=1)
        m = []
        for r in medianer(rader, bredd, 20):
            if m and r[0] - m[-1][0] > bredd:      # bryt linjen över tomma volymintervall
                m.append((m[-1][0] + bredd / 2, np.nan, np.nan, np.nan))
            m.append(r)
        x = [r[0] for r in m]
        ax.fill_between(x, [r[2] for r in m], [r[3] for r in m], color=c, alpha=0.12, linewidth=0, zorder=2)
        ax.plot(x, [r[1] for r in m], color=c, lw=2.4, marker=MARK[P], ms=5, zorder=3,
                label=f"{P}  (n = {len(rader):,})".replace(",", " "))
    for y, txt in reflinjer:
        ax.axhline(y, color=GRA, lw=1.2, ls=(0, (2, 3)), zorder=0)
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
    if text:
        notis(fig, text, 135)
    fig.tight_layout(rect=(0, 0.08 if text else 0, 1, 1))
    spara(fig, fil, mapp)


def fig_budmoln():
    cm = defaultdict(list)
    for r in bk.las_cm():
        if r["q"] > 0 and r["p"] > 0:
            cm[period(r["t"])].append((r["q"], r["p"]))
    rita_budmoln({P: cm[P] for P in FARG}, "mFRR capacity market (CM), down-regulation – SE3",
                 "Capacity price (EUR/MW/h, log scale)", "Procured down capacity in price-coupled zones (MW)",
                 "cm_down_bid_curve_SE3.png", logy=True, ylim=(0.2, 200), xlim=(0, 900), mapp=UT_OLD,
                 text="Hourly results Jan 2024 – Nov 2026. Line: median per 25 MW bin, band: 25–75 %. "
                      "Volume = sum over all zones with the same down price as SE3. Source: Svenska kraftnät Mimer.")
    en = [r for r in bk.las_energi(start="2025-03-05")]
    pp = defaultdict(list)
    for r in en:
        pp[period(r["t"])].append((r["q"], r["p"]))
    B = B_typ()
    rita_budmoln({P: pp[P] for P in FARG if P != "2024"},
                 "mFRR energy activation market (EAM), down-regulation – SE3",
                 "Marginal down price (EUR/MWh)", "Activated down volume in price-coupled zones (MW)",
                 "eam_down_bid_curve_SE3.png", ylim=(-100, 150), xlim=(0, 900),
                 reflinjer=((0, ""), (B, f"Forsmark variable cost B ≈ {B:.0f} EUR/MWh")),
                 text="15-min periods with down activation in SE3, Mar 2025 – Nov 2026. Line: median per 25 MW bin, "
                      "band: 25–75 %. Y-axis clipped. Source: Svenska kraftnät Mimer.")


def fig_cm_over_tid():
    """CM-budkurvan per kvartal (samma kurvor som modellen använder) – visar hur den skiftar över tid."""
    kurvor = bk.cm_kurvor(bk.las_cm())
    nycklar = sorted(kurvor)
    fig, a = plt.subplots(figsize=(11, 6.2))
    cmap = plt.get_cmap("viridis")
    for i, k in enumerate(nycklar):
        K = kurvor[k]
        x = np.linspace(K.qmin, K.qmax, 400)
        a.plot(x, np.maximum(K(x), 0.3), color=cmap(i / max(len(nycklar) - 1, 1)), lw=2,
               label=k[0] + ("" if k[1] == "CM" else f" ({k[1]})"))
    a.set_yscale("log"); a.set_ylim(0.3, 100); a.set_xlim(0, 1100)
    a.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    a.set_xlabel("Procured down capacity in price-coupled zones (MW)")
    a.set_ylabel("CM down price SE3 (EUR/MW/h, log scale)")
    a.set_title("mFRR CM down, SE3 – bid curve per quarter shifts over time", loc="left")
    a.legend(ncol=2, fontsize=9, loc="lower right", title="dark = early, yellow = recent", title_fontsize=9)
    notis(fig, "Monotone fit per quarter on hourly results, shown over the observed volume range (the model input). "
               "Jan 2024 – Nov 2026. Volume = sum over all zones with the same down price as SE3. Source: Svenska kraftnät Mimer.")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    spara(fig, "cm_down_bid_curves_over_time_SE3.png")


def fig_upp_spread():
    import csv
    spot = bk.las_spot()
    fack = defaultdict(list)
    with open(os.path.join(bk.CACHE, "mimer_mFRR_energi_2020_2026.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            if d["elomrade"] == "SN3" and t >= "2024-01-01" and float(d["upp_volym_MW"] or 0) > 0 and d["upp_pris"]:
                s = spot(t)
                if s is not None:
                    fack[min(max(int(s // 25), -1), 6)].append(float(d["upp_pris"]) - s)
    k = sorted(fack)
    etik = ["< 0" if i < 0 else ("150+" if i == 6 else f"{25 * i}–{25 * i + 25}") for i in k]
    fig, ax = plt.subplots(figsize=(11, 6))
    bp = ax.boxplot([fack[i] for i in k], tick_labels=etik, showfliers=False, whis=(10, 90), patch_artist=True,
                    medianprops={"color": MORKBLA, "lw": 2})
    for b in bp["boxes"]:
        b.set(facecolor="#cfe0f6", edgecolor=BLA)
    for i, kk in enumerate(k, 1):
        ax.annotate(f"n={len(fack[kk])}", (i, 0), xytext=(0, -2), textcoords="offset points",
                    ha="center", va="top", fontsize=9, color=GRA)
    ax.set_xlabel("SE3 day-ahead price (EUR/MWh)")
    ax.set_ylabel("Up-regulation price − spot (EUR/MWh)")
    ax.set_title("mFRR up-regulation premium in SE3 grows with the spot price", loc="left", pad=12)
    notis(fig, "Periods with up-regulation in SE3, Jan 2024 – Nov 2026 (RKM hourly, EAM 15-min). Box: 25–75 %, "
               "whiskers: 10–90 %, line: median. To bid up, F3 must run below maximum and give up spot − B on the "
               "held-back MW – most costly exactly when up-regulation pays most.", 140)
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    spara(fig, "eam_up_spread_vs_spot_SE3.png")


def fig_pris_och_f3(u):
    spot = bk.las_spot()
    start = dt.datetime(2024, 1, 1)
    slut = tid(u.slut)
    tim = [start + dt.timedelta(hours=i) for i in range(int((slut - start).total_seconds() // 3600) + 1)]
    ps, tf, pf = [], [], []
    for t in tim:
        k = t.strftime("%Y-%m-%d %H:%M")
        v = [spot(t.strftime("%Y-%m-%d %H:") + m) for m in ("00", "15", "30", "45")]
        v = [x for x in v if x is not None]
        ps.append(np.mean(v) if v else np.nan)
        if k in u.f3:
            tf.append(t); pf.append(u.f3[k])
    rull = np.convolve(np.nan_to_num(ps), np.ones(168) / 168, mode="same")
    B = B_typ()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 7.3), sharex=True, gridspec_kw={"height_ratios": [1.15, 1]})
    a1.plot(tim, ps, color=BLA, lw=0.4, alpha=0.45, label="Hourly")
    a1.plot(tim, rull, color=MORKBLA, lw=1.8, label="7-day mean")
    a1.axhline(B, color=ROD, lw=1.3, ls=(0, (4, 3)), label=f"Forsmark variable cost B ≈ {B:.0f} EUR/MWh")
    a1.set_ylim(-20, 300)
    a1.set_ylabel("SE3 day-ahead (EUR/MWh)")
    a1.set_title("SE3 day-ahead price and Forsmark 3 output, 2024 – 2026", loc="left", pad=12)
    a1.legend(loc="upper left", ncol=3, fontsize=11)
    a2.fill_between(tf, pf, color=LILA, alpha=0.18, lw=0, step="post")
    a2.plot(tf, pf, color=LILA, lw=0.7, drawstyle="steps-post")
    a2.set_ylim(0, 1350)
    a2.set_ylabel("Forsmark 3 output (MW)")
    a2.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    a2.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    a2.set_xlim(start, slut)
    notis(fig, f"Hourly values (15-min data averaged to hours), Jan 2024 – {slut:%d %b %Y}. Prices above 300 EUR/MWh "
               "clipped. Sources: ENTSO-E Transparency (day-ahead SE3, actual generation per unit).")
    fig.subplots_adjust(left=0.075, right=0.985, top=0.92, bottom=0.15, hspace=0.12)
    spara(fig, "se3_price_and_forsmark3_2024_2026.png")


# ================================================================ modell
def fig_modellkurvor():
    def panel(rader, kurvor, y, fil, titel, ylabel, xlabel, ylim, xmax):
        nycklar = sorted(kurvor)
        kol = 4
        rad = -(-len(nycklar) // kol)
        fig, ax = plt.subplots(rad, kol, figsize=(16, 3.0 * rad + 0.8), sharex=True, sharey=True)
        ax = ax.ravel()
        per = defaultdict(list)
        for r in rader:
            per[(bk.kvartal(r["t"]), r.get("marknad", "CM"))].append(r)
        for a, k in zip(ax, nycklar):
            K, rs = kurvor[k], per[k]
            a.scatter([r["q"] for r in rs], [y(r) for r in rs], s=3, color=GRA, alpha=0.18, linewidths=0)
            x = np.linspace(0, xmax, 600)
            obs = (x >= K.qmin) & (x <= K.qmax)
            a.plot(x[obs], K(x[obs]), color="#d85a30", lw=2, label="fitted (observed range)")
            a.plot(x[x <= K.qmin], K(x[x <= K.qmin]), color="#d85a30", lw=1.6, ls=(0, (3, 2)), label="filled in")
            a.plot(x[x >= K.qmax], K(x[x >= K.qmax]), color="#d85a30", lw=1.6, ls=(0, (3, 2)))
            a.set_title(f"{k[0] + ('' if k[1] == 'CM' else f' ({k[1]})')}  n={K.n}", loc="left", fontsize=10)
        for a in ax[len(nycklar):]:
            a.axis("off")
        ax[0].set_ylim(*ylim); ax[0].set_xlim(0, xmax)
        ax[0].legend(fontsize=8, loc="upper left")
        fig.supxlabel(xlabel); fig.supylabel(ylabel)
        fig.suptitle(titel, x=0.01, ha="left", fontsize=13)
        fig.tight_layout()
        spara(fig, fil)

    with plt.rc_context({"font.size": 10, "axes.titlesize": 10}):
        cm = bk.las_cm()
        panel(cm, bk.cm_kurvor(cm), lambda r: r["p"], "model_bid_curves_cm_down_SE3.png",
              "Model input: complete mFRR CM down bid curves per quarter, SE3 "
              "(solid = monotone fit on observed hours, dashed = filled in: linear from 0, flat above max)",
              "CM down price (EUR/MW/h, clipped at 40)", "Procured down capacity, price-coupled zones (MW)", (0, 40), 1100)
        en = bk.las_energi()
        panel(en, bk.energi_kurvor(en), lambda r: r["s"] - r["p"], "model_bid_curves_energy_down_SE3.png",
              "Model input: complete down-regulation energy curves per quarter, SE3, as spot − down price "
              "(RKM hourly until Mar 2025, EAM 15-min after; dashed = filled in)",
              "Spot − down price (EUR/MWh, clipped at 150)", "Activated down volume, price-coupled zones (MW)",
              (0, 150), 1100)


def fig_verkningsgrad(u):
    eta = u.eta
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(14, 5.8), gridspec_kw={"width_ratios": [1.6, 1]})
    t = [p[0] for p in eta.punkter]
    a1.scatter(t, [p[1] for p in eta.punkter], s=12, color=BLA, alpha=0.6, label="Weekly 95th percentile of output")
    tt = [dt.datetime(2018, 1, 1) + dt.timedelta(days=i) for i in range(0, (tid(u.slut) - dt.datetime(2018, 1, 1)).days, 3)]
    a1.plot(tt, [eta.pmax(x) for x in tt], color=ORANGE, lw=2, label="Fit: level per year + seasonal sine")
    a1.set_ylabel("Full-power electric output (MW)")
    a1.set_ylim(1080, 1260)
    a1.set_title("Forsmark 3 full-power output follows the seasons", loc="left", pad=10)
    a1.legend(loc="lower left", fontsize=11)
    sek = a1.secondary_yaxis("right", functions=(lambda p: 100 * p / sim.P_TH_NOM, lambda e: e * sim.P_TH_NOM / 100))
    sek.set_ylabel("Efficiency η = P_el,max / 3300 MW_th (%)")
    d = np.arange(1, 366)
    ar = 2025
    pm = np.array([eta.pmax(dt.datetime(ar, 1, 1) + dt.timedelta(days=int(i) - 1)) for i in d])
    e = pm / sim.P_TH_NOM
    a2.plot(d, pm, color=MORKBLA, lw=2, label="Full power (3300 MW_th)")
    for andel, c in ((0.90, GRON), (0.80, LILA)):
        a2.plot(d, e * andel * sim.P_TH_NOM, color=c, lw=1.8, ls="--", label=f"{andel:.0%} thermal")
    a2.fill_between(d, e * 0.90 * sim.P_TH_NOM, pm, color=GRON, alpha=0.15, lw=0)
    a2.set_xlim(1, 365)
    a2.set_xticks([1, 91, 182, 274], ["Jan", "Apr", "Jul", "Oct"])
    a2.set_ylabel("Electric output (MW)")
    a2.set_title(f"Bid headroom ({ar} level)", loc="left", pad=10)
    a2.legend(loc="lower left", fontsize=10)
    notis(fig, f"Thermal power is what is regulated: P_th = P_el / η(t). Weeks with ≥ 100 h above 900 MW, 2018–2026. "
               f"Seasonal amplitude ±{np.hypot(eta.a, eta.b):.0f} MW (warmer cooling water in late summer), fit RMSE "
               f"{eta.rmse:.0f} MW. Bid volume = min(ramp limit, P_el − η·P_th,min). Source: ENTSO-E actual generation per unit.", 160)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    spara(fig, "f3_efficiency_seasonal.png")


def fig_klarering_exempel(u, per):
    kand = [p for p in per if p["marknad"] == "EAM" and p["akt_MW"] > 0 and abs(p["akt_MW"] - p["bud_MW"]) < 1e-6
            and -60 < p["p_hist"] < 0 and 250 < p["q"] < 500 and p["t"] >= "2025-06-01"]
    p = kand[len(kand) // 2]
    K = u.K_en[(bk.kvartal(p["t"]), p["marknad"])]
    s, y_hist, q, V, b = p["spot"], p["spot"] - p["p_hist"], p["q"], p["bud_MW"], min(p["B"], p["spot"])
    off = y_hist - float(K(q))
    x = np.linspace(0, q * 1.6, 800)
    ovr = s - (K(x) + off)                                   # övrigas nedpris (fallande)
    x_b = float(np.interp(s - b, K.ys + off, K.xs)) if s - b > K.ys[0] + off else 0.0
    med = np.where(x <= x_b, s - (K(x) + off), np.where(x <= x_b + V, b, s - (K(np.maximum(x - V, 0)) + off)))
    fig, ax = plt.subplots(figsize=(11, 6.3))
    ax.plot(x, ovr, color=GRA, lw=2.2, label="Other bidders (fitted quarterly curve, anchored to the period)")
    ax.plot(x, med, color=ORANGE, lw=2.4, label=f"With Forsmark: {V:.0f} MW plateau at bid {b:.1f} EUR/MWh")
    ax.axvline(q, color=MORKBLA, lw=1.4, ls=":", label=f"SvK down demand Q = {q:.0f} MW")
    ax.axhspan(min(p["p_hist"], p["p_ny"]), max(p["p_hist"], p["p_ny"]), xmin=0, xmax=1, color=GRON, alpha=0.12)
    ax.plot([q], [p["p_hist"]], "o", color=GRA, ms=9)
    ax.plot([q], [p["p_ny"]], "o", color=ORANGE, ms=9)
    ax.annotate(f"price without us: {p['p_hist']:.1f}", (q, p["p_hist"]), xytext=(10, -14), textcoords="offset points", fontsize=11)
    ax.annotate(f"price with us: {p['p_ny']:.1f}", (q, p["p_ny"]), xytext=(10, 6), textcoords="offset points", fontsize=11, color=ORANGE)
    ax.axhline(s, color=BLA, lw=1, ls="--")
    ax.annotate(f"spot {s:.1f}", xy=(1, s), xycoords=("axes fraction", "data"), xytext=(-4, 4), textcoords="offset points",
                ha="right", fontsize=11, color=BLA)
    ax.set_ylim(p["p_hist"] - 40, s + 15)
    ax.set_xlim(0, q * 1.6)
    ax.set_xlabel("Activated down volume, price-coupled zones (MW)")
    ax.set_ylabel("Down-regulation price (EUR/MWh)")
    ax.set_title(f"How our bid enters the merit order – SE3, {p['t']} UTC", loc="left", pad=12)
    ax.legend(loc="lower left", fontsize=11)
    notis(fig, "SvK activates the highest down bids first (the bidder pays the most). Our bid is a limit price: activate us "
               "whenever the down price is below our variable cost B. We push the lowest bids out, so the marginal price rises. "
               "Pay-as-cleared: everyone pays the marginal price.", 140)
    fig.tight_layout(rect=(0, 0.08, 1, 1))
    spara(fig, "clearing_example_plateau.png")


# ================================================================ resultat
def fig_resultat_ar(res):
    fall = [("bas", "B", "Base: 59 MW, bid = B"), ("bas", "0", "Base, bid = 0"),
            ("iaea", "B", "IAEA ramp: 240 MW, bid = B"), ("iaea", "0", "IAEA, bid = 0")]
    ar = sorted({r["ar"] for r in res})
    fig, ax = plt.subplots(figsize=(13, 6.3))
    w = 0.2
    for i, (rf, bud, namn) in enumerate(fall):
        rr = {r["ar"]: r for r in res if r["rampfall"] == rf and r["EAM_bud"] == bud and r["CM"] == "ja"}
        x = np.arange(len(ar)) + (i - 1.5) * w
        k = np.array([rr[a]["EUR_SEK"] for a in ar]) / 1e6
        cm = np.array([rr[a]["CM_intakt_EUR"] for a in ar]) * k
        ex = np.array([rr[a]["EAM_netto_exkl_extrempriser_EUR"] for a in ar]) * k
        alla = np.array([rr[a]["EAM_netto_EUR"] for a in ar]) * k
        c = [MORKBLA, BLA, LILA, "#a99bf0"][i]
        ax.bar(x, cm, w * 0.92, color=c, label=f"{namn} – CM" if i == 0 else None)
        ax.bar(x, ex, w * 0.92, bottom=cm, color=c, alpha=0.55)
        ax.bar(x, alla - ex, w * 0.92, bottom=cm + ex, color="white", edgecolor=c, hatch="///", lw=0.8)
        for xi, tot in zip(x, cm + alla):
            ax.annotate(f"{tot:.0f}", (xi, tot), xytext=(0, 3), textcoords="offset points", ha="center", fontsize=9)
    ax.set_xticks(np.arange(len(ar)), [f"{a}" + (" (to Nov)" if a == ar[-1] else "") for a in ar])
    ax.set_ylabel("MSEK per year")
    ax.set_title("Scenario C: value of mFRR down-regulation for Forsmark 3", loc="left", pad=12)
    from matplotlib.patches import Patch
    h = [Patch(color=c, label=n) for c, (_, _, n) in zip([MORKBLA, BLA, LILA, "#a99bf0"], fall)]
    h += [Patch(color=GRA, label="solid: CM revenue"), Patch(color=GRA, alpha=0.55, label="light: EAM net"),
          Patch(facecolor="white", edgecolor=GRA, hatch="///", label="hatched: EAM from |price| > 1000")]
    ax.legend(handles=h, loc="upper left", fontsize=10, ncol=2)
    ax.set_ylim(0, ax.get_ylim()[1] * 1.25)
    notis(fig, "EAM net = saved variable cost B (fuel, waste fee, variable O&M; Leo's cost assumptions) minus the down price "
               "paid. CM bid 0.1 EUR/MW/h. Extreme prices (−10 000 and −4 750 EUR/MWh in 2025) may be adjusted ex post by SvK. "
               "The IAEA case takes more than half of SE3's own CM down market – only possible through zone coupling.", 150)
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    spara(fig, "results_annual_scenarios.png", UT_RES)


def fig_resultat_manad(per, cmt, kost):
    m = defaultdict(lambda: defaultdict(float))
    for p in per:
        if p["akt_MW"] > 0:
            k = kost[int(p["t"][:4])]["eur_sek"] / 1e6
            x = m[p["t"][:7]]
            v = p["MWh_el"] * (p["B"] - p["p_ny"]) * k
            x["eam"] += v if abs(p["p_hist"]) <= sim.EXTREM_PRIS else 0
            x["extrem"] += v if abs(p["p_hist"]) > sim.EXTREM_PRIS else 0
            x["gwh"] += p["MWh_el"] / 1e3
    for r in cmt:
        if r["akt_MW"] > 0:
            m[r["t"][:7]]["cm"] += r["akt_MW"] * r["p_ny"] * kost[int(r["t"][:4])]["eur_sek"] / 1e6
    mn = sorted(m)
    x = [dt.datetime.strptime(k + "-15", "%Y-%m-%d") for k in mn]
    cm = np.array([m[k]["cm"] for k in mn]); ea = np.array([m[k]["eam"] for k in mn]); ex = np.array([m[k]["extrem"] for k in mn])
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13, 7.5), sharex=True, gridspec_kw={"height_ratios": [1.5, 1]})
    a1.bar(x, cm, 24, color=MORKBLA, label="CM revenue")
    a1.bar(x, ea, 24, bottom=cm, color=ORANGE, label="EAM net (|price| ≤ 1000)")
    a1.bar(x, ex, 24, bottom=cm + np.maximum(ea, 0), color="white", edgecolor=ORANGE, hatch="///", label="EAM net from |price| > 1000")
    a1.set_ylabel("MSEK per month")
    a1.set_title("Base case (59 MW, bid = B): monthly value and activated energy", loc="left", pad=12)
    a1.legend(loc="upper left", fontsize=11)
    a2.bar(x, [m[k]["gwh"] for k in mn], 24, color=GRON)
    a2.set_ylabel("Activated down energy (GWh)")
    a2.axvline(dt.datetime(2025, 3, 5), color=GRA, ls=":", lw=1.3)
    a2.annotate("EAM starts (15-min)", (dt.datetime(2025, 3, 5), a2.get_ylim()[1] * 0.9), xytext=(5, 0),
                textcoords="offset points", fontsize=10, color="#52514e")
    a2.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    a2.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    notis(fig, "Months without bars: F3 unavailable (outage or 14-day quarantine after restart) or no profitable activations. "
               "Before 5 Mar 2025 the energy market was RKM (hourly).")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    spara(fig, "results_monthly_base.png", UT_RES)


def fig_priser_med_utan(per, cmt):
    def vecka(t):
        d = tid(t).date()
        return d - dt.timedelta(days=d.weekday())
    cmv = defaultdict(lambda: [0.0, 0.0, 0])
    for r in cmt:
        x = cmv[vecka(r["t"])]
        x[0] += r["p_hist"]; x[1] += r["p_ny"]; x[2] += 1
    env = defaultdict(lambda: [0.0, 0.0, 0.0])
    akt = defaultdict(float)
    for p in per:
        w = vecka(p["t"])
        vikt = p["q"] * p["min"] / 60
        x = env[w]
        x[0] += p["p_hist"] * vikt; x[1] += p["p_ny"] * vikt; x[2] += vikt
        akt[w] += p["MWh_el"]
    vc = sorted(cmv)
    ve = sorted(env)
    fig, (a1, a2, a3) = plt.subplots(3, 1, figsize=(13, 9.5), sharex=True, gridspec_kw={"height_ratios": [1, 1, 0.7]})
    a1.plot(vc, [cmv[w][0] / cmv[w][2] for w in vc], color=GRA, lw=1.6, label="Historical")
    a1.plot(vc, [cmv[w][1] / cmv[w][2] for w in vc], color=MORKBLA, lw=1.6, label="With Forsmark 3 (59 MW)")
    a1.set_ylabel("EUR/MW/h")
    a1.set_title("CM down price SE3, weekly mean", loc="left", fontsize=13)
    a1.legend(loc="upper right", fontsize=11)
    a2.plot(ve, [env[w][0] / env[w][2] for w in ve], color=GRA, lw=1.6, label="Historical")
    a2.plot(ve, [env[w][1] / env[w][2] for w in ve], color=ORANGE, lw=1.6, label="With Forsmark 3")
    a2.axhline(0, color=GRA, lw=0.8)
    a2.set_ylim(-150, 120)
    a2.set_ylabel("EUR/MWh")
    a2.set_title("Down-regulation price SE3, weekly volume-weighted mean over down-regulated periods (clipped)", loc="left", fontsize=13)
    a2.legend(loc="lower left", fontsize=11)
    a3.bar(sorted(akt), [akt[w] / 1e3 for w in sorted(akt)], 6, color=GRON)
    a3.set_ylabel("GWh / week")
    a3.set_title("Forsmark 3 activated down energy", loc="left", fontsize=13)
    a3.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    a3.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    notis(fig, "Base case: 59 MW, EAM bid = variable cost B, CM bid 0.1 EUR/MW/h. Our volume lowers the CM price (more supply) "
               "and raises the down price (we replace the lowest bids). Price impact from the quarterly bid curves.")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    spara(fig, "prices_with_and_without_F3.png", UT_RES)


def fig_aktiveringspris(per):
    a = [p for p in per if p["akt_MW"] > 0]
    pris = np.array([p["p_ny"] for p in a]); e = np.array([p["MWh_el"] for p in a])
    B = np.average([p["B"] for p in a], weights=e)
    fig, ax = plt.subplots(figsize=(11, 6))
    bins = np.arange(-150, 31, 5)
    ax.hist(np.clip(pris, -150, 29.9), bins=bins, weights=e / 1e3, color=ORANGE, alpha=0.85, edgecolor="white")
    ax.axvline(B, color=ROD, lw=1.8, ls="--")
    ax.annotate(f"our bid = variable cost B ≈ {B:.0f}", (B, ax.get_ylim()[1] * 0.92), xytext=(-6, 0),
                textcoords="offset points", ha="right", fontsize=11, color=ROD)
    ax.axvline(0, color=GRA, lw=1)
    andel = e[pris < 0].sum() / e.sum()
    ax.set_xlabel("Down-regulation price paid (EUR/MWh, below −150 collected in the first bar)")
    ax.set_ylabel("Activated energy (GWh)")
    ax.set_title(f"We are activated when the down price is below B – {andel:.0%} of the energy at negative prices",
                 loc="left", pad=12, fontsize=14)
    notis(fig, f"Base case, Jan 2024 – Nov 2026, {e.sum() / 1e3:.0f} GWh. Negative price = SvK pays Forsmark to reduce output. "
               "Gain per MWh = B − price.")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    spara(fig, "activation_price_histogram.png", UT_RES)


def fig_zoom(u, per):
    # EAM-dygnet med flest av/på-växlingar (visar kvartsdynamiken), bland dygn med minst 40 aktiverade kvartar
    dag, akt_kv = defaultdict(float), defaultdict(set)
    for p in per:
        if p["marknad"] == "EAM":
            dag[p["t"][:10]] += p["MWh_el"]
            if p["akt_MW"] > 0:
                akt_kv[p["t"][:10]].add(p["t"][11:16])
    def vaxlingar(d):
        tider = [f"{h:02d}:{m:02d}" for h in range(24) for m in (0, 15, 30, 45)]
        on = [t in akt_kv[d] for t in tider]
        return sum(a != b for a, b in zip(on, on[1:]))
    d = max((d for d in akt_kv if len(akt_kv[d]) >= 40), key=vaxlingar)
    pp = sorted((p for p in per if p["t"][:10] == d), key=lambda p: p["t"])
    spot = bk.las_spot()
    t0 = tid(d + " 00:00")
    kv = [t0 + dt.timedelta(minutes=15 * i) for i in range(96)]
    nyckel = {p["t"][:16]: p for p in pp}
    hist, ny, s, akt, base = [], [], [], [], []
    for t in kv:
        k = t.strftime("%Y-%m-%d %H:%M")
        p = nyckel.get(k) or nyckel.get(t.strftime("%Y-%m-%d %H:00"))
        s.append(spot(k))
        hist.append(p["p_hist"] if p else np.nan)
        ny.append(p["p_ny"] if p else np.nan)
        akt.append(p["akt_MW"] if p else 0.0)
        base.append(u.f3.get(t.strftime("%Y-%m-%d %H:00"), np.nan))
    B = np.mean([p["B"] for p in pp])
    base = np.array(base); akt = np.array(akt)
    # Minutprofil enligt standardprodukten: ramp mellan T−5 och T+5 kring varje kvartsgräns
    # (aktivering och avaktivering). Energin per kvart blir då exakt V·15 min.
    m = np.arange(-15, 24 * 60 + 15)
    kx, ky = [], []
    for i in range(96):
        kx += [15 * i - 5, 15 * i + 5]
        ky += [akt[i - 1] if i else 0.0, akt[i]]
    kx.append(24 * 60 + 5); ky.append(0.0)
    avv = np.interp(m, kx, ky)
    t_m = [t0 + dt.timedelta(minutes=int(x)) for x in m]
    bas_m = np.array([base[min(max(int(x) // 15, 0), 95)] for x in m])
    # 3-timmarsfönster med flest växlingar för detaljpanelen
    on = akt > 0
    vx = [sum(on[j] != on[j - 1] for j in range(i + 1, i + 12)) for i in range(96 - 12)]
    i0 = int(np.argmax(vx)); f0, f1 = kv[i0], kv[i0] + dt.timedelta(hours=3)

    fig, (a1, a2, a3) = plt.subplots(3, 1, figsize=(13, 11), gridspec_kw={"height_ratios": [1.2, 1, 1.1]})
    a1.step(kv, s, where="post", color=BLA, lw=1.8, label="Spot SE3")
    a1.step(kv, hist, where="post", color=GRA, lw=1.8, label="Down price, historical")
    a1.step(kv, ny, where="post", color=ORANGE, lw=1.8, label="Down price with Forsmark 3")
    a1.axhline(B, color=ROD, lw=1.3, ls="--", label=f"Our bid = B ≈ {B:.0f}")
    a1.set_ylabel("EUR/MWh")
    lo = np.nanmin(hist + [0]) if np.isfinite(np.nanmin(hist + [0])) else -50
    a1.set_ylim(max(lo - 10, -300), np.nanmax(s) + 15)
    a1.set_title(f"Zoom: {d} – many activations ({len(akt_kv[d])} activated quarters, {dag[d]:.0f} MWh)", loc="left", pad=12)
    a1.legend(loc="lower left", fontsize=10, ncol=2)
    a2.plot(t_m, bas_m, color=GRA, lw=1.6, label="Planned output (actual, no mFRR)")
    a2.plot(t_m, bas_m - avv, color=LILA, lw=1.6, label="With activations (ramp T−5 to T+5)")
    a2.fill_between(t_m, bas_m - avv, bas_m, color=LILA, alpha=0.2, lw=0)
    a2.axvspan(f0, f1, color=ORANGE, alpha=0.08, lw=0, label="Detail below")
    a2.set_ylabel("Electric output (MW)")
    a2.set_ylim(np.nanmin(base - akt) - 40, np.nanmax(base) + 20)
    a2.legend(loc="lower left", fontsize=10, ncol=3)
    for a in (a1, a2):
        a.set_xlim(kv[0], kv[0] + dt.timedelta(days=1))
        a.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    # detaljpanel
    sel = [(t >= f0 - dt.timedelta(minutes=10)) and (t <= f1 + dt.timedelta(minutes=10)) for t in t_m]
    tm = [t for t, k in zip(t_m, sel) if k]; avd = avv[np.array(sel)]
    for i in range(i0, i0 + 12):
        if akt[i] > 0:
            a3.axvspan(kv[i], kv[i] + dt.timedelta(minutes=15), color=LILA, alpha=0.10, lw=0)
    a3.step(kv[i0:i0 + 13], list(-akt[i0:i0 + 13]), where="post", color=GRA, lw=1.2, ls="--",
            label="Activated volume per quarter (settled)")
    a3.plot(tm, -avd, color=LILA, lw=2.2, label="Physical deviation from plan")
    for i in range(i0, i0 + 13):
        a3.axvline(kv[i], color="#c9c8c0", lw=0.6, zorder=0)
    a3.set_xlim(f0 - dt.timedelta(minutes=10), f1 + dt.timedelta(minutes=10))
    a3.set_ylim(-max(akt.max(), 1) * 1.35, max(akt.max(), 1) * 0.25)
    a3.set_ylabel("Deviation from plan (MW)")
    a3.xaxis.set_major_locator(mdates.MinuteLocator(byminute=[0, 15, 30, 45]))
    a3.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    a3.tick_params(axis="x", labelsize=9)
    a3.set_xlabel("Time (UTC)")
    a3.legend(loc="lower left", fontsize=10, ncol=2)
    a3.set_title("Detail: shaded = activated quarter. Ramp to the new level from T−5 to T+5 min, "
                 "back from T+10 to T+20 min", loc="left", fontsize=11)
    notis(fig, "Consecutive activated quarters mean F3 stays at the lower level – activations are relative to the plan, "
               "they do not stack. Ramp windows are symmetric around the quarter boundary, so energy per quarter "
               "equals volume × 15 min. Volume 59 MW = up-ramp 5.9 MW/min × 10 min, so no tail is left to imbalance.")
    fig.tight_layout(rect=(0, 0.045, 1, 1))
    spara(fig, "zoom_day_most_activations.png", UT_RES)


def fig_bransle(per, kost):
    a = sorted((p for p in per if p["akt_MW"] > 0), key=lambda p: p["t"])
    t = [tid(p["t"]) for p in a]
    natU = np.cumsum([p["MWh_th"] / kost[int(p["t"][:4])]["MWh_th_per_kgU"] * kost[int(p["t"][:4])]["natU_per_kgU"] / 1e3 for p in a])
    sek = np.cumsum([p["MWh_el"] * p["B"] * kost[int(p["t"][:4])]["eur_sek"] / 1e6 for p in a])
    fig, a1 = plt.subplots(figsize=(12, 5.8))
    a1.plot(t, natU, color=GRON, lw=2.4, label="Natural uranium saved (t)")
    a1.set_ylabel("Natural uranium saved (tonnes)", color=GRON)
    a2 = a1.twinx()
    a2.plot(t, sek, color=MORKBLA, lw=2, ls="--", label="Saved variable cost (MSEK)")
    a2.set_ylabel("Saved variable cost (MSEK)", color=MORKBLA)
    a2.spines["right"].set_visible(True)
    a2.grid(False)
    a1.set_title("Base case: cumulative fuel and cost saved by down-regulation", loc="left", pad=12)
    a1.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 4, 7, 10)))
    a1.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    h1, l1 = a1.get_legend_handles_labels(); h2, l2 = a2.get_legend_handles_labels()
    a1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=11)
    notis(fig, "Thermal energy saved = electric energy / η(t); 50 GWd/tU burnup → 1200 MWh_th per kg enriched U; "
               "9.4 kg natural U and 7.9 SWU per kg. Saved cost = fuel + waste fee + variable O&M (Leo's assumptions).")
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    spara(fig, "fuel_saved_cumulative.png", UT_RES)


# ================================================================ gamla figurer (old_pictures)
def gammal_spot_minus_ned():
    ss = defaultdict(list)
    for r in bk.las_energi(start="2025-03-05"):
        ss[period(r["t"])].append((r["q"], r["s"] - r["p"]))
    rita_budmoln({P: ss[P] for P in FARG if P != "2024"},
                 "Spot minus EAM down price – SE3 (what a down-regulator earns per MWh vs. spot)",
                 "Day-ahead price − EAM down price (EUR/MWh)", "Activated down volume in price-coupled zones (MW)",
                 "spot_minus_eam_down_SE3.png", ylim=(-5, 150), xlim=(0, 900), reflinjer=((0, ""),), mapp=UT_OLD,
                 text="15-min periods with down activation in SE3, Mar 2025 – Nov 2026. Day-ahead SE3 from ENTSO-E "
                      "(hourly before 1 Oct 2025, 15-min after). Line: median per 25 MW bin, band: 25–75 %.")


# ================================================================ utforskning (val av budkurva)
def utf_las_cm():
    rader = []
    import csv
    H, lokal = defaultdict(dict), {}
    with open(os.path.join(bk.CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f):
            t = d["time_utc"][:16]
            H[t][d["Elområde"]] = (float(d["mFRR Ned Pris (EUR/MW)"] or "nan"), float(d["mFRR Ned Volym (MW)"] or 0))
            lokal[t] = d["period_local"]
    for t, v in sorted(H.items()):
        if "SN3" not in v:
            continue
        p3, q3 = v["SN3"]
        if not (q3 > 0 and p3 == p3):
            continue
        qc = sum(v[z][1] for z in bk.ZON if z in v and abs(v[z][0] - p3) < 1e-9)
        rader.append({"dag": dt.date.fromisoformat(lokal[t][:10]), "p": p3, "SE3": q3, "kopplad": qc})
    return rader


def utf_kvartal(rader, vol):
    grupper = defaultdict(list)
    for r in rader:
        grupper[f"{r['dag'].year} Q{(r['dag'].month - 1) // 3 + 1}"].append(r)
    nycklar = sorted(grupper)
    rad = -(-len(nycklar) // 4)
    fig, ax = plt.subplots(rad, 4, figsize=(16, 3.3 * rad), sharex=True, sharey=True)
    ax = ax.ravel()
    kurvor = {}
    for i, k in enumerate(nycklar):
        q = np.array([r[vol] for r in grupper[k]]); p = np.array([r["p"] for r in grupper[k]])
        kurvor[k] = bk.isoton(q, p)
        ax[i].scatter(q, p, s=4, color=GRA, alpha=0.25, linewidths=0)
        ax[i].plot(*kurvor[k], color="#d85a30", lw=2, drawstyle="steps-mid")
        ax[i].set_title(f"{k}  (n={len(q)}, median {np.median(p):.1f})", fontsize=11, loc="left")
    for j in range(len(nycklar), len(ax)):
        ax[j].axis("off")
    ax[0].set_ylim(0, 40); ax[0].set_xlim(0, 900 if vol == "kopplad" else 450)
    fig.supxlabel(f"Procured down volume, {'price-coupled zones' if vol == 'kopplad' else 'SE3 only'} (MW)")
    fig.supylabel("CM down price SE3 (EUR/MW/h, clipped at 40)")
    fig.suptitle(f"mFRR CM down SE3 – monotone bid curve per quarter (volume: {vol})", x=0.01, ha="left")
    fig.tight_layout()
    spara(fig, f"cm_kvartal_smamultiplar_{vol}.png", UT_OLD)
    fig, a = plt.subplots(figsize=(11, 6))
    cmap = plt.get_cmap("viridis")
    for i, k in enumerate(nycklar):
        a.plot(*kurvor[k], color=cmap(i / max(len(nycklar) - 1, 1)), lw=1.8, label=k, drawstyle="steps-mid")
    a.set_yscale("log"); a.set_ylim(0.3, 100)
    a.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v:g}"))
    a.set_xlabel(f"Procured down volume, {vol} (MW)"); a.set_ylabel("CM down price (EUR/MW/h, log)")
    a.set_title(f"Quarterly monotone bid curves, SE3 down (volume: {vol}) – dark = old, yellow = new", loc="left", fontsize=13)
    a.legend(ncol=2, fontsize=9, loc="upper left")
    fig.tight_layout()
    spara(fig, f"cm_kvartal_overlagg_{vol}.png", UT_OLD)


def utf_slumpdagar(rader, vol, fonster=28, antal=9, fro=7):
    per_dag = defaultdict(list)
    for r in rader:
        per_dag[r["dag"]].append(r)
    dagar = sorted(d for d in per_dag if d >= min(per_dag) + dt.timedelta(days=fonster) and len(per_dag[d]) >= 20)
    random.seed(fro)
    fig, ax = plt.subplots(3, 3, figsize=(15, 11))
    for a, d in zip(ax.ravel(), sorted(random.sample(dagar, antal))):
        g = per_dag[d]
        hist = [r for r in rader if d - dt.timedelta(days=fonster) <= r["dag"] < d]
        qh = np.array([r[vol] for r in hist]); ph = np.array([r["p"] for r in hist])
        q = np.array([r[vol] for r in g]); p = np.array([r["p"] for r in g])
        a.scatter(qh, ph, s=4, color="#b4b2a9", alpha=0.3, linewidths=0, label=f"previous {fonster} days")
        a.plot(*bk.isoton(qh, ph), color=BLA, lw=2, drawstyle="steps-mid", label=f"{fonster}-day curve (prior)")
        a.plot(*bk.isoton(q, p), color="#d85a30", lw=2, drawstyle="steps-mid", label="same-day curve")
        a.scatter(q, p, s=28, color="#d85a30", edgecolor="white", zorder=3, label="hours of the day")
        a.set_ylim(0, max(np.percentile(np.concatenate([ph, p]), 97) * 1.2, 3))
        a.set_xlim(0, max(qh.max(), q.max()) * 1.05)
        a.set_title(f"{d}  ({d:%a})", loc="left", fontsize=12)
    ax[0, 0].legend(fontsize=8, loc="upper left")
    fig.supxlabel(f"Procured down volume, {vol} (MW)")
    fig.supylabel("CM down price SE3 (EUR/MW/h)")
    fig.suptitle(f"Random days: same-day vs prior {fonster}-day monotone curve (volume: {vol})", x=0.01, ha="left")
    fig.tight_layout()
    spara(fig, f"cm_slumpdagar_{vol}.png", UT_OLD)


def utf_backtest(rader, fonster=(1, 3, 7, 14, 28, 56, 90, 10000), start=dt.date(2024, 1, 1)):
    per_dag = defaultdict(list)
    for r in rader:
        per_dag[r["dag"]].append(r)
    dagar = sorted(per_dag)
    fig, a = plt.subplots(figsize=(10, 5.5))
    print("Backtest CM-budkurva (MAE, EUR/MW/h)")
    for vol, c in (("SE3", BLA), ("kopplad", GRON)):
        mae_k, mae_p = [], []
        for f in fonster:
            fk, fp = [], []
            for i, d in enumerate(dagar):
                if d < start:
                    continue
                hist = [r for dd in dagar[max(0, i - f):i] if (d - dd).days <= f for r in per_dag[dd]]
                if len(hist) < 12:
                    continue
                qh = np.array([r[vol] for r in hist]); ph = np.array([r["p"] for r in hist])
                q = np.array([r[vol] for r in per_dag[d]]); p = np.array([r["p"] for r in per_dag[d]])
                fk.extend(np.abs(np.interp(q, *bk.isoton(qh, ph)) - p))
                fp.extend(np.abs(np.median(ph) - p))
            mae_k.append(np.mean(fk)); mae_p.append(np.mean(fp))
            print(f"  {vol:8} {('alla' if f >= 10000 else f'{f} d'):>6}: kurva {mae_k[-1]:.2f}, platt {mae_p[-1]:.2f}")
        x = range(len(fonster))
        a.plot(x, mae_k, color=c, marker="o", lw=2, label=f"monotone curve, volume {vol}")
        a.plot(x, mae_p, color=c, marker="s", lw=1.2, ls="--", label=f"flat (window median), {vol}")
    a.set_xticks(range(len(fonster)), ["all" if f >= 10000 else f"{f} d" for f in fonster])
    a.set_xlabel("Estimation window (days before the forecast day)")
    a.set_ylabel("Mean absolute error, CM down price (EUR/MW/h)")
    a.set_title("Out-of-sample backtest 2024–2026: which window predicts the hourly CM price best?", loc="left", fontsize=12)
    a.legend(fontsize=10)
    fig.tight_layout()
    spara(fig, "cm_backtest.png", UT_OLD)


# ================================================================ main
def main(grupper):
    alla = not grupper
    u = None
    if alla or "marknad" in grupper:
        fig_budmoln()
        fig_cm_over_tid()
        fig_upp_spread()
    if alla or {"marknad", "modell", "resultat"} & set(grupper):
        utfall = sim.kor()
        u, per, cmt, kost = utfall["underlag"], utfall["perioder"], utfall["cm"], utfall["kostnad"]
    if alla or "marknad" in grupper:
        fig_pris_och_f3(u)
    if alla or "modell" in grupper:
        fig_modellkurvor()
        fig_verkningsgrad(u)
        fig_klarering_exempel(u, per)
    if alla or "resultat" in grupper:
        fig_resultat_ar(utfall["resultat"])
        fig_resultat_manad(per, cmt, kost)
        fig_priser_med_utan(per, cmt)
        fig_aktiveringspris(per)
        fig_zoom(u, per)
        fig_bransle(per, kost)
    if "gamla" in grupper:
        gammal_spot_minus_ned()
        rader = utf_las_cm()
        for vol in ("SE3", "kopplad"):
            utf_kvartal(rader, vol)
            utf_slumpdagar(rader, vol)
        utf_backtest(rader)


if __name__ == "__main__":
    main(sys.argv[1:])
