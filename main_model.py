#%% CELL 1 – GEMENSAMMA INSTÄLLNINGAR, DATA OCH FUNKTIONER


import pandas as pd
import numpy as np


# ------------------------------------------------------------
# 1. GEMENSAMMA INSTÄLLNINGAR
# ------------------------------------------------------------

FILNAMN = "elpriser_SE3_2024_2025.csv"

PRODUKTION_MW = 1200
NEDREGLERING = 0.10

# Bränsle- och reaktordata
UTBRANNING_GWd_tU = 50
VERKNINGSGRAD = 0.33

NATURLIGT_URAN_kg_per_kgU = 9.4
SWU_per_kgU = 7.9

# Energi som produceras per kg färdigt kärnbränsle
ENERGI_PER_kgU = 24 * UTBRANNING_GWd_tU * VERKNINGSGRAD

print("Energi per kg färdigt bränsle:",
      ENERGI_PER_kgU, "MWh/kgU")


# ------------------------------------------------------------
# 2. KOSTNADSANTAGANDEN
# ------------------------------------------------------------

# Växelkurs SEK/USD
USD_SEK = {
    2024: 10.5614,
    2025: 9.8191
}

# Uranpris, USD/kgU
URAN_USD_kgU = {
    2024: 70.0,
    2025: 70.0
}

# Konverteringskostnad, USD/kgU
KONVERTERING_USD_kgU = {
    2024: 67.67,
    2025: 69.83
}

# Anrikningskostnad, USD/SWU
SWU_PRIS_USD = {
    2024: 172.0,
    2025: 187.5
}

# Tillverkningskostnad, USD/kgU
TILLVERKNING_USD_kgU = {
    2024: 513.0,
    2025: 513.0
}

# Avfallskostnad, SEK/MWh
AVFALL_SEK_MWh = {
    2024: 45.0,
    2025: 56.0
}

# Rörlig driftkostnad, USD/MWh
RÖRLIG_DRIFT_USD_MWh = {
    2024: 2.52,
    2025: 2.52
}


# ------------------------------------------------------------
# 3. LÄS IN OCH OMVANDLA ELPRISDATA TILL TIMPRISER
# ------------------------------------------------------------

df_priser = pd.read_csv(
    FILNAMN,
    sep=";",
    decimal=","
)

# Konvertera tidsstämplar till UTC
df_priser["time_start"] = pd.to_datetime(
    df_priser["time_start"],
    utc=True
)

df_priser["time_end"] = pd.to_datetime(
    df_priser["time_end"],
    utc=True
)

# Sortera efter starttid
df_priser = df_priser.sort_values(
    "time_start"
).reset_index(drop=True)

# Beräkna ursprunglig intervallängd i minuter
df_priser["duration_min"] = (
    df_priser["time_end"] - df_priser["time_start"]
).dt.total_seconds() / 60


# ------------------------------------------------------------
# 4. KORRIGERA AVVIKANDE INTERVALL VID VINTERTID
# ------------------------------------------------------------

# Vid övergången till vintertid finns två avvikande intervall
# i den hämtade filen:
#
# 2024: Ett intervall på 120 minuter som bedöms vara 60 minuter.
# 2025: Ett intervall på 75 minuter som bedöms vara 15 minuter.
#
# Korrigeringen bygger på kontrollen av tidsseriens intervall
# och ska ses som en datakorrigering.

antal_120_min = (
    df_priser["duration_min"] == 120
).sum()

antal_75_min = (
    df_priser["duration_min"] == 75
).sum()

print("\nAvvikande intervall före korrigering:")
print("120 minuter:", antal_120_min)
print("75 minuter:", antal_75_min)

# Korrigera 120-minutersintervallet till 60 minuter
mask_120 = df_priser["duration_min"] == 120

df_priser.loc[mask_120, "time_end"] = (
    df_priser.loc[mask_120, "time_start"]
    + pd.Timedelta(hours=1)
)

# Korrigera 75-minutersintervallet till 15 minuter
mask_75 = df_priser["duration_min"] == 75

df_priser.loc[mask_75, "time_end"] = (
    df_priser.loc[mask_75, "time_start"]
    + pd.Timedelta(minutes=15)
)

# Beräkna intervallängden igen efter korrigering
df_priser["duration_min"] = (
    df_priser["time_end"] - df_priser["time_start"]
).dt.total_seconds() / 60

