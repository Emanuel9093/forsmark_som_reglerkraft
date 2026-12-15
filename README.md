# Load following med Forsmark 3

Kursprojekt i kärnkraftsteknik: Christopher Beckett, Emanuel Briceno och Leo Lindström.

**Frågan:** hur lönsamt hade det varit för Forsmark 3 (F3) att lastfölja under 2024–2026, dels
genom att sänka effekten till 80 % när spotpriset är under den rörliga kostnaden B, dels genom
att erbjuda mFRR (balanstjänst åt Svenska kraftnät)?

Presentationen finns i [`Load following with Forsmark 3.pdf`](Load%20following%20with%20Forsmark%203.pdf).

## Snabbstart

```
pip install -r requirements.txt
python plotta.py          # kör modellen och ritar alla figurer i presentationen (~5 min)
```

All indata ligger redan i `data/`, så ingen nedladdning eller API-nyckel behövs.

## Modellen

| Fil | Innehåll |
|---|---|
| [`simulering.py`](simulering.py) | Själva modellen. Spelar upp varje kvart 2024–nov 2026 med F3 i marknaden: day-ahead-bud vid B (80 % termiskt när timpriset är under B i minst 2 h), mFRR ned (kapacitet CM och energi EAM, 59 MW, golv 60 % termiskt) och EAM upp från 80 %-nivån. Kostnadsantagandena för B (bränsle, kärnavfallsavgift, rörlig drift) står i `KOSTNADSANTAGANDEN`. Skriver resultaten till `resultat/`. |
| [`budkurvor.py`](budkurvor.py) | Skattar övriga budgivares budkurvor per kvartal (CM ned, EAM ned och EAM upp) från Svenska kraftnäts data. Används för att räkna ut hur mycket F3:s bud flyttar priset. |
| [`plotta.py`](plotta.py) | Ritar figurerna. Docstringen listar varje figur och vilken slide den hör till. |

Basfallets resultat (M€): 6,3 (2024), 13,8 (2025) och 3,3 (2026, t.o.m. november).

## Mappar

| Mapp | Innehåll |
|---|---|
| `data/` | Indata: spotpris SE1–SE4 (ENTSO-E), mFRR CM och EAM (Svenska kraftnät, Mimer), F3:s timeffekt 2018–2026 (ENTSO-E) och F3:s UMM-meddelanden (Nord Pool). |
| `resultat/` | Modellens utdata som CSV: ett resultat per scenario och år, plus basfallets perioder. |
| `figurer/` | `bakgrund/` (F3 och elpriset), `modell/` (budkurvor, ramper, verkningsgrad) och `resultat/`. |
| `analys/` | Fristående analyser bakom presentationen: om F3 redan sänker vid låga priser, vilka svenska reaktorer som gör det, mFRR-marknadens storlek och en enkel xenon-/reaktivitetsmodell. |
| `nedladdning/` | Skripten som hämtade `data/` från ENTSO-E och Mimer. ENTSO-E kräver en API-nyckel i miljövariabeln `ENTSOE_API_KEY`. |

## Viktigaste antagandena

- F3 budar ensam, inte i Vattenfalls portfölj. Övriga budgivare lägger samma bud som historiskt.
- Ramp 7,0 MW/min ned och 5,9 MW/min upp (observerat för F3 2026), vilket ger 59 MW mFRR på 10 minuter.
- B ≈ 13,5 €/MWh (2024) och 14,1 €/MWh (2025–2026), 11 SEK/EUR.
- CM upp redovisas bara som en övre gräns, eftersom den köps innan day-ahead är klar.
