#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Simulering (Scenario C): Forsmark 3 som leverantör av mFRR nedreglering i SE3, 2024 – idag.

Historisk återuppspelning. För varje period används de faktiska marknadsutfallen
(SE3:s nedvolym och nedpris, spot, CM-volym och CM-pris) och vi räknar ut vad som
hade hänt om F3 också hade lagt bud. Vår påverkan på priset skattas med
kvartalskurvorna i budkurvor.py, förankrade i periodens faktiska utfall.

Ekonomi per aktiverad MWh (el):
  F3 har redan sålt energin på day-ahead till spot S. Vid nedreglering köper vi
  tillbaka den till nedpriset P och slipper den rörliga kostnaden B:
      vinst = B − P   (S tar ut sig självt)
  B räknas med Leos kostnadsantaganden (main_model1.py, cell 1): bränsle (uran,
  konvertering, anrikning, tillverkning) per termisk MWh delat med verkningsgraden,
  plus kärnavfallsavgift och rörlig drift per elektrisk MWh.

Budstrategi i EAM:
  Ett nedregleringsbud är ett gränspris: "aktivera mig om nedpriset blir ≤ mitt bud".
  SvK aktiverar de högsta nedbuden först (de som betalar mest). Vi budar B, dvs. vi
  vill aktiveras vid alla priser under vår rörliga kostnad – även negativa, ända ned
  till −∞. Ett lägre bud (t.ex. 0) ger färre aktiveringar men lägre pris när vi är
  marginella. Budet får inte överstiga spot.

Fysik:
  - Standardprodukten: order T−7.5, 2.5 min förberedelse, ramp T−5 → T+5 (10 min).
    Budvolym V ≤ min(ramp ned, ramp upp) × 10 min.
  - Det är den termiska effekten som regleras. Elektrisk maxeffekt varierar över
    året med havsvattentemperaturen (sommar sämre kylning). Verkningsgraden
    η(t) = P_el,max(t) / 3300 MW_th skattas från F3:s veckomaxeffekt 2018–2026.
    Termisk effekt: P_th = P_el / η(t).
  - Vi budar bara det utrymme som finns över en minsta termisk effekt:
        bud(t) = min(V, P_el(t) − η(t) · P_th,min)
    Aktiveringar flera kvartar i rad betyder att vi ligger kvar på den lägre
    nivån (aktiveringen är relativ planen), inte att effekten sjunker i steg.
  - Ingen reglering inom KARENS_DAGAR efter en uppstart (bränslekonditionering).

Marknadsmodell (samma för CM och energi):
  Övriga aktörers utbud är en stigande kurva h(x) i "kostnad för SvK"
  (CM: pris, energi: spot − nedpris). h = kvartalskurvan förskjuten så att den går
  genom periodens faktiska (Q, pris). Vi lägger in en platå: V MW vid vårt pris y_b.
    y_b ≥ faktiskt marginalpris  -> vi behövs inte
    annars: övriga billigare än oss täcker x_b = h⁻¹(y_b); vi tar min(V, Q − x_b)
            om vi blir marginella sätter vårt bud priset, annars pris = h(Q − V)
  Pay-as-cleared i båda marknaderna.

Körning:  python simulering.py
Resultat: resultat/simulering_resultat.csv  (en rad per scenario och år)
          resultat/perioder_bas.csv         (basfallet, varje nedreglerad period)
          resultat/cm_bas.csv               (basfallet, varje CM-timme)
