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

Day-ahead (ingår i basfallet):
  F3 lägger sina översta MW i day-ahead-auktionen med priset B: de säljs bara när
  spot ≥ B. Timmar med spot < B ligger F3 därför på DA_P_TH_MIN (80 % termiskt) och
  sparar (B − spot) per MWh. Spot = timmedel (kvartspriser efter 1 okt 2025). Bara
  block med minst DA_MIN_TIMMAR = 2 timmar i rad räknas, eftersom ned- och uppramp
  (240 MW / 7.0 resp. 5.9 MW/min ≈ 34 + 41 min) inte ryms i en timme. Ramperna
  ligger inne i blocket och deras trianglar dras av från minskningen.
  Från den lägre nivån kan F3 sälja EAM upp (samma rampvolym V) vid B och tjänar då
  (upppris − B). Uppbudet klareras mot skattade uppbudkurvor per kvartal (P − S mot
  kopplad uppvolym), så F3 tränger undan dyrare uppbud och sänker uppriset. Inget uppbud
  i blockets första och sista timme, där F3 rampar.
  F3 budar också mFRR ned (CM och EAM) från 80 %-nivån, ned mot p_th_min = 60 %
  termiskt (Elforsk: lastföljning ned till 60 %). Det krävs ändå om CM-intäkten tas,
  eftersom kapaciteten ska finnas oavsett day-ahead-utfallet. I blockets ramptimmar budas
  ingen mFRR (F3 rampar redan). CM upp ingår inte;
  dess övre gräns (känd spot) redovisas separat som möjlig extra intäkt.

Valuta: alla belopp i EUR. SEK-kostnader räknas om med fast kurs EUR_SEK = 11.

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
EUR_SEK = 11.0              # fast växelkurs för all omräkning SEK -> EUR
DA_P_TH_MIN = 0.80          # day-ahead: lägsta termiska effekt när spot < B
DA_MIN_TIMMAR = 2           # day-ahead: minst så många timmar i rad med timmedel-spot < B

# Ramphastigheten för mFRR bestämmer budvolymen V = min(ned, upp) × 10 min (CM, EAM ned och EAM upp).
# Day-ahead-blockens ramper använder alltid F3:s observerade 7.0/5.9 MW/min.
RAMPFALL = {
    "bas":  {"namn": "observed F3 ramp 7.0/5.9 MW/min, mFRR floor 60 % thermal", "ned": 7.0, "upp": 5.9, "p_th_min": 0.60},
    "lang": {"namn": "slow ramp 2 MW/min (20 MW), mFRR floor 60 % thermal",       "ned": 2.0, "upp": 2.0, "p_th_min": 0.60},
    "iaea": {"namn": "IAEA 2 %/min (24 MW/min), mFRR floor 60 % thermal",        "ned": 24.0, "upp": 24.0, "p_th_min": 0.60},
}
BUDSTRATEGI = ("B",)        # EAM-budpris: vår rörliga kostnad B
MED_CM = (True,)
DAGFORE = (True,)           # day-ahead-bud vid B (basfallet)
BASFALL = ("bas", "B", True, True)
B_KANSLIGHET = (8.0, 25.0)  # känslighet: fast rörlig kostnad B (EUR/MWh_el) i stället för Leos kostnader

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
    return kostnad_fran_leo(eur_sek={2024: EUR_SEK}, **LEO)


