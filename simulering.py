#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Simulering: Forsmark 3 som leverantör av mFRR nedreglering i SE3, 2024 – idag.

Historisk återuppspelning. För varje period används de faktiska marknadsutfallen
(SE3:s nedvolym och pris, spot, CM-volym och CM-pris) och vi räknar ut vad som
hade hänt om F3 också hade lagt bud. Vår påverkan på priset skattas med
kvartalskurvorna i budkurvor.py, förankrade i periodens faktiska utfall.

Ekonomi per aktiverad MWh (överenskommet tidigare):
  F3 har redan sålt energin på day-ahead till S. Vid nedreglering köper vi tillbaka
  den till nedpriset P och sparar bränsle (B). Jämfört med att producera:
      vinst = B − P   per MWh  (S tar ut sig självt)
  Sparat bränsle sparas till nästa cykel, så B är värdet av bränslet vi inte bränner.

Fysik:
  Standardprodukten: aktiveringsorder T−7.5, 2.5 min förberedelse, ramp T−5 → T+5,
  dvs. 10 minuters ramp. Bud­volymen begränsas av V ≤ min(ramp ned, ramp upp) × 10 min.
  Energin enligt standardprofilen blir V × 15 min per aktiverad kvart.

Tillgänglighet (F3 måste gå stabilt nära full effekt):
  - timmedeleffekt ≥ MIN_EFFEKT_MW
  - inte inom KARENS_DAGAR efter en uppstart (bränslekonditionering, IAEA: 7–14 dagar)

Marknadsmodell (samma för CM och energi):
  Övriga aktörers utbud är en stigande kurva h(x) i "kostnad för SvK"
  (CM: pris, energi: spot − nedpris). h = kvartalskurvan förskjuten så att den går
  genom periodens faktiska (Q, pris). Vi lägger V MW till vårt budpris y_b.
    y_b ≥ faktiskt marginalpris  -> vi behövs inte, inget händer
    annars: övriga billigare än oss täcker x_b = h⁻¹(y_b); vi tar min(V, Q − x_b)
            om vi blir marginella sätter vårt bud priset, annars pris = h(Q − V)
  Pay-as-cleared i båda marknaderna.

