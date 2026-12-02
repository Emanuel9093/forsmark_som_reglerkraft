#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Created on Tue Dec  1 10:32:39 2026

@author: leolindstrom
"""


import requests
import pandas as pd
from datetime import date, timedelta
import time

# Inställningar
AREA = "SE3"
START_DATE = date(2024, 1, 1)
END_DATE = date(2025, 12, 31)

all_data = []

# Hämta data dag för dag
current_date = START_DATE

while current_date <= END_DATE:

    year = current_date.year
    date_str = current_date.strftime("%m-%d")

    url = (
        f"https://www.elprisetjustnu.se/api/v1/prices/"
        f"{year}/{date_str}_{AREA}.json"
    )

    try:
        response = requests.get(url, timeout=15)

        if response.status_code == 200:
            data = response.json()

            if data:
                all_data.extend(data)
                print(f"Hämtat: {current_date}")

        else:
            print(f"Saknar data: {current_date}")

    except requests.RequestException as e:
        print(f"Fel vid {current_date}: {e}")

    current_date += timedelta(days=1)
    time.sleep(0.05)

# Skapa DataFrame
df = pd.DataFrame(all_data)

# Konvertera tidsstämplar
df["time_start"] = pd.to_datetime(df["time_start"])
df["time_end"] = pd.to_datetime(df["time_end"])

# Konvertera priser till SEK/MWh
df["price_SEK_MWh"] = df["SEK_per_kWh"] * 1000

# Sortera efter tid
df = df.sort_values("time_start")

# Ta bort eventuella dubbletter
df = df.drop_duplicates(subset="time_start")

# Spara som CSV
filename = "elpriser_SE3_2024_2025.csv"

df.to_csv(filename, index=False, sep=";", decimal=",")

# Sammanfattning
print("\n--- RESULTAT ---")
print(f"Antal datapunkter: {len(df)}")
print(f"Första datum: {df['time_start'].min()}")
print(f"Sista datum: {df['time_start'].max()}")
print(f"Medelpris: {df['price_SEK_MWh'].mean():.2f} SEK/MWh")
print(f"Negativa priser: {(df['price_SEK_MWh'] < 0).sum()}")
print(f"CSV sparad som: {filename}")
