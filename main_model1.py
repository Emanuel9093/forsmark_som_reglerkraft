#%% CELL 1 – GEMENSAMMA INSTÄLLNINGAR, DATA OCH FUNKTIONER


import pandas as pd
import numpy as np


# ------------------------------------------------------------
# 1. GEMENSAMMA INSTÄLLNINGAR
# ------------------------------------------------------------

FILNAMN = "elpriser_SE3_2024_2025.csv"

PRODUKTION_MW = 1200

# mFRR – tekniska och ekonomiska antaganden
MFRR_CM_FIL = "MFRR_CM.csv"
MFRR_EAM_FIL = "MFRR_EAM.csv"
MFRR_EAM_KVART_FIL = "MFRR_EAM _1.csv"
MFRR_ELomrade = "SN3"       # Antas motsvara SE3; verifiera mot datakällan
MFRR_KAPACITET_MW = 33.375  # Maximal nedreglering inom 12,5 min
RAMP_NED_MW_MIN = 2.67
AKTIVERINGSTID_MIN = 12.5
ANTAGNINGS_SANNOLIKHET = 0.50
SLUMP_SEED = 42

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

# EXR är växelkursen EUR/SEK i prisfilen och används för mFRR-priserna.
df_priser["weighted_EXR"] = (
    df_priser["EXR"] * df_priser["duration_h"]
)