df_priser["duration_h"] = (
    df_priser["duration_min"] / 60
)

# Kontrollera att alla intervall nu är 15 eller 60 minuter
if not df_priser["duration_min"].isin([15, 60]).all():
    raise ValueError(
        "Oväntad intervallängd efter korrigering."
    )

# Kontrollera att det inte finns dubbla starttider
if df_priser["time_start"].duplicated().any():
    raise ValueError(
        "Dubbla starttider hittades i prisdata."
    )

# Kontrollera att tidsintervallen ligger direkt efter varandra.
# Detta fångar både luckor och överlappningar.
gap = (
    df_priser["time_start"].iloc[1:].reset_index(drop=True)
    - df_priser["time_end"].iloc[:-1].reset_index(drop=True)
)

if not (gap == pd.Timedelta(0)).all():
    raise ValueError(
        "Prisdata innehåller luckor eller överlappande tidsintervall."
    )


# ------------------------------------------------------------
# 5. OMVANDLA ALLA PRISER TILL TIMPRISER
# ------------------------------------------------------------

# Gruppera efter hela UTC-timmar.
# Det gör att timmarna vid övergången till/från vintertid
# behandlas som separata faktiska timmar.

df_priser["hour_UTC"] = (
    df_priser["time_start"].dt.floor("h")
)

# Beräkna tidsvägt pris
df_priser["weighted_price"] = (
    df_priser["price_SEK_MWh"] * df_priser["duration_h"]
)

df_bas = df_priser.groupby("hour_UTC").agg(
    weighted_price=("weighted_price", "sum"),
    duration_h=("duration_h", "sum")
)

# Kontrollera att varje UTC-timme har exakt en timmes täckning
if not np.allclose(
    df_bas["duration_h"],
    1.0
):
    raise ValueError(
        "Alla timmar har inte exakt en timmes datatäckning."
    )

# Beräkna timpriset som tidsvägt medelvärde
df_bas["price_SEK_MWh"] = (
    df_bas["weighted_price"] / df_bas["duration_h"]
)

# Skapa tidskolumner
df_bas["time_start"] = df_bas.index

df_bas["time_end"] = (
    df_bas["time_start"] + pd.Timedelta(hours=1)
)

# Återställ index
df_bas = df_bas.reset_index(drop=True)

# Konvertera till svensk lokal tid
df_bas["local_time"] = (
    df_bas["time_start"].dt.tz_convert("Europe/Stockholm")
)

# Skapa årskolumn baserad på svensk lokal tid
df_bas["year"] = df_bas["local_time"].dt.year

# Begränsa till 2024 och 2025
df_bas = df_bas[
    df_bas["year"].isin([2024, 2025])
].copy()

# Kontrollera antal timmar per år
antal_timmar = df_bas.groupby("year").size()

förväntade_timmar = {
    2024: 8784,
    2025: 8760
}

print("\n========== KONTROLL AV ELPRISDATA ==========")

print("Antal timpriser totalt:", len(df_bas))
print("\nAntal timmar per år:")
print(antal_timmar)

for år, förväntat in förväntade_timmar.items():
    faktiskt = antal_timmar.get(år, 0)

    if faktiskt != förväntat:
        raise ValueError(
            f"Fel antal timmar för {år}: "
            f"{faktiskt}, förväntat {förväntat}."
        )

print("\nKontroll godkänd: 2024 och 2025 har komplett timdata.")


# ------------------------------------------------------------
# 6. BERÄKNA BRÄNSLE- OCH DRIFTKOSTNADER
# ------------------------------------------------------------

# Kostnaderna beräknas separat för respektive år.
# Alla kostnader omvandlas till SEK/MWh.

df_bas["uranium_cost_SEK_MWh"] = (
    df_bas["year"].map(URAN_USD_kgU)
    * NATURLIGT_URAN_kg_per_kgU
    * df_bas["year"].map(USD_SEK)
    / ENERGI_PER_kgU
)

df_bas["conversion_cost_SEK_MWh"] = (
    df_bas["year"].map(KONVERTERING_USD_kgU)
    * NATURLIGT_URAN_kg_per_kgU
    * df_bas["year"].map(USD_SEK)
    / ENERGI_PER_kgU
)

df_bas["enrichment_cost_SEK_MWh"] = (
    df_bas["year"].map(SWU_PRIS_USD)
    * SWU_per_kgU
    * df_bas["year"].map(USD_SEK)
    / ENERGI_PER_kgU
)