def B_eur(k, eta):
    """Rörlig kostnad per elektrisk MWh (EUR) vid verkningsgrad eta (k['B_fast'] = fast värde, känslighet)."""
    if "B_fast" in k:
        return k["B_fast"]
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
        self.K_upp = bk.energi_kurvor_upp()
        self.en_upp = defaultdict(list)                  # {'YYYY-MM-DD HH': [uppregleringsperioder]}
        for r in bk.las_energi_upp():
            if START <= r["t"] <= self.slut:
                self.en_upp[r["t"][:13]].append(r)
        self.timmar = sorted(h for h in self.f3 if START <= h <= self.slut)
        self.spot = bk.las_spot()
        self.cm_upp = {}
        with open(os.path.join(CACHE, "mimer_mFRR_CM.csv"), encoding="utf-8") as f:
            for d in csv.DictReader(f):
                if d["Elområde"] == "SN3" and d["mFRR Upp Pris (EUR/MW)"]:
                    self.cm_upp[d["time_utc"][:13]] = float(d["mFRR Upp Pris (EUR/MW)"])

    def timme(self, t):
        h = t[:13] + ":00"
        return h, dt.datetime.strptime(h, "%Y-%m-%d %H:%M")

    def budvolym(self, h, tt, V, p_th_min, red=None, ramp=()):
        """MW vi kan buda den timmen (0 om inte tillgänglig). red = day-ahead-minskning per timme,
        ramp = blockets ramptimmar (ingen mFRR där)."""
        if not self.karens.get(h, False) or h in ramp:
            return 0.0
        p = self.f3.get(h, 0.0) - (red or {}).get(h, 0.0)
        v = min(V, p - self.eta(tt) * p_th_min * P_TH_NOM)
        return v if v >= MIN_BUD_MW else 0.0


def spot_timme(u, h):
    """Timmedel av spot (fyra kvartspriser efter 1 okt 2025, annars timpriset)."""
    v = [u.spot(h[:14] + m) for m in ("00", "15", "30", "45")]
    v = [x for x in v if x is not None]
    return sum(v) / len(v) if v else None


def dagfore(u, kost, V):
    """Day-ahead-bud vid B: block av minst DA_MIN_TIMMAR timmar i rad med timmedel-spot < B.
    F3 rampar ned till 80 % termisk i blockets början (7.0 MW/min) och upp igen före
    blockets slut (5.9 MW/min); rampernas trianglar räknas bort från minskningen.
    Returnerar ({timme: MW}, rader)."""
    kand = []
    for h in u.timmar:
        if not u.karens.get(h, False) or u.f3.get(h, 0.0) < 1000:
            continue
        s = spot_timme(u, h)
        if s is None:
            continue
        _, tt = u.timme(h)
        eta = u.eta(tt)
        B = B_eur(kost[tt.year], eta)
        r = u.f3[h] - eta * DA_P_TH_MIN * P_TH_NOM
        if s < B and r >= MIN_BUD_MW:
            kand.append((h, tt, s, B, eta, r))
    block, cur = [], []
    for k in kand:
        if cur and k[1] - cur[-1][1] == dt.timedelta(hours=1):
            cur.append(k)
        else:
            if cur:
                block.append(cur)
            cur = [k]
    if cur:
        block.append(cur)
    ned, upp_r = RAMPFALL["bas"]["ned"], RAMPFALL["bas"]["upp"]
    red, rader = {}, []
    for b in block:
        if len(b) < DA_MIN_TIMMAR:
            continue
        for i, (h, tt, s, B, eta, r) in enumerate(b):
            e = r
            if i == 0:
                e -= r * (r / ned / 60) / 2               # nedramp i första timmen
            if i == len(b) - 1:
                e -= r * (r / upp_r / 60) / 2             # uppramp i sista timmen
            red[h] = r
            vu = min(V, r)
            ramptimme = i == 0 or i == len(b) - 1
            up, u_mwh, u_eur, u_n = [], 0.0, 0.0, 0
            for q in ([] if ramptimme else u.en_upp.get(h[:13], [])):
                K = u.K_upp[(bk.kvartal(q["t"]), q["marknad"])]
                a, y_ny = klarering(K, q["q"], q["p"] - q["s"], B - q["s"], vu)
                p_ny = q["s"] + y_ny
                up.append({"t": q["t"], "min": q["min"], "p_hist": q["p"], "p_ny": p_ny, "akt_MW": a})
                if a > 0:
                    u_mwh += a * q["min"] / 60
                    u_eur += a * q["min"] / 60 * (p_ny - B)
                    u_n += 1
            rader.append({"t": h, "spot": s, "B": B, "eta": eta, "red_MW": r, "MWh_el": e,
                          "spar_EUR": e * (B - s), "block_h": len(b),
                          "upp_MWh": u_mwh, "upp_EUR": u_eur, "upp_kvartar": u_n, "upp_perioder": up,
                          "ramptimme": ramptimme,
                          "cm_upp_EUR": 0.0 if ramptimme else vu * u.cm_upp.get(h[:13], 0.0)})
    return red, rader