"""
import csv
import datetime as dt
import itertools
import math
import os
from collections import defaultdict

import numpy as np

import budkurvor as bk

HAR = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HAR, "cache")
UT = os.path.join(HAR, "resultat")

# ------------------------------------------------------------ antaganden
START = "2024-01-01"
RAMP_MIN = 10.0             # T−5 → T+5
P_TH_NOM = 3300.0           # F3 termisk märkeffekt, MW
MIN_BUD_MW = 1.0            # minsta budstorlek mFRR
KARENS_DAGAR = 14           # ingen reglering efter uppstart
UPPSTART_NIVA_MW = 500.0    # under denna nivå räknas F3 som avställd
UPPSTART_MIN_TIMMAR = 48    # minst så länge avställd för att räknas som uppstart
CM_BUDPRIS = 0.1            # EUR/MW/h, vi budar lågt i CM
EXTREM_PRIS = 1000.0        # |nedpris| över detta: SvK kan justera i efterhand -> redovisas även utan

RAMPFALL = {
    "bas":  {"namn": "observed F3 ramp 7.0/5.9 MW/min, min 90 % thermal", "ned": 7.0, "upp": 5.9, "p_th_min": 0.90},
    "iaea": {"namn": "IAEA 2 %/min (24 MW/min), min 80 % thermal",        "ned": 24.0, "upp": 24.0, "p_th_min": 0.80},
}
BUDSTRATEGI = ("B", "0")    # EAM-budpris: vår rörliga kostnad B, eller 0 EUR/MWh
MED_CM = (True, False)
BASFALL = ("bas", "B", True)

# Leos kostnadsantaganden (main_model1.py, cell 1). Cell 6 i main_model1.py skickar in
# Leos levande värden via kostnad_fran_leo(), så ändrar Leo något följer Scenario C med.
# 2026 saknas hos Leo -> 2025 års värden används.
LEO = dict(
    usd_sek={2024: 10.5614, 2025: 9.8191},
    uran_usd_kgU={2024: 70.0, 2025: 70.0},
    konvertering_usd_kgU={2024: 67.67, 2025: 69.83},
    swu_usd={2024: 172.0, 2025: 187.5},
    tillverkning_usd_kgU={2024: 513.0, 2025: 513.0},
    avfall_sek_MWh={2024: 45.0, 2025: 56.0},
    drift_usd_MWh={2024: 2.52, 2025: 2.52},
    natU_per_kgU=9.4, swu_per_kgU=7.9, utbranning_GWd_tU=50,
)


# ------------------------------------------------------------ kostnad
def eur_sek_fran_leos_prisfil():
    """Årsmedel av EUR/SEK (kolumnen EXR) i Leos prisfil."""
    s = defaultdict(list)
    with open(os.path.join(HAR, "elpriser_SE3_2024_2025.csv"), encoding="utf-8") as f:
        for d in csv.DictReader(f, delimiter=";"):
            s[int(d["time_start"][:4])].append(float(d["EXR"].replace(",", ".")))
    return {a: sum(v) / len(v) for a, v in s.items()}


def kostnad_fran_leo(usd_sek, uran_usd_kgU, konvertering_usd_kgU, swu_usd, tillverkning_usd_kgU,
                     avfall_sek_MWh, drift_usd_MWh, natU_per_kgU, swu_per_kgU, utbranning_GWd_tU,
                     eur_sek, ar=(2024, 2025, 2026)):
    """Kostnad per år. Värden som saknas för ett år tas från närmast föregående år."""
    def v(d, a):
        return d[a] if a in d else d[max(k for k in d if k <= a)]
    ut = {}
    for a in ar:
        k = {
            "usd_sek": v(usd_sek, a), "eur_sek": v(eur_sek, a),
            "uran_usd_kgU": v(uran_usd_kgU, a), "konvertering_usd_kgU": v(konvertering_usd_kgU, a),
            "swu_usd": v(swu_usd, a), "tillverkning_usd_kgU": v(tillverkning_usd_kgU, a),
            "avfall_sek_MWh": v(avfall_sek_MWh, a), "drift_usd_MWh": v(drift_usd_MWh, a),
            "natU_per_kgU": natU_per_kgU, "swu_per_kgU": swu_per_kgU,
            "MWh_th_per_kgU": 24.0 * utbranning_GWd_tU,      # GWd/tU = MWd/kgU
        }
        usd_per_kgU = (natU_per_kgU * (k["uran_usd_kgU"] + k["konvertering_usd_kgU"])
                       + swu_per_kgU * k["swu_usd"] + k["tillverkning_usd_kgU"])
        k["bransle_sek_per_kgU"] = usd_per_kgU * k["usd_sek"]
        k["bransle_eur_per_MWh_th"] = k["bransle_sek_per_kgU"] / k["MWh_th_per_kgU"] / k["eur_sek"]
        k["avfall_eur_MWh"] = k["avfall_sek_MWh"] / k["eur_sek"]
        k["drift_eur_MWh"] = k["drift_usd_MWh"] * k["usd_sek"] / k["eur_sek"]
        ut[a] = k
    return ut


def standardkostnad():
    return kostnad_fran_leo(eur_sek=eur_sek_fran_leos_prisfil(), **LEO)


def B_eur(k, eta):
    """Rörlig kostnad per elektrisk MWh (EUR) vid verkningsgrad eta."""
    return k["bransle_eur_per_MWh_th"] / eta + k["avfall_eur_MWh"] + k["drift_eur_MWh"]


# ------------------------------------------------------------ F3
def las_f3(fran=2018):
    s, n = defaultdict(float), defaultdict(int)
    filer = [f"forsmark3_effekt_{a}.csv" for a in range(fran, 2026)] + ["forsmark3_effekt_2026_till_20261127.csv"]
    for fil in filer:
        with open(os.path.join(CACHE, fil), encoding="utf-8") as f:
            for d in csv.DictReader(f):
                if d["P_MW"] != "":
                    h = d["time_utc"][:13] + ":00"
                    s[h] += float(d["P_MW"]); n[h] += 1
    return {h: s[h] / n[h] for h in s}


class Verkningsgrad:
    """η(t) = P_el,max(t) / P_TH_NOM.

    P_el,max skattas som 95:e percentilen per vecka (timmar > 900 MW, veckor med minst
    100 sådana timmar) och anpassas med minsta kvadrat till
        P_el,max(t) = nivå(år) + a·cos(2π·d/365.25) + b·sin(2π·d/365.25),  d = dag på året
    Nivån får variera mellan år (moderniseringar, mätning); säsongsformen är gemensam."""

    def __init__(self, f3):
        W = defaultdict(list)
        for h, p in f3.items():
            if p > 900:
                t = dt.datetime.strptime(h, "%Y-%m-%d %H:%M")
                W[t.isocalendar()[:2]].append((p, t))
        self.punkter = []                                     # (datum, P95)
        for v in W.values():
            if len(v) >= 100:
                tm = min(t for _, t in v) + (max(t for _, t in v) - min(t for _, t in v)) / 2
                self.punkter.append((tm, float(np.percentile([p for p, _ in v], 95))))
        self.punkter.sort()
        self.ar = sorted({t.year for t, _ in self.punkter})
        X = np.array([[1.0 * (t.year == a) for a in self.ar] + self._sasong(t) for t, _ in self.punkter])
        y = np.array([p for _, p in self.punkter])
        self.koef, *_ = np.linalg.lstsq(X, y, rcond=None)
        self.niva = dict(zip(self.ar, self.koef[:len(self.ar)]))
        self.a, self.b = self.koef[len(self.ar):]
        self.rmse = float(np.sqrt(np.mean((X @ self.koef - y) ** 2)))

    @staticmethod
    def _sasong(t):
        w = 2 * math.pi * t.timetuple().tm_yday / 365.25
        return [math.cos(w), math.sin(w)]

    def pmax(self, t):
        niva = self.niva.get(t.year, self.niva[self.ar[-1]])
        c, s = self._sasong(t)
        return niva + self.a * c + self.b * s

    def __call__(self, t):
        return self.pmax(t) / P_TH_NOM


def karens(f3):
    """{timme: True om F3 inte är inom karens efter en uppstart}"""
    karens_till, avstalld, ut = None, 0, {}
    for h in sorted(f3):
        t = dt.datetime.strptime(h, "%Y-%m-%d %H:%M")
        if f3[h] < UPPSTART_NIVA_MW:
            avstalld += 1
        else:
            if avstalld >= UPPSTART_MIN_TIMMAR:
                karens_till = t + dt.timedelta(days=KARENS_DAGAR)
            avstalld = 0
        ut[h] = karens_till is None or t >= karens_till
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
class Underlag:
    """All indata, inläst en gång."""

    def __init__(self):
        self.f3 = las_f3()
        self.eta = Verkningsgrad(self.f3)
        self.karens = karens(self.f3)
        self.slut = max(h for h, p in self.f3.items() if p > 0)
        self.cm = [r for r in bk.las_cm() if START <= r["t"] <= self.slut]
        self.en = [r for r in bk.las_energi() if START <= r["t"] <= self.slut]
        self.K_cm, self.K_en = bk.cm_kurvor(), bk.energi_kurvor()
        self.timmar = sorted(h for h in self.f3 if START <= h <= self.slut)

    def timme(self, t):
        h = t[:13] + ":00"
        return h, dt.datetime.strptime(h, "%Y-%m-%d %H:%M")

    def budvolym(self, h, tt, V, p_th_min):
        """MW vi kan buda den timmen (0 om inte tillgänglig)."""
        if not self.karens.get(h, False):
            return 0.0
        v = min(V, self.f3.get(h, 0.0) - self.eta(tt) * p_th_min * P_TH_NOM)
        return v if v >= MIN_BUD_MW else 0.0


def simulera(u, kost, ramp="bas", bud="B", med_cm=True):
    """Returnerar (perioder, cm_timmar): en dict per nedreglerad period resp. CM-timme."""
    rf = RAMPFALL[ramp]
    V = min(rf["ned"], rf["upp"]) * RAMP_MIN
    perioder, cmt = [], []
    for r in u.en:
        h, tt = u.timme(r["t"])
        v = u.budvolym(h, tt, V, rf["p_th_min"])
        eta = u.eta(tt)
        B = B_eur(kost[tt.year], eta)
        s = r["s"]
        b = min(B if bud == "B" else float(bud), s)          # nedbud får inte överstiga spot
        K = u.K_en[(bk.kvartal(r["t"]), r["marknad"])]
        a, y_ny = klarering(K, r["q"], s - r["p"], s - b, v)
        e = a * r["min"] / 60.0
        perioder.append({"t": r["t"], "min": r["min"], "marknad": r["marknad"], "spot": s,
                         "p_hist": r["p"], "p_ny": s - y_ny, "q": r["q"], "bud_MW": v,
                         "akt_MW": a, "MWh_el": e, "MWh_th": e / eta, "eta": eta, "B": B})
    if med_cm:
        for r in u.cm:
            h, tt = u.timme(r["t"])
            v = u.budvolym(h, tt, V, rf["p_th_min"])
            K = u.K_cm[(bk.kvartal(r["t"]), "CM")]
            a, p_ny = klarering(K, r["q"], r["p"], CM_BUDPRIS, v)
            cmt.append({"t": r["t"], "p_hist": r["p"], "p_ny": p_ny, "q": r["q"], "bud_MW": v, "akt_MW": a})
    return perioder, cmt


def sammanfatta(u, kost, perioder, cmt):
    """En dict per år."""
    x = defaultdict(lambda: defaultdict(float))
    for h in u.timmar:
        _, tt = u.timme(h)
        x[h[:4]]["F3_MWh"] += u.f3[h]
    for p in perioder:
        if p["akt_MW"] <= 0:
            continue
        y = x[p["t"][:4]]
        y["aktiveringar"] += 1
        y["MWh_el"] += p["MWh_el"]
        y["MWh_th"] += p["MWh_th"]
        y["sparad_kostnad_EUR"] += p["MWh_el"] * p["B"]
        y["betalt_EUR"] += p["MWh_el"] * p["p_ny"]
        if abs(p["p_hist"]) <= EXTREM_PRIS:
            y["netto_exkl_EUR"] += p["MWh_el"] * (p["B"] - p["p_ny"])
    for r in cmt:
        if r["akt_MW"] > 0:
            y = x[r["t"][:4]]
            y["cm_MWh"] += r["akt_MW"]
            y["cm_EUR"] += r["akt_MW"] * r["p_ny"]
            y["cm_timmar"] += 1
    rader = []
    for ar in sorted(x):
        y, k = x[ar], kost[int(ar)]
        kgU = y["MWh_th"] / k["MWh_th_per_kgU"]
        netto = y["sparad_kostnad_EUR"] - y["betalt_EUR"]
        tot = netto + y["cm_EUR"]
        rader.append({
            "ar": ar,
            "aktiveringar": int(y["aktiveringar"]),
            "aktiverad_MWh_el": round(y["MWh_el"]),
            "aktiverad_MWh_th": round(y["MWh_th"]),
            "andel_av_F3_produktion_%": round(100 * y["MWh_el"] / y["F3_MWh"], 3) if y["F3_MWh"] else 0,
            "medelpris_ned_EUR_MWh": round(y["betalt_EUR"] / y["MWh_el"], 2) if y["MWh_el"] else "",
            "B_medel_EUR_MWh": round(y["sparad_kostnad_EUR"] / y["MWh_el"], 2) if y["MWh_el"] else "",
            "sparat_anrikat_uran_kgU": round(kgU, 1),
            "sparat_natururan_ton": round(kgU * k["natU_per_kgU"] / 1000, 3),
            "sparat_SWU": round(kgU * k["swu_per_kgU"]),
            "sparad_branslekostnad_SEK": round(kgU * k["bransle_sek_per_kgU"]),
            "sparad_avfallsavgift_SEK": round(y["MWh_el"] * k["avfall_sek_MWh"]),
            "sparad_rorlig_drift_SEK": round(y["MWh_el"] * k["drift_usd_MWh"] * k["usd_sek"]),
            "sparad_rorlig_kostnad_EUR": round(y["sparad_kostnad_EUR"]),
            "betalt_for_nedreglering_EUR": round(y["betalt_EUR"]),
            "EAM_netto_EUR": round(netto),
            "EAM_netto_exkl_extrempriser_EUR": round(y["netto_exkl_EUR"]),
            "CM_timmar": int(y["cm_timmar"]),
            "CM_intakt_EUR": round(y["cm_EUR"]),
            "CM_medelpris_EUR_MW_h": round(y["cm_EUR"] / y["cm_MWh"], 2) if y["cm_MWh"] else "",
            "totalt_EUR": round(tot),
            "totalt_exkl_extrempriser_EUR": round(y["netto_exkl_EUR"] + y["cm_EUR"]),
            "EUR_SEK": round(k["eur_sek"], 4),
            "totalt_MSEK": round(tot * k["eur_sek"] / 1e6, 2),
        })
    return rader


def skriv_csv(fil, rader):
    os.makedirs(UT, exist_ok=True)
    with open(os.path.join(UT, fil), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rader[0]))
        w.writeheader()
        w.writerows(rader)


def kor(kost=None, spara=True, u=None):
    """Kör alla scenarier. Returnerar {'resultat': [...], 'perioder': [...], 'cm': [...], 'underlag': u}
    där perioder/cm gäller basfallet."""
    kost = kost or standardkostnad()
    u = u or Underlag()
    resultat, bas = [], None
    for ramp, bud, med_cm in itertools.product(RAMPFALL, BUDSTRATEGI, MED_CM):
        per, cmt = simulera(u, kost, ramp, bud, med_cm)
        rf = RAMPFALL[ramp]
        for r in sammanfatta(u, kost, per, cmt):
            resultat.append({"rampfall": ramp, "V_MW": min(rf["ned"], rf["upp"]) * RAMP_MIN,
                             "P_th_min_%": round(100 * rf["p_th_min"]), "EAM_bud": bud,
                             "CM": "ja" if med_cm else "nej", **r})
        if (ramp, bud, med_cm) == BASFALL:
            bas = (per, cmt)
    if spara:
        skriv_csv("simulering_resultat.csv", resultat)
        skriv_csv("perioder_bas.csv", [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}
                                       for p in bas[0]])
        skriv_csv("cm_bas.csv", [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}
                                 for p in bas[1]])
    return {"resultat": resultat, "perioder": bas[0], "cm": bas[1], "underlag": u, "kostnad": kost}


if __name__ == "__main__":
    ut = kor()
    u = ut["underlag"]
    print(f"F3-data till {u.slut} UTC. Verkningsgrad: P_el,max = nivå + säsong, "
          f"amplitud {math.hypot(u.eta.a, u.eta.b):.0f} MW, RMSE {u.eta.rmse:.0f} MW")
    for a, k in ut["kostnad"].items():
        print(f"{a}: B = {k['bransle_eur_per_MWh_th']:.2f} EUR/MWh_th / η + avfall {k['avfall_eur_MWh']:.2f} "
              f"+ drift {k['drift_eur_MWh']:.2f} EUR/MWh_el  (EUR/SEK {k['eur_sek']:.3f})")
    print(f"\n{'ramp':5} {'V':>4} {'bud':>3} {'CM':>3} {'år':>4} {'akt':>6} {'GWh_el':>7} {'P_med':>6} "
          f"{'B':>5} {'kgU':>6} {'EAM netto':>10} {'exkl extr':>10} {'CM':>9} {'totalt':>9} {'MSEK':>7}")
    for r in ut["resultat"]:
        print(f"{r['rampfall']:5} {r['V_MW']:4.0f} {r['EAM_bud']:>3} {r['CM']:>3} {r['ar']:>4} {r['aktiveringar']:6d} "
              f"{r['aktiverad_MWh_el'] / 1e3:7.1f} {str(r['medelpris_ned_EUR_MWh']):>6} {str(r['B_medel_EUR_MWh']):>5} "
              f"{r['sparat_anrikat_uran_kgU']:6.0f} {r['EAM_netto_EUR']:10d} {r['EAM_netto_exkl_extrempriser_EUR']:10d} "
              f"{r['CM_intakt_EUR']:9d} {r['totalt_EUR']:9d} {r['totalt_MSEK']:7.1f}")
