#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hämtar mFRR-energipriser (gamla reglerkraftmarknaden, timvis) från Mimer
för 2020-01-01 – 2025-03-04 och slår ihop dem med 15-minuters EAM-data
(data/mimer_mFRR_EAM.csv) från 2025-03-05 och framåt.

Resultat: data/mimer_mFRR_energi_2020_2026.csv
  time_utc        start av perioden i UTC (ISO 8601)
  period_local    start av perioden i svensk lokaltid
  elomrade        SN1–SN4
  upplosning_min  60 (gamla marknaden) eller 15 (EAM)
  upp_pris        EUR/MWh
  upp_volym_MW    aktiverad uppregleringsvolym (medeleffekt under perioden)
  ned_pris        EUR/MWh
  ned_volym_MW    aktiverad nedregleringsvolym (medeleffekt under perioden)
  marknad         RKM (gamla timmarknaden) eller EAM

Observera: i gamla datan är upp-/nedpriset lika med spotpriset de timmar då
ingen reglering skett. Filtrera på volym > 0 för att få faktiska regleringspriser.

Endast standardbiblioteket används.
"""
import csv
import datetime as dt
import os
import urllib.request

HAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repots rot
CACHE = os.path.join(HAR, "data")
EAM_FIL = os.path.join(CACHE, "mimer_mFRR_EAM.csv")
UT_FIL = os.path.join(CACHE, "mimer_mFRR_energi_2020_2026.csv")

URL = ("https://mimer.svk.se/ManualFrequencyRestorationReserve/DownloadText"
       "?periodFrom={fr}%2000%3A00%3A00&periodTo={to}%2000%3A00%3A00&ConstraintAreaId=0")

START = dt.date(2020, 1, 1)          # tidigaste data i Mimer
EAM_START_UTC = dt.datetime(2025, 3, 4, 23, 0)  # = 2025-03-05 00:00 lokal tid


def sista_sondagen(ar, manad):
    d = dt.date(ar, manad + 1, 1) - dt.timedelta(days=1) if manad < 12 else dt.date(ar, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - 6) % 7)


def lokal_till_utc(lokal, andra_forekomsten=False):
    """Svensk lokaltid -> UTC (EU-regler: sommartid sista söndagen i mars
    01:00 UTC till sista söndagen i oktober 01:00 UTC)."""
    ar = lokal.year
    st_start = dt.datetime.combine(sista_sondagen(ar, 3), dt.time(1))
    st_slut = dt.datetime.combine(sista_sondagen(ar, 10), dt.time(1))
    if andra_forekomsten:
        return lokal - dt.timedelta(hours=1)
    kandidat = lokal - dt.timedelta(hours=2)
    return kandidat if st_start <= kandidat < st_slut else lokal - dt.timedelta(hours=1)


def tal(s):
    s = s.strip()
    return float(s.replace(",", ".")) if s else None


def hamta_ar(fran, till):
    url = URL.format(fr=fran.strftime("%m%%2F%d%%2F%Y"), to=till.strftime("%m%%2F%d%%2F%Y"))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        text = r.read().decode("utf-8-sig")
    rader = []
    for x in csv.reader(text.splitlines()[1:], delimiter=";"):
        if not x or x[0].startswith("Summa"):
            continue
        andra = x[0].endswith(":01")          # andra 02:00 vid omställning till vintertid
        lokal = dt.datetime.strptime(x[0][:14] + "00", "%Y-%m-%d %H:%M")
        utc = lokal_till_utc(lokal, andra)
        if utc >= EAM_START_UTC:
            continue
        rader.append({
            "time_utc": utc.strftime("%Y-%m-%d %H:%M:%S+00:00"),
            "period_local": lokal.strftime("%Y-%m-%d %H:%M"),
            "elomrade": x[1], "upplosning_min": 60,
            "upp_pris": tal(x[2]), "upp_volym_MW": tal(x[3]),
            "ned_pris": tal(x[4]), "ned_volym_MW": tal(x[5]),
            "marknad": "RKM",
        })
    return rader


def las_eam():
    rader = []
    with open(EAM_FIL, encoding="utf-8") as f:
        for d in csv.DictReader(f):
            g = lambda k: float(d[k]) if d[k] else 0.0
            rader.append({
                "time_utc": d["time_utc"], "period_local": d["period_local"],
                "elomrade": d["Elområde"], "upplosning_min": 15,
                "upp_pris": g("mFRR Upp Pris"),
                "upp_volym_MW": g("mFRR Upp Volym SA (MW)") + g("mFRR Upp Volym DA (MW)"),
                "ned_pris": g("mFRR Ner Pris"),
                "ned_volym_MW": g("mFRR Ner Volym SA (MW)") + g("mFRR Ner Volym DA (MW)"),
                "marknad": "EAM",
            })
    return rader


def main():
    rkm = []
    ar = START.year
    while dt.date(ar, 1, 1) <= EAM_START_UTC.date():
        fran = max(dt.date(ar, 1, 1), START)
        till = min(dt.date(ar + 1, 1, 1), dt.date(2025, 3, 6))
        print(f"Hämtar {fran} – {till} ...")
        rkm += hamta_ar(fran, till)
        ar += 1
    unika = {(r["time_utc"], r["elomrade"]): r for r in rkm}
    eam = las_eam()
    alla = sorted(list(unika.values()) + eam, key=lambda r: (r["time_utc"], r["elomrade"]))
    falt = ["time_utc", "period_local", "elomrade", "upplosning_min", "upp_pris",
            "upp_volym_MW", "ned_pris", "ned_volym_MW", "marknad"]
    with open(UT_FIL, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=falt)
        w.writeheader()
        w.writerows(alla)
    print(f"RKM-rader: {len(unika)}, EAM-rader: {len(eam)}, totalt {len(alla)} -> {UT_FIL}")


if __name__ == "__main__":
    main()
