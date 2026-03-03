# resell_market_analyzer

CLI tool to estimate second-hand resale potential from sold listing data.

## Features
- Parses a product URL or free-text product name into searchable keywords.
- Pulls sold listings from the Apify eBay sold-listings actor (when `APIFY_TOKEN` is set).
- Supports CSV import fallback for offline/backup sold data.
- Computes:
  - average sold price
  - median sold price
  - sell-through rate
  - volatility
- Estimates expected profit after fees + shipping.
- Produces a weighted 1-10 resell score and recommendation (`BUY`, `MAYBE`, `AVOID`).

## Install
```bash
python -m venv .venv
source .venv/bin/activate
```

## Usage
```bash
python resell_analyzer.py "https://www.ebay.com/itm/Nike-Air-Jordan-1-Retro-High-OG-Size-10" 70 --max-results 25 --active-count 20
```

Optional CSV fallback:
```bash
python resell_analyzer.py "Nike Air Jordan 1 Retro High OG" 70 --csv-fallback sold_data.csv --active-count 20
```

CSV columns:
- `title`
- `sold_price`
- `shipping_price` (optional)

## Environment
Set your Apify token to enable live sold listing calls:
```bash
export APIFY_TOKEN="your_token_here"
```

## Test
```bash
python -m unittest discover -s tests
```
