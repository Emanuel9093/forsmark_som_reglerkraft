#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hämtar day-ahead-priser (ENTSO-E A44) för SE1–SE4 och sparar i långformat.

API-nyckeln läses från miljövariabeln ENTSOE_API_KEY – skriv den aldrig i koden.
  PowerShell:  $env:ENTSOE_API_KEY = "din-nyckel"

Körning:
  python nedladdning/nedladdning_spotpris.py                        # 2023-10-08 – idag
  python nedladdning/nedladdning_spotpris.py 2025-01-01 2026-12-01

Resultat: data/entsoe_spotpris_SE1-4.csv
  time_utc, elomrade (SN1–SN4, som i Mimer), upplosning_min, pris_EUR_MWh

Från 2025-10-01 är day-ahead 15-minuters, innan timvis. ENTSO-E kan under
övergången publicera både 60- och 15-minutersserier; båda sparas och
upplosning_min skiljer dem åt. Endast standardbiblioteket används.
"""
import csv
import datetime as dt
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ZONER = {"SN1": "10Y1001A1001A44P", "SN2": "10Y1001A1001A45N",
         "SN3": "10Y1001A1001A46L", "SN4": "10Y1001A1001A47J"}
URL = "https://web-api.tp.entsoe.eu/api"
HAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repots rot
UT = os.path.join(HAR, "data", "entsoe_spotpris_SE1-4.csv")


def hamta(nyckel, eic, t0, t1):
    q = urllib.parse.urlencode({
        "securityToken": nyckel, "documentType": "A44",
        "in_Domain": eic, "out_Domain": eic,
        "periodStart": t0.strftime("%Y%m%d%H%M"), "periodEnd": t1.strftime("%Y%m%d%H%M"),
    })
    for forsok in range(5):
        try:
            with urllib.request.urlopen(f"{URL}?{q}", timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 400:
                return b""
            time.sleep(5 * (forsok + 1))
        except urllib.error.URLError:
            time.sleep(5 * (forsok + 1))
    raise RuntimeError(f"Misslyckades {eic} {t0}")


def tolka(xml):
    if not xml:
        return []
    rot = ET.fromstring(xml)
    if rot.tag.endswith("Acknowledgement_MarketDocument"):
        return []
    ns = {"n": rot.tag.split("}")[0].strip("{")}
    ut = []
    for ts in rot.findall("n:TimeSeries", ns):
        for per in ts.findall("n:Period", ns):
            a = dt.datetime.strptime(per.find("n:timeInterval/n:start", ns).text, "%Y-%m-%dT%H:%MZ")
            b = dt.datetime.strptime(per.find("n:timeInterval/n:end", ns).text, "%Y-%m-%dT%H:%MZ")
            m = {"PT15M": 15, "PT30M": 30, "PT60M": 60}[per.findtext("n:resolution", namespaces=ns)]
            punkter = {int(p.findtext("n:position", namespaces=ns)):
                       float(p.findtext("n:price.amount", namespaces=ns))
                       for p in per.findall("n:Point", ns)}
            pris = None
            # Kurvtyp A03: punkter utelämnas när priset är oförändrat -> fyll framåt
            for pos in range(1, int((b - a).total_seconds() // (60 * m)) + 1):
                pris = punkter.get(pos, pris)
                if pris is not None:
                    ut.append((a + dt.timedelta(minutes=m * (pos - 1)), m, pris))
    return ut


def main():
    nyckel = os.environ.get("ENTSOE_API_KEY")
    if not nyckel:
        sys.exit("Sätt miljövariabeln ENTSOE_API_KEY först.")
    start = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date(2023, 10, 8)
    slut = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date.today() + dt.timedelta(days=2)

    # Ett anrop per zon och månad (~18 s styck), körda parallellt.
    jobb = []
    for zon, eic in ZONER.items():
        a = dt.datetime.combine(start, dt.time()) - dt.timedelta(hours=2)   # täck lokal midnatt
        while a.date() < slut:
            b = min(a + dt.timedelta(days=31), dt.datetime.combine(slut, dt.time()))
            jobb.append((zon, eic, a, b))
            a = b

    def kor(j):
        zon, eic, a, b = j
        return zon, a, tolka(hamta(nyckel, eic, a, b))

    rader = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for zon, a, res in pool.map(kor, jobb):
            for t, m, p in res:
                rader[(t, zon, m)] = p
            print(f"{zon} {a.date()}: {len(res)} punkter", flush=True)

    with open(UT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["time_utc", "elomrade", "upplosning_min", "pris_EUR_MWh"])
        for (t, zon, m), p in sorted(rader.items()):
            w.writerow([t.strftime("%Y-%m-%d %H:%M:%S+00:00"), zon, m, p])
    print(f"Klart: {len(rader)} rader -> {UT}")


if __name__ == "__main__":
    main()