df_bas = df_priser.groupby("hour_UTC").agg(
    weighted_price=("weighted_price", "sum"),
    weighted_EXR=("weighted_EXR", "sum"),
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

df_bas["EUR_SEK"] = (
    df_bas["weighted_EXR"] / df_bas["duration_h"]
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


# ------------------------------------------------------------
# 5B. LÄS IN OCH KOPPLA CM- OCH EAM-DATA
# ------------------------------------------------------------

# Period används som leveransperiod. Publiceringstidpunkt används
# inte för matchning mellan CM och EAM.

def las_in_mfrr(filnamn, elomrade):
    df = pd.read_csv(
        filnamn,
        sep=";",
        decimal=",",
        encoding="utf-8-sig"
    )

    # Ta bort tomma exportkolumner
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")].copy()

    # Filtrera elområde och ta bort summeringsrader som inte har datum
    df = df[df["Elområde"] == elomrade].copy()
    df["Period"] = pd.to_datetime(df["Period"], errors="coerce")
    df = df.dropna(subset=["Period"])

    # Säkerställ numeriska värden
    for kolumn in df.columns:
        if kolumn not in ["Period", "Elområde", "Publiceringstidpunkt"]:
            df[kolumn] = pd.to_numeric(df[kolumn], errors="coerce")

    if df["Period"].duplicated().any():
        raise ValueError(f"Dubbla leveransperioder hittades i {filnamn}.")

    return df


df_cm = las_in_mfrr(MFRR_CM_FIL, MFRR_ELomrade)
df_eam_gammal = las_in_mfrr(MFRR_EAM_FIL, MFRR_ELomrade)

# Den äldre EAM-exporten används till och med 31 mars 2025.
# Från 1 april 2025 används den nya kvartstidsfilen, eftersom den
# innehåller SA- och DA-volymer med 15 minuters upplösning.
df_eam_gammal = df_eam_gammal.loc[
    df_eam_gammal["Period"] < pd.Timestamp("2025-04-01")
].copy()
df_eam_gammal = df_eam_gammal[[
    "Period",
    "mFRR Ned Pris (EUR/MWh)",
    "mFRR Ned Volym (MW)h"
]]

# Läs in den nya kvartstidsfilen.
df_eam_kvart = las_in_mfrr(MFRR_EAM_KVART_FIL, MFRR_ELomrade)

# SA- och DA-volymerna anges som MW under respektive 15-minutersperiod.
# Omvandla därför varje kvart till energi: MW * 0,25 h = MWh.
df_eam_kvart["EAM_ned_volym_MW"] = (
    df_eam_kvart["mFRR Ner Volym SA (MW)"].fillna(0)
    + df_eam_kvart["mFRR Ner Volym DA (MW)"].fillna(0)
).clip(lower=0)
df_eam_kvart["EAM_ned_energi_MWh"] = (
    df_eam_kvart["EAM_ned_volym_MW"] * 0.25
)

# Aggregera kvartsvärden till leveranstimmar.
# Volymen summeras som energi. Priset viktas med aktiverad volym,
# eftersom det ger ett representativt pris för den aktiverade energin.
def aggregera_eam_kvart_till_timma(grupp):
    volym = grupp["EAM_ned_volym_MW"]
    pris = grupp["mFRR Ner Pris"]
    energi = grupp["EAM_ned_energi_MWh"].sum()
    viktad_volym = volym.sum()

    if viktad_volym > 0:
        timpris = (pris * volym).sum() / viktad_volym
    else:
        # Om ingen nedregleringsvolym aktiverats används medelpriset
        # för kvartarna som finns i timmen.
        timpris = pris.mean()

    return pd.Series({
        "mFRR Ned Pris (EUR/MWh)": timpris,
        "mFRR Ned Volym (MW)h": energi
    })

df_eam_ny = (
    df_eam_kvart.groupby(df_eam_kvart["Period"].dt.floor("h"))
    .apply(aggregera_eam_kvart_till_timma)
    .reset_index()
    .rename(columns={"Period": "Period"})
)

# Säkerställ samma tidsperiod och kolumnstruktur innan filerna slås ihop.
df_eam = pd.concat(
    [df_eam_gammal, df_eam_ny],
    ignore_index=True
).sort_values("Period").reset_index(drop=True)

if df_eam["Period"].duplicated().any():
    raise ValueError("Dubbla EAM-leveranstimmar efter sammanslagning.")

# Behåll relevanta CM-kolumner och matcha CM/EAM på leveransperiod.
df_cm = df_cm[[
    "Period",
    "mFRR Ned Pris (EUR/MW)",
    "mFRR Ned Volym (MW)"
]]

df_mfrr = pd.merge(
    df_cm,
    df_eam,
    on="Period",
    how="outer",
    validate="one_to_one"
)

# Prisfilens lokala tid görs naiv för matchning mot Period i Mimer-exporten.
df_bas["local_time_naive"] = df_bas["local_time"].dt.tz_localize(None)

# Mimer-exporten markerar den andra timmen vid vintertidsomställningen
# som 02:01. Prisfilen innehåller två riktiga 02:00-timmar; den senare
# får därför samma särskilda etikett före matchningen.
dublett_lokal_tid = df_bas["local_time_naive"].duplicated(keep="first")
df_bas.loc[dublett_lokal_tid, "local_time_naive"] += pd.Timedelta(minutes=1)

df_bas = df_bas.merge(
    df_mfrr,
    left_on="local_time_naive",
    right_on="Period",
    how="left",
    validate="one_to_one"
)

# Datatäckning: saknad EAM-data är INTE samma sak som noll aktivering.
df_bas["CM_data_available"] = df_bas["mFRR Ned Pris (EUR/MW)"].notna()
df_bas["EAM_data_available"] = df_bas["mFRR Ned Pris (EUR/MWh)"].notna()
df_bas["MFRR_data_complete"] = (
    df_bas["CM_data_available"] & df_bas["EAM_data_available"]
)

print("\n========== KONTROLL AV mFRR-DATA ==========")
print("CM-perioder:", df_cm["Period"].min(), "–", df_cm["Period"].max())
print("EAM-perioder:", df_eam["Period"].min(), "–", df_eam["Period"].max())
print("EAM-timmar från gammal timfil:", len(df_eam_gammal))
print("EAM-timmar från ny kvartfil:", len(df_eam_ny))
print("Timmar med både CM- och EAM-data:", int(df_bas["MFRR_data_complete"].sum()))
print("Timmar utan EAM-data:", int((~df_bas["EAM_data_available"]).sum()))
if (~df_bas["EAM_data_available"]).any():
    print("Perioder utan EAM-data:")
    print(df_bas.loc[~df_bas["EAM_data_available"], "local_time_naive"].to_string(index=False))

# Kontrollera att den tekniska kapaciteten stämmer med rampantagandet.
beraknad_max_nedreglering = RAMP_NED_MW_MIN * AKTIVERINGSTID_MIN
if not np.isclose(beraknad_max_nedreglering, MFRR_KAPACITET_MW, atol=0.01):
    print("VARNING: MFRR_KAPACITET_MW skiljer sig från ramp * aktiveringstid.")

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


#%% CELL 3 – SCENARIO B: mFRR-NEDREGLERING

# Scenario B simulerar Forsmarks deltagande på CM och EAM.
# Antaganden:
# 1. Forsmark erbjuder högst MFRR_KAPACITET_MW i nedregleringskapacitet.
# 2. CM-budet antas med ANTAGNINGS_SANNOLIKHET.
# 3. Om CM-budet antas kan Forsmark tilldelas upp till sin kapacitet
#    av den historiskt aktiverade nedregleringsvolymen i SE3.
# 4. EAM-volymen är områdesdata, inte Forsmarks faktiska aktivering.
# 5. Perioder där EAM-data saknas används inte för mFRR-simuleringen.

# Reproducerbar slumpning: samma seed ger samma antagningsutfall.
rng = np.random.default_rng(SLUMP_SEED)

df_b = df_bas.copy()

# Utgå från full produktion
df_b["production_MW"] = PRODUKTION_MW

# CM-bud kan bara simuleras där både CM- och EAM-data finns.
# Vi kräver också att CM visar en positiv upphandlad nedregleringsvolym.
df_b["CM_market_available"] = (
    df_b["MFRR_data_complete"]
    & (df_b["mFRR Ned Volym (MW)"].fillna(0) > 0)
    & df_b["mFRR Ned Pris (EUR/MW)"].notna()
)

# Slumpmässigt antagningsbesked med 50 % sannolikhet.
df_b["CM_antaget"] = False
mask_cm = df_b["CM_market_available"]
df_b.loc[mask_cm, "CM_antaget"] = (
    rng.random(mask_cm.sum()) < ANTAGNINGS_SANNOLIKHET
)

# Kapacitet som Forsmark antas få avropad i CM.
df_b["CM_kapacitet_Forsmark_MW"] = np.where(
    df_b["CM_antaget"],
    MFRR_KAPACITET_MW,
    0.0
)

# Historisk nedregleringsvolym i EAM är angiven som MW)h i exporten.
# Vi tolkar den som MWh för respektive leveranstimme.
df_b["EAM_omradesvolym_MWh"] = (
    df_b["mFRR Ned Volym (MW)h"].fillna(0).clip(lower=0)
)

# Forsmarks simulerade aktivering begränsas av:
# - antagen CM-kapacitet,
# - områdets historiska EAM-aktivering,
# - teknisk maxkapacitet under aktiveringstiden.
df_b["aktiverad_nedreglering_MWh"] = np.minimum.reduce([
    df_b["EAM_omradesvolym_MWh"].to_numpy(),
    df_b["CM_kapacitet_Forsmark_MW"].to_numpy(),
    np.full(len(df_b), MFRR_KAPACITET_MW)
])

# Timvis data: MWh under en timme motsvarar medeleffekt i MW.
df_b["nedreglering_MW"] = (
    df_b["aktiverad_nedreglering_MWh"] / df_b["duration_h"]
)

# Faktisk simulerad produktion efter nedreglering.
df_b["production_MW"] = (
    PRODUKTION_MW - df_b["nedreglering_MW"]
)

# Beräkna produktionsenergi och produktionskostnader med befintlig funktion.
df_b, annual_results_b = berakna_resultat(df_b)

# Spotpositionen antas vara 1 200 MW försåld före aktivering.
# Nedreglerad energi avräknas separat via EAM i denna förenklade modell.
df_b["spot_revenue_SEK"] = (
    PRODUKTION_MW
    * df_b["duration_h"]
    * df_b["price_SEK_MWh"]
)

# CM-priset är EUR/MW för kapacitet. Antaget bud får ersättning
# för den kapacitet Forsmark har fått avropad under en timme.
df_b["CM_revenue_EUR"] = (
    df_b["mFRR Ned Pris (EUR/MW)"].fillna(0)
    * df_b["CM_kapacitet_Forsmark_MW"]
    * df_b["duration_h"]
)

# EAM-kassaflöde för producent vid nedreglering:
# positivt nedregleringspris ger kostnad; negativt pris ger intäkt.
df_b["EAM_cashflow_EUR"] = (
    -df_b["mFRR Ned Pris (EUR/MWh)"].fillna(0)
    * df_b["aktiverad_nedreglering_MWh"]
)

# Omvandla EUR till SEK med timmens EUR/SEK från elprisfilen.
df_b["CM_revenue_SEK"] = (
    df_b["CM_revenue_EUR"] * df_b["EUR_SEK"]
)
df_b["EAM_cashflow_SEK"] = (
    df_b["EAM_cashflow_EUR"] * df_b["EUR_SEK"]
)

# Total marknadsintäkt = spotintäkt + CM-ersättning + EAM-avräkning.
df_b["revenue_SEK"] = (
    df_b["spot_revenue_SEK"]
    + df_b["CM_revenue_SEK"]
    + df_b["EAM_cashflow_SEK"]
)

# Täckningsbidrag efter produktionskostnader.
df_b["contribution_SEK"] = (
    df_b["revenue_SEK"] - df_b["total_cost_SEK"]
)

# Uppdatera årsresultaten med de separata marknadsflödena.
annual_results_b = df_b.groupby("year").agg(
    energy_MWh=("energy_MWh", "sum"),
    spot_revenue_SEK=("spot_revenue_SEK", "sum"),
    CM_revenue_SEK=("CM_revenue_SEK", "sum"),
    EAM_cashflow_SEK=("EAM_cashflow_SEK", "sum"),
    revenue_SEK=("revenue_SEK", "sum"),
    uranium_cost_SEK=("uranium_cost_SEK", "sum"),
    conversion_cost_SEK=("conversion_cost_SEK", "sum"),
    enrichment_cost_SEK=("enrichment_cost_SEK", "sum"),
    manufacturing_cost_SEK=("manufacturing_cost_SEK", "sum"),
    fuel_cost_SEK=("fuel_cost_SEK", "sum"),
    waste_cost_SEK=("waste_cost_SEK", "sum"),
    variable_om_cost_SEK=("variable_om_cost_SEK", "sum"),
    total_cost_SEK=("total_cost_SEK", "sum"),
    contribution_SEK=("contribution_SEK", "sum")
)

# MSEK-kolumner för utskrift och jämförelse.
for kolumn in [
    "spot_revenue_SEK", "CM_revenue_SEK", "EAM_cashflow_SEK",
    "revenue_SEK", "uranium_cost_SEK", "conversion_cost_SEK",
    "enrichment_cost_SEK", "manufacturing_cost_SEK", "fuel_cost_SEK",
    "waste_cost_SEK", "variable_om_cost_SEK", "total_cost_SEK",
    "contribution_SEK"
]:
    annual_results_b[kolumn.replace("_SEK", "_MSEK")] = (
        annual_results_b[kolumn] / 1_000_000
    )

# Genomsnittligt spotpris beräknas mot planerad spotvolym (1 200 MW),
# eftersom spotpositionen antas ligga kvar även när EAM aktiverar nedreglering.
antal_timmar_per_ar = df_b.groupby("year").size()
annual_results_b["average_price_SEK_MWh"] = (
    annual_results_b["spot_revenue_SEK"]
    / (PRODUKTION_MW * antal_timmar_per_ar)
)
annual_results_b["average_cost_SEK_MWh"] = (
    annual_results_b["total_cost_SEK"] / annual_results_b["energy_MWh"]
)
annual_results_b["average_margin_SEK_MWh"] = (
    annual_results_b["contribution_SEK"] / annual_results_b["energy_MWh"]
)

# Skriv ut årsresultat
skriv_ut_resultat(
    annual_results_b,
    "SCENARIO B – mFRR-NEDREGLERING"
)

# Redovisa marknadsintäkterna separat.
print("\n========== mFRR-RESULTAT ==========")
for ar, rad in annual_results_b.iterrows():
    print(f"\nÅr {ar}")
    print(f"CM-intäkt: {rad['CM_revenue_MSEK']:,.2f} MSEK")
    print(f"EAM-kassaflöde: {rad['EAM_cashflow_MSEK']:,.2f} MSEK")
    print(f"Spotintäkt: {rad['spot_revenue_MSEK']:,.2f} MSEK")

    df_ar = df_b[df_b["year"] == ar]
    print("Antagna CM-bud:", int(df_ar["CM_antaget"].sum()))
    print("Aktiverade timmar:", int((df_ar["aktiverad_nedreglering_MWh"] > 0).sum()))
    print(
        "Aktiverad nedregleringsenergi:",
        f"{df_ar['aktiverad_nedreglering_MWh'].sum():,.2f} MWh"
    )
    print(
        "Genomsnittlig produktion:",
        f"{df_ar['production_MW'].mean():,.2f} MW"
    )

print("\nOBS: Kontrollera eventuell lucka vid vintertidsomställningen.")
print("Timmar utan EAM-data lämnas utan mFRR-aktivering i simuleringen.")


#%% CELL 4 – JÄMFÖRELSE MELLAN SCENARIO A OCH B

# ------------------------------------------------------------
# 1. DEFINIERA VILKA RESULTAT SOM SKA JÄMFÖRAS
# ------------------------------------------------------------

jamforelse_kolumner = {
    "Producerad energi (MWh)": "energy_MWh",
    "Genomsnittlig marginal (SEK/MWh)": "average_margin_SEK_MWh",
    "Marknadsintäkter inkl. CM/EAM (MSEK)": "revenue_MSEK",
    "CM-intäkt (MSEK)": "CM_revenue_MSEK",
    "EAM-kassaflöde (MSEK)": "EAM_cashflow_MSEK",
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
        resultat_a.get(kolumn, 0.0)
        for kolumn in jamforelse_kolumner.values()
    ]

    varden_b = [
        resultat_b.get(kolumn, 0.0)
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
            "Diff (%)": "{:+.2f} %".format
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
            "Diff (%)": "{:+.2f} %".format
        }
    )
)