def simulera(u, kost, ramp="bas", bud="B", med_cm=True, da=True):
    """Returnerar (perioder, cm_timmar, da_timmar): en dict per nedreglerad period, CM-timme
    resp. timme med day-ahead-minskning."""
    rf = RAMPFALL[ramp]
    V = min(rf["ned"], rf["upp"]) * RAMP_MIN
    red, dar = dagfore(u, kost, V) if da else ({}, [])
    ramp = {r["t"] for r in dar if r["ramptimme"]}
    perioder, cmt = [], []
    for r in u.en:
        h, tt = u.timme(r["t"])
        v = u.budvolym(h, tt, V, rf["p_th_min"], red, ramp)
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
            v = u.budvolym(h, tt, V, rf["p_th_min"], red, ramp)
            K = u.K_cm[(bk.kvartal(r["t"]), "CM")]
            a, p_ny = klarering(K, r["q"], r["p"], CM_BUDPRIS, v)
            cmt.append({"t": r["t"], "p_hist": r["p"], "p_ny": p_ny, "q": r["q"], "bud_MW": v, "akt_MW": a})
    return perioder, cmt, dar


def sammanfatta(u, kost, perioder, cmt, dar=()):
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
    for r in dar:
        y = x[r["t"][:4]]
        y["da_timmar"] += 1
        y["da_MWh_el"] += r["MWh_el"]
        y["da_EUR"] += r["spar_EUR"]
        y["upp_MWh"] += r["upp_MWh"]
        y["upp_EUR"] += r["upp_EUR"]
        y["cm_upp_EUR"] += r["cm_upp_EUR"]
        y["MWh_th"] += (r["MWh_el"] - r["upp_MWh"]) / r["eta"]
    rader = []
    for ar in sorted(x):
        y, k = x[ar], kost[int(ar)]
        kgU = y["MWh_th"] / k["MWh_th_per_kgU"]
        netto = y["sparad_kostnad_EUR"] - y["betalt_EUR"]
        da = y["da_EUR"] + y["upp_EUR"]
        tot = netto + y["cm_EUR"] + da
        mwh_el = y["MWh_el"] + y["da_MWh_el"] - y["upp_MWh"]
        rader.append({
            "ar": ar,
            "aktiveringar": int(y["aktiveringar"]),
            "aktiverad_MWh_el": round(y["MWh_el"]),
            "aktiverad_MWh_th": round(y["MWh_th"]),
            "andel_av_F3_produktion_%": round(100 * mwh_el / y["F3_MWh"], 3) if y["F3_MWh"] else 0,
            "medelpris_ned_EUR_MWh": round(y["betalt_EUR"] / y["MWh_el"], 2) if y["MWh_el"] else "",
            "B_medel_EUR_MWh": round(y["sparad_kostnad_EUR"] / y["MWh_el"], 2) if y["MWh_el"] else "",
            "sparat_anrikat_uran_kgU": round(kgU, 1),
            "sparat_natururan_ton": round(kgU * k["natU_per_kgU"] / 1000, 3),
            "sparat_SWU": round(kgU * k["swu_per_kgU"]),
            "sparad_el_MWh_netto": round(mwh_el),
            "sparad_branslekostnad_EUR": round(kgU * k["bransle_sek_per_kgU"] / k["eur_sek"]),
            "sparad_avfallsavgift_EUR": round(mwh_el * k["avfall_eur_MWh"]),
            "sparad_rorlig_drift_EUR": round(mwh_el * k["drift_eur_MWh"]),
            "sparad_rorlig_kostnad_EUR": round(y["sparad_kostnad_EUR"]),
            "betalt_for_nedreglering_EUR": round(y["betalt_EUR"]),
            "EAM_netto_EUR": round(netto),
            "EAM_netto_exkl_extrempriser_EUR": round(y["netto_exkl_EUR"]),
            "CM_timmar": int(y["cm_timmar"]),
            "CM_intakt_EUR": round(y["cm_EUR"]),
            "CM_medelpris_EUR_MW_h": round(y["cm_EUR"] / y["cm_MWh"], 2) if y["cm_MWh"] else "",
            "DA_timmar": int(y["da_timmar"]),
            "DA_minskning_MWh_el": round(y["da_MWh_el"]),
            "DA_sparat_EUR": round(y["da_EUR"]),
            "EAM_upp_MWh": round(y["upp_MWh"]),
            "EAM_upp_netto_EUR": round(y["upp_EUR"]),
            "CM_upp_ovre_grans_EUR": round(y["cm_upp_EUR"]),
            "totalt_EUR": round(tot),
            "totalt_exkl_extrempriser_EUR": round(y["netto_exkl_EUR"] + y["cm_EUR"] + da),
            "totalt_MEUR": round(tot / 1e6, 2),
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
    fall = [(f, "bas", kost) for f in itertools.product(RAMPFALL, BUDSTRATEGI, MED_CM, DAGFORE)]
    for bf in B_KANSLIGHET:      # känslighet för rörlig kostnad: bara basfallets ramp
        fall.append((BASFALL, f"{bf:g}", {a: {**k, "B_fast": bf} for a, k in kost.items()}))
    fall.append((BASFALL[:3] + (False,), "bas", kost))   # reservbild: bara mFRR, ingen 80 %-spotföljning
    for (ramp, bud, med_cm, da), b_fall, ko in fall:
        per, cmt, dar = simulera(u, ko, ramp, bud, med_cm, da)
        rf = RAMPFALL[ramp]
        for r in sammanfatta(u, ko, per, cmt, dar):
            resultat.append({"rampfall": ramp, "V_MW": min(rf["ned"], rf["upp"]) * RAMP_MIN,
                             "P_th_min_%": round(100 * rf["p_th_min"]), "EAM_bud": bud, "B_fall": b_fall,
                             "CM": "ja" if med_cm else "nej", "dagfore": "ja" if da else "nej", **r})
        if (ramp, bud, med_cm, da) == BASFALL and b_fall == "bas":
            bas = (per, cmt, dar)
    if spara:
        skriv_csv("simulering_resultat.csv", resultat)
        skriv_csv("perioder_bas.csv", [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}
                                       for p in bas[0]])
        skriv_csv("cm_bas.csv", [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}
                                 for p in bas[1]])
        skriv_csv("dagfore_bas.csv", [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}
                                      for p in bas[2]])
    return {"resultat": resultat, "perioder": bas[0], "cm": bas[1], "da": bas[2], "underlag": u, "kostnad": kost}