df_bas["manufacturing_cost_SEK_MWh"] = (
    df_bas["year"].map(TILLVERKNING_USD_kgU)
    * df_bas["year"].map(USD_SEK)
    / ENERGI_PER_kgU
)

# Total bränslekostnad
df_bas["fuel_cost_SEK_MWh"] = (
    df_bas["uranium_cost_SEK_MWh"]
    + df_bas["conversion_cost_SEK_MWh"]
    + df_bas["enrichment_cost_SEK_MWh"]
    + df_bas["manufacturing_cost_SEK_MWh"]
)

# Avfallskostnad
df_bas["waste_cost_SEK_MWh"] = (
    df_bas["year"].map(AVFALL_SEK_MWh)
)

# Rörlig driftkostnad
df_bas["variable_om_cost_SEK_MWh"] = (
    df_bas["year"].map(RÖRLIG_DRIFT_USD_MWh)
    * df_bas["year"].map(USD_SEK)
)

# Total rörlig kostnad per MWh
df_bas["total_cost_SEK_MWh"] = (
    df_bas["fuel_cost_SEK_MWh"]
    + df_bas["waste_cost_SEK_MWh"]
    + df_bas["variable_om_cost_SEK_MWh"]
)

# Täckningsbidrag per MWh
df_bas["margin_SEK_MWh"] = (
    df_bas["price_SEK_MWh"]
    - df_bas["total_cost_SEK_MWh"]
)


# ------------------------------------------------------------
# 7. SKRIV UT KOSTNADSANTAGANDEN
# ------------------------------------------------------------

print("\n========== RÖRLIGA KOSTNADER ==========")

for år in [2024, 2025]:

    rad = df_bas[df_bas["year"] == år].iloc[0]

    print(f"\nÅr {år}")
    print(
        f"Uranråvara: "
        f"{rad['uranium_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"Konvertering: "
        f"{rad['conversion_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"Anrikning: "
        f"{rad['enrichment_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"Bränsletillverkning: "
        f"{rad['manufacturing_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"Total bränslekostnad: "
        f"{rad['fuel_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"Avfall: "
        f"{rad['waste_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"Rörlig drift: "
        f"{rad['variable_om_cost_SEK_MWh']:.2f} SEK/MWh"
    )
    print(
        f"TOTAL RÖRLIG KOSTNAD: "
        f"{rad['total_cost_SEK_MWh']:.2f} SEK/MWh"
    )


# ------------------------------------------------------------
# 8. GEMENSAM FUNKTION FÖR EKONOMISKA BERÄKNINGAR
# ------------------------------------------------------------

def berakna_resultat(df_scenario):

    # Skapa en kopia så att ursprunglig DataFrame inte ändras
    df_scenario = df_scenario.copy()

    # Energi producerad under varje timme
    df_scenario["energy_MWh"] = (
        df_scenario["production_MW"]
        * df_scenario["duration_h"]
    )

    # Intäkter från elförsäljning
    df_scenario["revenue_SEK"] = (
        df_scenario["energy_MWh"]
        * df_scenario["price_SEK_MWh"]
    )

    # Kostnader i SEK för varje timme
    kostnadskolumner = [
        "uranium",
        "conversion",
        "enrichment",
        "manufacturing",
        "waste",
        "variable_om"
    ]

    for kostnad in kostnadskolumner:

        df_scenario[f"{kostnad}_cost_SEK"] = (
            df_scenario["energy_MWh"]
            * df_scenario[f"{kostnad}_cost_SEK_MWh"]
        )

    # Total bränslekostnad i SEK
    df_scenario["fuel_cost_SEK"] = (
        df_scenario["uranium_cost_SEK"]
        + df_scenario["conversion_cost_SEK"]
        + df_scenario["enrichment_cost_SEK"]
        + df_scenario["manufacturing_cost_SEK"]
    )

    # Total kostnad i SEK
    df_scenario["total_cost_SEK"] = (
        df_scenario["fuel_cost_SEK"]
        + df_scenario["waste_cost_SEK"]
        + df_scenario["variable_om_cost_SEK"]
    )

    # Täckningsbidrag i SEK
    df_scenario["contribution_SEK"] = (
        df_scenario["revenue_SEK"]
        - df_scenario["total_cost_SEK"]
    )

    # --------------------------------------------------------
    # Årsvis summering
    # --------------------------------------------------------

    summeringskolumner = [
        "energy_MWh",
        "revenue_SEK",
        "uranium_cost_SEK",
        "conversion_cost_SEK",
        "enrichment_cost_SEK",
        "manufacturing_cost_SEK",
        "fuel_cost_SEK",
        "waste_cost_SEK",
        "variable_om_cost_SEK",
        "total_cost_SEK",
        "contribution_SEK"
    ]

    annual_results = (
        df_scenario
        .groupby("year")[summeringskolumner]
        .sum()
    )

    # Lägg till MSEK-kolumner
    sek_kolumner = [
        kolumn for kolumn in annual_results.columns
        if kolumn.endswith("_SEK")
    ]

    for kolumn in sek_kolumner:
        annual_results[kolumn.replace("_SEK", "_MSEK")] = (
            annual_results[kolumn] / 1_000_000
        )

    # Genomsnittligt elpris och kostnad per producerad MWh
    annual_results["average_price_SEK_MWh"] = (
        annual_results["revenue_SEK"]
        / annual_results["energy_MWh"]
    )

    annual_results["average_cost_SEK_MWh"] = (
        annual_results["total_cost_SEK"]
        / annual_results["energy_MWh"]
    )

    annual_results["average_margin_SEK_MWh"] = (
        annual_results["contribution_SEK"]
        / annual_results["energy_MWh"]
    )

    return df_scenario, annual_results