#%% CELL 5 – PLOTTA ENERGIPRODUKTION FÖR SCENARIO A OCH B

import matplotlib.pyplot as plt
import matplotlib.dates as mdates

# ------------------------------------------------------------
# 1. VÄLJ DATA FÖR RESPEKTIVE SCENARIO
# ------------------------------------------------------------

df_plot_A = df_a.copy()
df_plot_B = df_b.copy()


# ------------------------------------------------------------
# 2. SKAPA ETT DIAGRAM FÖR VARJE ÅR
# ------------------------------------------------------------

for år in [2024, 2025]:

    # Filtrera respektive år
    data_A = df_plot_A[df_plot_A["year"] == år].copy()
    data_B = df_plot_B[df_plot_B["year"] == år].copy()

    # Sortera efter tid
    data_A = data_A.sort_values("time_start")
    data_B = data_B.sort_values("time_start")

    # Skapa figur
    fig, ax = plt.subplots(figsize=(16, 6))

    # Scenario A – konstant produktion
    ax.plot(
        data_A["time_start"],
        data_A["production_MW"],
        label="Scenario A – konstant produktion",
        linewidth=1.2
    )

    # Scenario B – mFRR-nedreglering
    ax.plot(
        data_B["time_start"],
        data_B["production_MW"],
        label="Scenario B – mFRR-nedreglering",
        linewidth=1.0,
        alpha=0.85
    )

    # Rubriker och axlar
    ax.set_title(
        f"Energiproduktion Forsmark 3 – {år}",
        fontsize=15
    )
    ax.set_xlabel("Datum")
    ax.set_ylabel("Produktion (MW)")

    # Visa månader på x-axeln
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))

    # Begränsa y-axeln för att tydliggöra nedregleringen
    ax.set_ylim(1150, 1210)

    # Rutnät och teckenförklaring
    ax.grid(True, alpha=0.3)
    ax.legend(loc="lower left")

    plt.tight_layout()
    plt.show()