if __name__ == "__main__":
    ut = kor()
    u = ut["underlag"]
    print(f"F3-data till {u.slut} UTC. Verkningsgrad: P_el,max = nivå + säsong, "
          f"amplitud {math.hypot(u.eta.a, u.eta.b):.0f} MW, RMSE {u.eta.rmse:.0f} MW")
    for a, k in ut["kostnad"].items():
        print(f"{a}: B = {k['bransle_eur_per_MWh_th']:.2f} EUR/MWh_th / η + avfall {k['avfall_eur_MWh']:.2f} "
              f"+ drift {k['drift_eur_MWh']:.2f} EUR/MWh_el  (EUR/SEK {k['eur_sek']:.3f})")
    print(f"\n{'ramp':5} {'DA':>3} {'år':>4} {'akt':>6} {'GWh_ned':>7} {'B':>5} {'EAM ned':>9} {'CM ned':>9} "
          f"{'DA spar':>9} {'EAM upp':>9} {'totalt':>10} {'M€':>6} {'natU t':>7} {'CMupp max':>10}")
    for r in ut["resultat"]:
        print(f"{r['rampfall']:5} {r['dagfore']:>3} {r['ar']:>4} {r['aktiveringar']:6d} "
              f"{r['aktiverad_MWh_el'] / 1e3:7.1f} {str(r['B_medel_EUR_MWh']):>5} {r['EAM_netto_EUR']:9d} "
              f"{r['CM_intakt_EUR']:9d} {r['DA_sparat_EUR']:9d} {r['EAM_upp_netto_EUR']:9d} {r['totalt_EUR']:10d} "
              f"{r['totalt_MEUR']:6.2f} {r['sparat_natururan_ton']:7.2f} {r['CM_upp_ovre_grans_EUR']:10d}")