# ------------------------------------------------------------
# 9. GEMENSAM FUNKTION FÖR UTSKRIFT AV ÅRSRESULTAT
# ------------------------------------------------------------

def skriv_ut_resultat(annual_results, scenario_namn):

    print("\n")
    print("=" * 65)
    print(scenario_namn)
    print("=" * 65)

    for år, rad in annual_results.iterrows():

        print(f"\nÅR {år}")
        print("-" * 45)

        print(
            f"Producerad energi: "
            f"{rad['energy_MWh']:,.0f} MWh"
        )

        print(
            f"Genomsnittligt elpris: "
            f"{rad['average_price_SEK_MWh']:.2f} SEK/MWh"
        )

        print(
            f"Genomsnittlig rörlig kostnad: "
            f"{rad['average_cost_SEK_MWh']:.2f} SEK/MWh"
        )

        print(
            f"Genomsnittlig marginal: "
            f"{rad['average_margin_SEK_MWh']:.2f} SEK/MWh"
        )

        print("\nINTÄKTER OCH KOSTNADER")

        print(
            f"Intäkter: "
            f"{rad['revenue_MSEK']:,.2f} MSEK"
        )

        print(
            f"Bränslekostnad: "
            f"{rad['fuel_cost_MSEK']:,.2f} MSEK"
        )

        print(
            f"Avfallskostnad: "
            f"{rad['waste_cost_MSEK']:,.2f} MSEK"
        )

        print(
            f"Rörlig driftkostnad: "
            f"{rad['variable_om_cost_MSEK']:,.2f} MSEK"
        )

        print(
            f"Total kostnad: "
            f"{rad['total_cost_MSEK']:,.2f} MSEK"
        )

        print(
            f"TÄCKNINGSBIDRAG: "
            f"{rad['contribution_MSEK']:,.2f} MSEK"
        )


print("\nCell 1 är färdig.")


#%% CELL 2 – SCENARIO A: OFÖRÄNDRAD PRODUKTION


# Skapa en separat DataFrame från grunddata
df_a = df_bas.copy()

# Konstant produktion under alla timmar
df_a["production_MW"] = PRODUKTION_MW

# Beräkna ekonomiskt resultat
df_a, annual_results_a = berakna_resultat(df_a)

# Skriv ut årsresultat
skriv_ut_resultat(
    annual_results_a,
    "SCENARIO A – EJ ANPASSAD PRODUKTION"
)


#%% CELL 3 – SCENARIO B: EFFEKTNEDREGLERING

# Skapa en separat DataFrame från grunddata
df_b = df_bas.copy()

# Beräkna marginalen per MWh
df_b["margin_SEK_MWh"] = (
    df_b["price_SEK_MWh"]
    - df_b["total_cost_SEK_MWh"]
)

# Utgå från maximal produktion
df_b["production_MW"] = PRODUKTION_MW

# Reducera effekten med 10 % när marginalen är noll eller negativ
df_b.loc[
    df_b["margin_SEK_MWh"] <= 0,
    "production_MW"
] = PRODUKTION_MW * (1 - NEDREGLERING)

