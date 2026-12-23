# Zippto Night Owl

Analysis of Zippto's midnight-to-4 AM launch, unit economics, and free-delivery experiment.

## Project contents

- `run_analysis.py`: cleans the supplied source files, runs the SQL answer queries, and writes analysis outputs.
- `analysis.ipynb`: walkthrough notebook for the reproducible analysis.
- `queries.sql`: answer queries used for questions 1–12.
- `dashboard.py` and `dashboard.css`: responsive Streamlit dashboard with Overview, Experiment, City & Orders, and Ask the Data tabs; animated launch-week charts and night-mode styling.
- `make_report.py`: builds the PDF report and video walkthrough script.
- `tests/`: focused data-cleaning and metric checks.
- `outputs/`: generated answer tables, quality audit, experiment results, forecast, and report.

## Run locally

Python 3.9 or newer is required.

```bash
python3 -m pip install -r requirements.txt
python3 download_dataset.py
python3 run_analysis.py --data-dir data
ZIPPTO_DATA_DIR=data python3 -m streamlit run dashboard.py
```

The source dataset is available from the link in the project brief. Keep the original CSVs unchanged. The analyzer accepts any directory containing the supplied CSV/JSON files. The deployed dashboard fetches the same public source archive if no local dataset directory is available.

The report is in `outputs/report.pdf`, the one-page memo is `outputs/cfo_memo.pdf`, and the video explanation script is `outputs/video_walkthrough_script.md` (Hinglish). The full answer table and each corresponding SQL query are in `outputs/answer_table.csv`.

## Method notes

- `legacy_pos` timestamps ending in `Z` are UTC and are converted to `Asia/Kolkata`; naive `app` timestamps are interpreted as IST.
- Order rows are canonicalized and deduplicated by `order_id`; test orders are excluded from business metrics.
- Refund transaction IDs carry the `-R` suffix. The suffix is removed to link each negative refund row to its delivered order.
- Night means local order time from 00:00 inclusive to 04:00 exclusive. Launch begins at 2026-09-28 00:00 IST.
- Full contribution margin includes rider cost by order hour, packaging, and all night-enabled store-night costs from launch through the final observed IST date, including zero-order store-nights.
- Goods contribution uses 22% of GMV after discounts and linked refunds, plus delivery fee; refunds reduce the goods contribution before variable costs.
- The experiment uses assigned customers as the analysis unit. Revenue AOV is order-weighted; confidence intervals use customer-level resampling where applicable.
- The demand forecast uses eight complete launch weeks and a linear trend. It is an exploratory planning estimate, not a causal or operational guarantee; the final observed launch week is partial.

## Public release checklist

The brief asks for a public GitHub repository, public report, and live dashboard URL. This folder contains the project source and generated report. Add the final repository and dashboard URLs here after publishing; hosting requires an authenticated GitHub/deployment account.
