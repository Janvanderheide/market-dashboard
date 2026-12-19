# Market Dashboard

A personal dashboard on GitHub Pages that shows:

- **Cheap or expensive?** A simple signal per asset (S&P 500, AEX, SpaceX, gold, Bitcoin), with the reasons behind it.
- **Bitcoin Fear & Greed** index with 1-year history, and the live Bitcoin price.
- **Market overview:** S&P 500, AEX and the VIX.
- **Charts** for SpaceX, gold, S&P 500 and AEX with their 200-day average.
- **Interest rates:** Fed funds rate, US 10-year yield, next Fed meeting, Dutch mortgage rates, ECB deposit rate, Dutch and euro 10-year bond yields.

## How it works

A GitHub Actions workflow (`.github/workflows/update.yml`) runs every 15 minutes. It runs
`scripts/fetch_data.py`, which downloads data from free sources (no API keys) and writes
`site/data.json`, then publishes the `site/` folder to GitHub Pages. The page reloads the data
every 5 minutes and fetches the live Bitcoin price from Coinbase every 30 seconds.

| Data | Source | Freshness |
| --- | --- | --- |
| Stocks, indices, gold, VIX, US 10y | CNBC | ~15 min delayed |
| Bitcoin history | Kraken | daily |
| Bitcoin Fear & Greed | alternative.me | once a day |
| Live Bitcoin price | Coinbase | every 30 s |
| Fed funds rate | New York Fed | daily |
| ECB rate, Dutch mortgage rates, bond yields | ECB data portal | daily / monthly |

If a source fails, the last published value is kept and marked as old data.

## How the signal works

Each asset gets points: below its 200-day average, far below its 1-year high, or oversold (RSI < 30)
count towards *cheap*; far above its 200-day average, at its 1-year high, or overbought (RSI > 70)
count towards *expensive*. For Bitcoin the Fear & Greed index also counts (fear = cheap, greed = expensive).
The rules are in `signal()` in `scripts/fetch_data.py`. It is a prompt to look closer, not financial advice.

## Notes

- GitHub pauses scheduled workflows in a repository with no activity for 60 days. Re-enable it
  under **Actions** if the data stops updating.
- Fed meeting dates are listed in `FOMC_DECISIONS` in `scripts/fetch_data.py`; add next year's dates when the Fed publishes them.
