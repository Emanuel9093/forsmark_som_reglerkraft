#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Hämtar faktisk produktion per produktionsenhet (ENTSO-E A73, "Actual
Generation per Generation Unit") för hela Sverige och sparar i långformat.
ENTSO-E publicerar A73 per kontrollområde (Sverige), inte per elområde,
och anger inte vilket elområde enheten ligger i.

API-nyckeln läses från miljövariabeln ENTSOE_API_KEY – skriv den aldrig i koden.
  PowerShell:  $env:ENTSOE_API_KEY = "din-nyckel"

Körning:
  python nedladdning/nedladdning_entsoe_enheter.py                     # 2025-03-01 – idag
  python nedladdning/nedladdning_entsoe_enheter.py 2026-01-01 2026-12-01

Resultat:
  data/entsoe_enheter/SE_<datum>.csv   ett dygn per fil (hämtas inte om)
  data/entsoe_produktion_per_enhet_SE.csv
      time_utc, enhet_eic, enhet_namn, kraftslag, upplosning_min, MW

ENTSO-E tillåter högst ett dygn per anrop för A73 (även med registeredResource),
så skriptet hämtar dygnen parallellt i flera trådar.
Endast standardbiblioteket används.
"""
import csv
import datetime as dt
import io
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor

OMRADEN = {"SE": "10YSE-1--------K"}   # kontrollområde Sverige
KRAFTSLAG = {
    "B01": "Biomassa", "B04": "Gas", "B05": "Kol", "B06": "Olja",
    "B10": "Pumpkraft", "B11": "Vattenkraft (strömkraft)", "B12": "Vattenkraft (magasin)",
    "B14": "Kärnkraft", "B15": "Övrig förnybar", "B16": "Sol", "B17": "Avfall",
    "B18": "Havsvind", "B19": "Landvind", "B20": "Övrigt", "B25": "Energilager",
}
URL = "https://web-api.tp.entsoe.eu/api"
HAR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repots rot
CACHE = os.path.join(HAR, "data")
FALT = ["time_utc", "enhet_eic", "enhet_namn", "kraftslag", "upplosning_min", "MW"]


def hamta_dygn(nyckel, omr_eic, dag):
    start = dag.strftime("%Y%m%d0000")
    slut = (dag + dt.timedelta(days=1)).strftime("%Y%m%d0000")
    q = urllib.parse.urlencode({
        "securityToken": nyckel, "documentType": "A73", "processType": "A16",
        "in_Domain": omr_eic, "periodStart": start, "periodEnd": slut,
    })
    for forsok in range(5):
        try:
            with urllib.request.urlopen(f"{URL}?{q}", timeout=120) as r:
                data = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 400:            # ingen data för perioden
                return []
            if e.code in (429, 503) or e.code >= 500:
                time.sleep(5 * (forsok + 1))
                continue
            raise
        except urllib.error.URLError:
            time.sleep(5 * (forsok + 1))
    else:
        raise RuntimeError(f"Misslyckades att hämta {dag}")

    dokument = []
    if data[:2] == b"PK":                 # stora svar kommer som zip
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            dokument = [z.read(n) for n in z.namelist()]
    else:
        dokument = [data]

    rader = []
    for doc in dokument:
        rot = ET.fromstring(doc)
        ns = {"n": rot.tag.split("}")[0].strip("{")}
        if rot.tag.endswith("Acknowledgement_MarketDocument"):
            continue
        for ts in rot.findall("n:TimeSeries", ns):
            psr = ts.find("n:MktPSRType", ns)
            typ = psr.findtext("n:psrType", default="", namespaces=ns) if psr is not None else ""
            res = psr.find("n:PowerSystemResources", ns) if psr is not None else None
            eic = res.findtext("n:mRID", default="", namespaces=ns) if res is not None else ""
            namn = res.findtext("n:name", default="", namespaces=ns) if res is not None else ""
            for per in ts.findall("n:Period", ns):
                t0 = dt.datetime.strptime(per.find("n:timeInterval/n:start", ns).text, "%Y-%m-%dT%H:%MZ")
                upl = per.findtext("n:resolution", namespaces=ns)
                minuter = {"PT15M": 15, "PT30M": 30, "PT60M": 60}[upl]
                t1 = dt.datetime.strptime(per.find("n:timeInterval/n:end", ns).text, "%Y-%m-%dT%H:%MZ")
                antal = int((t1 - t0).total_seconds() // (60 * minuter))
                # Kurvtyp A03: en punkt skickas bara när värdet ändras och gäller
                # tills nästa punkt. Fyll därför ut varje period till fulla steg.
                punkter = {int(p.findtext("n:position", namespaces=ns)):
                           float(p.findtext("n:quantity", namespaces=ns))
                           for p in per.findall("n:Point", ns)}
                mw = None
                for pos in range(1, antal + 1):
                    mw = punkter.get(pos, mw)
                    if mw is None:
                        continue
                    t = t0 + dt.timedelta(minutes=minuter * (pos - 1))
                    rader.append({
                        "time_utc": t.strftime("%Y-%m-%d %H:%M:%S+00:00"),
                        "enhet_eic": eic, "enhet_namn": namn,
                        "kraftslag": KRAFTSLAG.get(typ, typ),
                        "upplosning_min": minuter, "MW": mw,
                    })
    return rader


def main():
    nyckel = os.environ.get("ENTSOE_API_KEY")
    if not nyckel:
        sys.exit("Sätt miljövariabeln ENTSOE_API_KEY först.")
    start = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date(2025, 3, 1)
    slut = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date.today()
    omr = "SE"
    dagmapp = os.path.join(CACHE, "entsoe_enheter")
    os.makedirs(dagmapp, exist_ok=True)

    # ENTSO-E tillåter bara ett dygn per anrop för A73 (även per enhet),
    # så dygnen hämtas parallellt. 6 trådar håller oss gott under 400 anrop/min.
    saknas = []
    dag = start
    while dag < slut:
        if not os.path.exists(os.path.join(dagmapp, f"{omr}_{dag}.csv")):
            saknas.append(dag)
        dag += dt.timedelta(days=1)
    print(f"{len(saknas)} dygn att hämta")

    def jobb(d):
        rader = hamta_dygn(nyckel, OMRADEN[omr], d)
        tmp = os.path.join(dagmapp, f"{omr}_{d}.tmp")
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FALT)
            w.writeheader()
            w.writerows(rader)
        os.replace(tmp, os.path.join(dagmapp, f"{omr}_{d}.csv"))  # halvfärdiga filer räknas aldrig som klara
        return d, len(rader)

    with ThreadPoolExecutor(max_workers=6) as pool:
        for d, n in pool.map(jobb, saknas):
            print(f"{d}: {n} rader", flush=True)

    ut = os.path.join(CACHE, f"entsoe_produktion_per_enhet_{omr}.csv")
    n = 0
    with open(ut, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FALT)
        w.writeheader()
        for namn in sorted(os.listdir(dagmapp)):
            if not namn.startswith(omr + "_"):
                continue
            d = namn[len(omr) + 1:-4]
            if not (str(start) <= d < str(slut)):
                continue
            with open(os.path.join(dagmapp, namn), encoding="utf-8") as g:
                for r in csv.DictReader(g):
                    w.writerow(r)
                    n += 1
    print(f"Klart: {n} rader -> {ut}")


if __name__ == "__main__":
    main()