Körning:  python simulering.py
Resultat: resultat/simulering_resultat.csv  (en rad per scenario och år)
"""
import csv
import datetime as dt
import itertools
import os
from collections import defaultdict

import numpy as np

import budkurvor as bk

HAR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HAR, "cache")
UT = os.path.join(HAR, "resultat")

# ------------------------------------------------------------ antaganden
B = 10.0                    # marginalkostnad (bränsle + avfallsavgift), EUR/MWh
START = dt.datetime(2024, 1, 1)
RAMP_MIN = 10.0             # T−5 → T+5
MIN_EFFEKT_MW = 1050.0      # F3 räknas som tillgänglig över denna timeffekt
KARENS_DAGAR = 14           # ingen reglering efter uppstart
UPPSTART_NIVA_MW = 500.0    # under denna nivå räknas F3 som avställd
UPPSTART_MIN_TIMMAR = 48    # minst så länge avställd för att räknas som uppstart
CM_BUDPRIS = 0.1            # EUR/MW/h, vi budar lågt i CM
EXTREM_PRIS = 1000.0        # |nedpris| över detta: SvK kan justera i efterhand -> redovisas även utan

RAMPFALL = {                # MW/min (ned, upp)
    "observed max F3 (7.0 / 5.9)": (7.0, 5.9),
    "IAEA 2 % REO/min (24 / 24)": (24.0, 24.0),
}
EAM_BUDPRIS = (0.0, 5.0, 10.0)      # EUR/MWh
MED_CM = (False, True)
EXTRA_VOLYMER = (30.0, 120.0)       # extra budvolymer att testa (begränsas av rampen)


# ------------------------------------------------------------ F3 tillgänglighet
def las_f3():
    s, n = defaultdict(float), defaultdict(int)
    for fil in ("forsmark3_effekt_2023.csv", "forsmark3_effekt_2024.csv", "forsmark3_effekt_2025.csv",
                "forsmark3_effekt_2026_till_20261127.csv"):
        with open(os.path.join(CACHE, fil), encoding="utf-8") as f:
            for d in csv.DictReader(f):
                if d["P_MW"] != "":
                    h = d["time_utc"][:13] + ":00"
                    s[h] += float(d["P_MW"]); n[h] += 1
    return {h: s[h] / n[h] for h in s}


def tillganglighet(f3):
    """{timme 'YYYY-MM-DD HH:00': (tillgänglig, effekt)}"""
    timmar = sorted(f3)
    karens_till = None
    avstalld = 0
    ut = {}
    for h in timmar:
        p = f3[h]
        t = dt.datetime.strptime(h, "%Y-%m-%d %H:%M")
        if p < UPPSTART_NIVA_MW:
            avstalld += 1
        else:
            if avstalld >= UPPSTART_MIN_TIMMAR:
                karens_till = t + dt.timedelta(days=KARENS_DAGAR)
            avstalld = 0
        ok = p >= MIN_EFFEKT_MW and (karens_till is None or t >= karens_till)
        ut[h] = (ok, p)
    return ut


# ------------------------------------------------------------ marknad
def klarering(K, q, y_hist, y_bud, v):
    """Returnerar (vår accepterade volym MW, nytt marginalpris i y-enheter)."""
    if v <= 0 or y_bud >= y_hist:
        return 0.0, y_hist
    off = y_hist - float(K(q))
    hy = K.ys + off
    x_b = float(np.interp(y_bud, hy, K.xs)) if y_bud > hy[0] else 0.0
    rest = q - x_b
    if rest <= 0:
        return 0.0, y_hist
    if rest <= v:
        return rest, y_bud
    return v, float(K(q - v)) + off


# ------------------------------------------------------------ simulering
def kor():
    f3 = las_f3()
    tillg = tillganglighet(f3)
    slut = max(h for h, (ok, p) in tillg.items() if p > 0)
    print(f"F3-data till {slut} UTC")

    cm = [r for r in bk.las_cm() if START.strftime("%Y-%m-%d") <= r["t"] <= slut]
    en = [r for r in bk.las_energi() if START.strftime("%Y-%m-%d") <= r["t"] <= slut]
    K_cm, K_en = bk.cm_kurvor(), bk.energi_kurvor()

    # tillgängliga timmar och F3-produktion per år (för normalisering)
    ar_timmar, ar_prod = defaultdict(int), defaultdict(float)
    for h, (ok, p) in tillg.items():
        if START.strftime("%Y-%m-%d") <= h <= slut:
            ar_prod[h[:4]] += p
            ar_timmar[h[:4]] += ok

    scenarier = []
    for (rnamn, (rn, ru)), b, med_cm in itertools.product(RAMPFALL.items(), EAM_BUDPRIS, MED_CM):
        vmax = min(rn, ru) * RAMP_MIN
        for v in sorted({vmax, *[x for x in EXTRA_VOLYMER if x < vmax]}):
            scenarier.append({"ramp": rnamn, "V": round(v, 1), "eam_bud": b, "cm": med_cm})

    rader = []
    for sc in scenarier:
        v, b = sc["V"], sc["eam_bud"]
        res = defaultdict(lambda: defaultdict(float))
        for r in en:
            ok, _ = tillg.get(r["t"][:13] + ":00", (False, 0))
            if not ok:
                continue
            s = r["s"]
            b_eff = min(b, s)                       # nedbud får inte överstiga spot
            K = K_en[(bk.kvartal(r["t"]), r["marknad"])]
            a, y_ny = klarering(K, r["q"], s - r["p"], s - b_eff, v)
            if a <= 0:
                continue
            p_ny = s - y_ny
            e = a * r["min"] / 60.0
            x = res[r["t"][:4]]
            x["aktiverad_MWh"] += e
            x["aktiveringar"] += 1
            x["betalt_EUR"] += e * p_ny
            x["sparat_bransle_EUR"] += e * B
            if abs(r["p"]) <= EXTREM_PRIS:
                x["eam_netto_exkl_extrem"] += e * (B - p_ny)
        if sc["cm"]:
            for r in cm:
                ok, _ = tillg.get(r["t"][:13] + ":00", (False, 0))
                if not ok:
                    continue
                K = K_cm[(bk.kvartal(r["t"]), "CM")]
                a, p_ny = klarering(K, r["q"], r["p"], CM_BUDPRIS, v)
                if a > 0:
                    x = res[r["t"][:4]]
                    x["cm_MWh"] += a
                    x["cm_intakt_EUR"] += a * p_ny
                    x["cm_timmar"] += 1
        for ar in sorted(ar_prod):
            x = res[ar]
            eam_netto = x["sparat_bransle_EUR"] - x["betalt_EUR"]
            rader.append({
                "rampfall": sc["ramp"], "V_MW": v, "EAM_budpris": b, "CM": "ja" if sc["cm"] else "nej",
                "ar": ar, "tillgangliga_timmar": ar_timmar[ar],
                "aktiveringar": int(x["aktiveringar"]),
                "aktiverad_MWh": round(x["aktiverad_MWh"]),
                "andel_av_F3_produktion_%": round(100 * x["aktiverad_MWh"] / ar_prod[ar], 3),
                "medelpris_ned_EUR_MWh": round(x["betalt_EUR"] / x["aktiverad_MWh"], 2) if x["aktiverad_MWh"] else "",
                "sparat_bransle_EUR": round(x["sparat_bransle_EUR"]),
                "betalt_for_nedreglering_EUR": round(x["betalt_EUR"]),
                "EAM_netto_EUR": round(eam_netto),
                "EAM_netto_exkl_extrempriser_EUR": round(x["eam_netto_exkl_extrem"]),
                "CM_timmar": int(x["cm_timmar"]),
                "CM_intakt_EUR": round(x["cm_intakt_EUR"]),
                "CM_medelpris_EUR_MW_h": round(x["cm_intakt_EUR"] / x["cm_MWh"], 2) if x["cm_MWh"] else "",
                "totalt_EUR": round(eam_netto + x["cm_intakt_EUR"]),
            })

    os.makedirs(UT, exist_ok=True)
    fil = os.path.join(UT, "simulering_resultat.csv")
    with open(fil, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)
    print("Sparad:", fil)
    return rader


if __name__ == "__main__":
    rader = kor()
    print(f"\n{'ramp':28} {'V':>5} {'bud':>4} {'CM':>3} {'år':>4} {'tillg h':>7} {'akt':>6} "
          f"{'MWh':>7} {'%prod':>6} {'P_med':>6} {'EAM netto':>10} {'CM':>9} {'totalt':>9}")
    for r in rader:
        print(f"{r['rampfall'][:28]:28} {r['V_MW']:5.0f} {r['EAM_budpris']:4.0f} {r['CM']:>3} {r['ar']:>4} "
              f"{r['tillgangliga_timmar']:7d} {r['aktiveringar']:6d} {r['aktiverad_MWh']:7d} "
              f"{r['andel_av_F3_produktion_%']:6.2f} {str(r['medelpris_ned_EUR_MWh']):>6} "
              f"{r['EAM_netto_EUR']:10d} {r['CM_intakt_EUR']:9d} {r['totalt_EUR']:9d}")