# Beräkna produktionsfaktor
df_b["production_factor"] = (
    df_b["production_MW"] / PRODUKTION_MW
)

# Beräkna ekonomiskt resultat
df_b, annual_results_b = berakna_resultat(df_b)

# Skriv ut årsresultat
skriv_ut_resultat(
    annual_results_b,
    "SCENARIO B – 10 % EFFEKTNEDREGLERING VID NEGATIV MARGINAL"
)

# ------------------------------------------------------------
# SAMMANFATTNING AV NEDREGLERINGEN
# ------------------------------------------------------------

print("\n========== NEDREGLERING ==========")

for år in [2024, 2025]:

    df_år = df_b[df_b["year"] == år]

    antal_nedreglerade = (
        df_år["production_MW"] < PRODUKTION_MW
    ).sum()

    antal_timmar = len(df_år)

    andel_nedreglerade = (
        antal_nedreglerade / antal_timmar * 100
    )

    print(f"\nÅr {år}")
    print(
        f"Antal nedreglerade timmar: "
        f"{antal_nedreglerade}"
    )
    print(
        f"Andel nedreglerade timmar: "
        f"{andel_nedreglerade:.2f} %"
    )
    

#%% CELL 4 – JÄMFÖRELSE MELLAN SCENARIO A OCH B

# ------------------------------------------------------------
# 1. DEFINIERA VILKA RESULTAT SOM SKA JÄMFÖRAS
# ------------------------------------------------------------

jamforelse_kolumner = {
    "Producerad energi (MWh)": "energy_MWh",
    "Genomsnittlig marginal (SEK/MWh)": "average_margin_SEK_MWh",
    "Intäkter (MSEK)": "revenue_MSEK",
    "Bränslekostnad (MSEK)": "fuel_cost_MSEK",
    "Avfallskostnad (MSEK)": "waste_cost_MSEK",
    "Rörlig driftkostnad (MSEK)": "variable_om_cost_MSEK",
    "Total kostnad (MSEK)": "total_cost_MSEK",
    "TÄCKNINGSBIDRAG (MSEK)": "contribution_MSEK"
}


# ------------------------------------------------------------
# 2. SKAPA JÄMFÖRELSETABELLER
# ------------------------------------------------------------

def skapa_jamforelsetabell(ar):

    # Hämta årsresultat för respektive scenario
    resultat_a = annual_results_a.loc[ar]
    resultat_b = annual_results_b.loc[ar]

    # Hämta värden för respektive scenario
    varden_a = [
        resultat_a[kolumn]
        for kolumn in jamforelse_kolumner.values()
    ]

    varden_b = [
        resultat_b[kolumn]
        for kolumn in jamforelse_kolumner.values()
    ]

    # Beräkna procentuell skillnad från A till B
    procentuell_skillnad = [
        ((b - a) / abs(a) * 100) if a != 0 else float("nan")
        for a, b in zip(varden_a, varden_b)
    ]

    # Skapa jämförelsetabell
    tabell = pd.DataFrame({
        "Nyckeltal": list(jamforelse_kolumner.keys()),
        "Scenario A": varden_a,
        "Scenario B": varden_b,
        "Diff (%)": procentuell_skillnad
    })

    return tabell


# ------------------------------------------------------------
# 3. SKRIV UT JÄMFÖRELSETABELLER FÖR 2024 OCH 2025
# ------------------------------------------------------------

tabell_2024 = skapa_jamforelsetabell(2024)
tabell_2025 = skapa_jamforelsetabell(2025)

print("\n")
print("=" * 95)
print("JÄMFÖRELSE MELLAN SCENARIO A OCH B – ÅR 2024")
print("=" * 95)

print(
    tabell_2024.to_string(
        index=False,
        formatters={
            "Scenario A": "{:.0f}".format,
            "Scenario B": "{:.0f}".format,
            "Procentuell skillnad (%)": "{:+.2f} %".format
        }
    )
)

print("\n")
print("=" * 95)
print("JÄMFÖRELSE MELLAN SCENARIO A OCH B – ÅR 2025")
print("=" * 95)

print(
    tabell_2025.to_string(
        index=False,
        formatters={
            "Scenario A": "{:.0f}".format,
            "Scenario B": "{:.0f}".format,
            "Diff (%)": "{:+.2f}".format
        }
    )
)