#%% CELL 6 – SCENARIO C: mFRR MED BUDKURVOR (simulering.py)

# Scenario C är en separat modell (simulering.py + budkurvor.py) och jämförs
# inte rad för rad med A och B. Den använder Leos kostnadsantaganden från cell 1.
#
# Skillnader mot scenario B:
# - Bud i EAM till vår rörliga kostnad B: aktivering bara när nedpriset < B
#   (SvK aktiverar de högsta nedbuden först, vårt bud är ett gränspris).
# - CM: bud 0,1 EUR/MW/h mot kvartalsvisa budkurvor, vår volym påverkar priset.
# - Budvolym från rampen (T-5 -> T+5): 7,0/5,9 MW/min -> 59 MW (bas),
#   IAEA 2 %/min -> 240 MW (känslighet).
# - Termisk effekt: P_th = P_el / eta(t), eta varierar över året med kylvattnet.
#   Vi budar bara utrymmet över 90 % (bas) resp. 80 % (IAEA) termisk effekt.
# - F3:s faktiska drift (ENTSO-E), 14 dagars karens efter uppstart.
# - Period 2024-01-01 – nov 2026 (egen spotdata från ENTSO-E i cache/).
# Kräver mappen cache/ och filerna budkurvor.py, simulering.py.

import os
import sys

