# Load following with Forsmark 3

Nuclear engineering course project by Christopher Beckett, Emanuel Briceno and Leo Lindström.
An independent student analysis based on public market data, not made with or for Vattenfall.

**The question:** how profitable would it have been for Forsmark 3 (F3) to load-follow in
2024–2026, by lowering its output to 80 % when the spot price is below the variable cost B, and by
offering mFRR (a balancing service for Svenska kraftnät, the Swedish TSO)?

The presentation is in [`Load following with Forsmark 3.pdf`](Load%20following%20with%20Forsmark%203.pdf).

![Value for Forsmark 3 compared with no regulation, base case](figurer/resultat/results_annual_base.png)

**Main result:** load following would have been worth 6.3 M€ (2024), 13.8 M€ (2025) and 3.3 M€ (2026, to November) compared with running at full power. Most of the value comes from mFRR down capacity (CM) and from cutting output to 80 % when the spot price is below the variable cost.

## Quick start

```
pip install -r requirements.txt
python plotta.py          # runs the model and draws every figure in the presentation (~5 min)
```

All input data is already in `data/`, so no download or API key is needed.

## The model

The code and its comments are in Swedish; all figures are in English.

| File | Contents |
|---|---|
| [`simulering.py`](simulering.py) | The model itself. Replays every quarter-hour from 2024 to Nov 2026 with F3 in the market: a day-ahead bid at B (80 % thermal power when the hourly price is below B for at least 2 h), mFRR down (capacity market CM and energy activation market EAM, 59 MW, floor 60 % thermal) and EAM up from the 80 % level. The cost assumptions behind B (fuel, nuclear waste fee, variable O&M) are in `KOSTNADSANTAGANDEN`. Writes the results to `resultat/`. |
| [`budkurvor.py`](budkurvor.py) | Estimates the other bidders' bid curves per quarter (CM down, EAM down and EAM up) from Svenska kraftnät data. Used to work out how much F3's bids move the price. |
| [`plotta.py`](plotta.py) | Draws the figures. Its docstring lists every figure and the slide it belongs to. |

Base case results (M€): 6.3 (2024), 13.8 (2025) and 3.3 (2026, to November).

## Folders

| Folder | Contents |
|---|---|
| `data/` | Input data: spot prices SE1–SE4 (ENTSO-E), mFRR CM and EAM (Svenska kraftnät, Mimer), F3's hourly output 2018–2026 (ENTSO-E) and F3's UMM messages (Nord Pool). |
| `resultat/` | Model output as CSV: one result per scenario and year, plus the base case periods. |
| `figurer/` | `bakgrund/` (background: F3 and the electricity price), `modell/` (model: bid curves, ramps, efficiency) and `resultat/` (results). |
| `analys/` | Stand-alone analyses behind the presentation: whether F3 already lowers its output at low prices, which Swedish reactors do so, the size of the mFRR market, and a simple xenon/reactivity model. |
| `nedladdning/` | The scripts that downloaded `data/` from ENTSO-E and Mimer. ENTSO-E needs an API key in the environment variable `ENTSOE_API_KEY`. |

## Key assumptions

- F3 bids on its own, not in Vattenfall's portfolio. Other bidders place the same bids as they did historically.
- Ramp 7.0 MW/min down and 5.9 MW/min up (observed for F3 in 2026), which gives 59 MW of mFRR within 10 minutes.
- B ≈ 13.5 €/MWh (2024) and 14.1 €/MWh (2025–2026), at 11 SEK/EUR.
- CM up is reported only as an upper bound, since it is bought before the day-ahead market clears.
