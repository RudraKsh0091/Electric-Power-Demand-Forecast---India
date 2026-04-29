# ⚡ PowerForecast India

A production-style Flask web application for **daily electricity demand forecasting across 32 Indian states**, powered by an XGBoost model trained on NLDC PSP data (2023–2026).

---

## Features

- **32 Indian states / UTs** supported via a state label encoder
- **Any date prediction** – near-future or far-future (2025, 2026, 2027 …)
- **Automatic weather fetching** via OpenWeatherMap API for dates within 5 days
- **Manual weather inputs** as fallback for all other dates
- **Automatic lag feature computation** from historical demand data (lag-1, lag-7, lag-14, lag-30, rolling means/stds)
- **Holiday detection** using the `holidays` library (Indian calendar)
- **Interactive demand history sparkline** per state (last 60 days)
- **Animated result card** with demand scale bar

---

## Project Structure

```
electricity_forecast/
├── app.py                          # Flask application entry-point
├── requirements.txt
├── .env.template                   # Copy to .env and fill in secrets
│
├── models/                         # Pre-trained model artifacts
│   ├── final_xgb_model.pkl
│   ├── feature_columns.pkl
│   └── state_label_encoder.pkl
│
├── data/                           # Historical demand data
│   ├── Final_featured_all_states_power_demand   # Primary (2023-01-31 → 2026-04-26)
│   ├── featured_all_states_power_demand.csv
│   └── psp_all_states_timeseries.csv
│
├── utils/
│   ├── __init__.py
│   ├── loader.py                   # One-time artifact + data loading
│   ├── features.py                 # Feature engineering pipeline
│   └── weather.py                  # OpenWeatherMap integration
│
├── templates/
│   └── index.html                  # Single-page Jinja2 template
│
└── static/
    ├── css/style.css
    └── js/app.js
```

---

## Quickstart

### 1. Clone / place project files

```bash
cd electricity_forecast
```

### 2. Create a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment

```bash
cp .env.template .env
# Edit .env:
#   SECRET_KEY=<something-random>
#   OPENWEATHER_API_KEY=<your-key>  (optional)
```

### 5. Verify model files are in place

Ensure these files exist:
```
models/final_xgb_model.pkl
models/feature_columns.pkl
models/state_label_encoder.pkl
data/Final_featured_all_states_power_demand   (or the .csv variant)
```

### 6. Run the app

```bash
python app.py
```

Open your browser at **http://localhost:5000**

---

## Production Deployment (Gunicorn)

```bash
gunicorn -w 2 -b 0.0.0.0:8000 app:app
```

> Use `w 2` (2 workers) since the models are loaded once at import time and must be shared; avoid worker counts that exceed available RAM.

---

## How the Feature Engineering Works

The model was trained on **21 features** in this exact order:

| # | Feature | Source |
|---|---------|--------|
| 0 | `state` | Label-encoded from `state_label_encoder.pkl` |
| 1 | `is_weekend` | Derived from `prediction_date.dayofweek` |
| 2 | `is_holiday` | User input (checked against Indian holidays) |
| 3–6 | `lag_1/7/14/30` | Looked up from `Final_featured_all_states_power_demand` |
| 7–12 | `roll_mean/std 7/14/30` | Rolling stats on window before lag-1 date |
| 13 | `temperature_mean` | User input (or auto-fetched from OWM) |
| 14 | `pressure_mean` | User input / OWM |
| 15 | `rainfall_sum` | User input / OWM |
| 16 | `wind_speed_max` | User input / OWM |
| 17–20 | `month_sin/cos`, `day_sin/cos` | `sin/cos(2π × month/12)`, `sin/cos(2π × day/31)` |

### Lag fallback strategy

1. Look up `history[state][pred_date - k days]` from the historical dataset
2. If that specific date is missing → use state-level median demand
3. If state has no history at all → use global median

### Weather strategy

| Date window | Behaviour |
|-------------|-----------|
| Within 5 days of today | Auto-fetched from OWM free-tier forecast API |
| Beyond 5 days | Manual user inputs used as-is |
| No OWM key configured | Always use manual inputs |

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Main forecast UI |
| `POST` | `/predict` | JSON prediction endpoint |
| `GET` | `/api/states` | List all supported states |
| `GET` | `/api/history/<state>` | Last 60-day demand history |

### POST /predict – Example

```json
// Request
{
  "state":            "Delhi",
  "prediction_date":  "2026-06-15",
  "is_holiday":       0,
  "temperature_mean": 40.0,
  "pressure_mean":    1002.0,
  "rainfall_sum":     0.0,
  "wind_speed_max":   18.0
}

// Response
{
  "prediction_mw": 6847.34,
  "prediction_gw": 6.847,
  "state":         "Delhi",
  "date":          "2026-06-15",
  "weather_auto":  false,
  "data_source":   "manual"
}
```

---

## Notes & Assumptions

- The model does **not** use hourly features. It predicts **daily peak demand** (MW), consistent with the NLDC PSP data format.
- `wind_speed_max` in the training data was in **km/h**. The OWM API returns m/s, which is converted automatically.
- Rolling window statistics use the window of days **strictly before** the lag-1 date (i.e. `[pred_date − 2 − window, pred_date − 2]`), exactly replicating the `shift(1).rolling(k)` logic in the training notebook.
- The `featured_all_states_power_demand.csv` data extends to **2026-04-26**, so lag lookups for near-future 2026 dates will be well-populated.