# Samma antagande som resten av filen: arbetskatalogen är projektmappen.
if os.getcwd() not in sys.path:
    sys.path.insert(0, os.getcwd())

import simulering as sim

# Leos kostnader från cell 1, omräknade till EUR med fast kurs sim.EUR_SEK (11 SEK/EUR).
# 2026 saknas i cell 1: då används 2025 års värden.
kostnad_c = sim.kostnad_fran_leo(
    usd_sek=USD_SEK,
    uran_usd_kgU=URAN_USD_kgU,
    konvertering_usd_kgU=KONVERTERING_USD_kgU,
    swu_usd=SWU_PRIS_USD,
    tillverkning_usd_kgU=TILLVERKNING_USD_kgU,
    avfall_sek_MWh=AVFALL_SEK_MWh,
    drift_usd_MWh=RÖRLIG_DRIFT_USD_MWh,
    natU_per_kgU=NATURLIGT_URAN_kg_per_kgU,
    swu_per_kgU=SWU_per_kgU,
    utbranning_GWd_tU=UTBRANNING_GWd_tU,
    eur_sek={2024: sim.EUR_SEK},
)

utfall_c = sim.kor(kost=kostnad_c, spara=False)
df_c_resultat = pd.DataFrame(utfall_c["resultat"])
df_c_perioder = pd.DataFrame(utfall_c["perioder"])    # basfallet, varje nedreglerad period
df_c_cm = pd.DataFrame(utfall_c["cm"])                # basfallet, varje CM-timme
df_c_da = pd.DataFrame(utfall_c["da"])                # basfallet, varje timme med day-ahead-minskning

print("\nCell 6 är färdig: Scenario C simulerat",
      f"({len(df_c_resultat)} rader, F3-data till {utfall_c['underlag'].slut} UTC).")


#%% CELL 7 – RESULTAT SCENARIO C

print("\n" + "=" * 65)
print("SCENARIO C – BAS: mFRR NED 59 MW (bud B, CM) + DAY-AHEAD-BUD VID B (EUR)")
print("=" * 65)

for ar, k in kostnad_c.items():
    print(f"{ar}: rörlig kostnad B = {k['bransle_eur_per_MWh_th']:.2f} EUR/MWh_th / eta"
          f" + avfall {k['avfall_eur_MWh']:.2f} + drift {k['drift_eur_MWh']:.2f} EUR/MWh_el"
          f"  (EUR/SEK {k['eur_sek']:.1f})")

bas_c = df_c_resultat[(df_c_resultat["rampfall"] == "bas") & (df_c_resultat["dagfore"] == "ja")
                      & (df_c_resultat["B_fall"] == "bas")].set_index("ar")

for ar, rad in bas_c.iterrows():
    print(f"\nÅR {ar}")
    print("-" * 45)
    print(f"mFRR-aktiveringar (perioder): {rad['aktiveringar']:,}")
    print(f"Nedreglerad energi mFRR: {rad['aktiverad_MWh_el']:,.0f} MWh el")
    print(f"Day-ahead: {rad['DA_timmar']:,} timmar på 80 %, {rad['DA_minskning_MWh_el']:,.0f} MWh el,"
          f" varav {rad['EAM_upp_MWh']:,.0f} MWh uppreglerat igen")
    print(f"Ej producerat netto: {rad['sparad_el_MWh_netto']:,.0f} MWh el"
          f" ({rad['andel_av_F3_produktion_%']:.2f} % av F3:s produktion)")
    print("\nSPARAT BRÄNSLE")
    print(f"Anrikat uran: {rad['sparat_anrikat_uran_kgU']:,.0f} kgU")
    print(f"Natururan: {rad['sparat_natururan_ton']:.2f} ton")
    print(f"Anrikningsarbete: {rad['sparat_SWU']:,.0f} SWU")
    print(f"Bränslekostnad: {rad['sparad_branslekostnad_EUR'] / 1e6:.2f} M€")
    print(f"Avfallsavgift: {rad['sparad_avfallsavgift_EUR'] / 1e6:.2f} M€")
    print(f"Rörlig drift: {rad['sparad_rorlig_drift_EUR'] / 1e6:.2f} M€")
    print("\nMARKNAD (M€)")
    print(f"CM ned: {rad['CM_intakt_EUR'] / 1e6:.2f}   EAM ned netto: {rad['EAM_netto_EUR'] / 1e6:.2f}"
          f" (utan |pris| > 1000: {rad['EAM_netto_exkl_extrempriser_EUR'] / 1e6:.2f})")
    print(f"Day-ahead sparat: {rad['DA_sparat_EUR'] / 1e6:.2f}   EAM upp netto: {rad['EAM_upp_netto_EUR'] / 1e6:.2f}")
    print(f"TOTALT: {rad['totalt_MEUR']:.2f} M€"
          f"  (utan extrempriser: {rad['totalt_exkl_extrempriser_EUR'] / 1e6:.2f} M€)")
    print(f"Möjligt extra med CM upp (känd spot, övre gräns): {rad['CM_upp_ovre_grans_EUR'] / 1e6:.2f} M€")

# Alla scenarier i en tabell (M€)
df_c_tabell = df_c_resultat.assign(
    GWh=lambda d: d["aktiverad_MWh_el"] / 1e3,
    EAM_ned=lambda d: d["EAM_netto_EUR"] / 1e6,
    CM_ned=lambda d: d["CM_intakt_EUR"] / 1e6,
    DA=lambda d: d["DA_sparat_EUR"] / 1e6,
    EAM_upp=lambda d: d["EAM_upp_netto_EUR"] / 1e6,
)[["rampfall", "V_MW", "B_fall", "ar", "GWh", "sparat_natururan_ton",
   "EAM_ned", "CM_ned", "DA", "EAM_upp", "totalt_MEUR"]]

print("\n" + "=" * 95)
print("SCENARIO C – ALLA FALL (M€)")
print("=" * 95)
print(df_c_tabell.to_string(index=False, float_format=lambda v: f"{v:.2f}"))
