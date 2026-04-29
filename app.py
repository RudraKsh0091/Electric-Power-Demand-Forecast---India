"""
app.py
------
Flask entry-point for the India Electricity Demand Forecasting app.

Routes
------
GET  /           – main prediction form
POST /predict    – JSON API endpoint; returns predicted demand
GET  /api/states – list of available states (for dynamic UI)
GET  /api/history/<state>  – last-30-day demand history for sparkline
"""

import logging
import os
import sys
from datetime import date, datetime

try:
    from dotenv import load_dotenv  #type:ignore
except ImportError:
    def load_dotenv():
        pass

from flask import Flask, jsonify, render_template, request

from utils.features import build_feature_vector
from utils.loader import get_feature_cols, get_history, get_label_encoder, get_model, load_all
from utils.weather import can_fetch_weather, fetch_weather

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s – %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-change-me")
OWM_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")

# Load all artifacts once at startup
with app.app_context():
    load_all()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    states = list(get_label_encoder().classes_)
    today  = date.today().isoformat()
    return render_template("index.html", states=states, today=today)


@app.route("/predict", methods=["POST"])
def predict():
    """
    Accept JSON body:
    {
        "state":            "Delhi",
        "prediction_date":  "2025-06-15",   // YYYY-MM-DD
        "is_holiday":       0,
        "temperature_mean": 38.0,
        "pressure_mean":    1005.0,
        "rainfall_sum":     0.0,
        "wind_speed_max":   20.0,
        // optional manual lags (used only when date is far-future)
        "lag_1": 5500, "lag_7": 5200, "lag_14": 5100, "lag_30": 4900
    }

    Returns:
    {
        "prediction_mw":  6234.5,
        "prediction_gw":  6.23,
        "state":          "Delhi",
        "date":           "2025-06-15",
        "weather_auto":   false,
        "data_source":    "manual"
    }
    """
    payload = request.get_json(force=True, silent=True)
    if not payload:
        return jsonify({"error": "Invalid JSON payload."}), 400

    # ---- Validate required fields ----------------------------------------
    required = ["state", "prediction_date"]
    for field in required:
        if field not in payload:
            return jsonify({"error": f"Missing required field: '{field}'"}), 400

    state_name = payload["state"]
    le = get_label_encoder()
    if state_name not in list(le.classes_):
        return jsonify({"error": f"Unknown state: '{state_name}'"}), 400

    try:
        pred_date = datetime.strptime(payload["prediction_date"], "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400

    # ---- Try auto-fetch weather for near-future dates --------------------
    weather_auto = False
    if OWM_API_KEY and can_fetch_weather(pred_date):
        weather = fetch_weather(state_name, pred_date, OWM_API_KEY)
        if weather:
            payload.update(weather)
            weather_auto = True
            logger.info("Weather auto-fetched for %s on %s", state_name, pred_date)

    # ---- Build user_input dict -------------------------------------------
    user_input = {
        "state":            state_name,
        "prediction_date":  pred_date,
        "is_holiday":       int(payload.get("is_holiday",       0)),
        "temperature_mean": float(payload.get("temperature_mean", 25.0)),
        "pressure_mean":    float(payload.get("pressure_mean",   1010.0)),
        "rainfall_sum":     float(payload.get("rainfall_sum",    0.0)),
        "wind_speed_max":   float(payload.get("wind_speed_max",  10.0)),
    }

    # Optional manual lag overrides
    for lag_key in ("lag_1", "lag_7", "lag_14", "lag_30"):
        if lag_key in payload:
            user_input[lag_key] = float(payload[lag_key])

    # ---- Build feature vector & predict ----------------------------------
    try:
        feature_df = build_feature_vector(
            user_input    = user_input,
            history       = get_history(),
            feature_cols  = get_feature_cols(),
            label_encoder = le,
        )
    except Exception as exc:
        logger.exception("Feature engineering failed")
        return jsonify({"error": f"Feature engineering error: {str(exc)}"}), 500

    try:
        prediction = float(get_model().predict(feature_df)[0])
    except Exception as exc:
        logger.exception("Model prediction failed")
        return jsonify({"error": f"Prediction error: {str(exc)}"}), 500

    return jsonify({
        "prediction_mw": round(prediction, 2),
        "prediction_gw": round(prediction / 1000, 3),
        "state":         state_name,
        "date":          pred_date.isoformat(),
        "weather_auto":  weather_auto,
        "data_source":   "auto" if weather_auto else "manual",
    })


@app.route("/api/states")
def api_states():
    """Return JSON list of valid state names."""
    return jsonify({"states": list(get_label_encoder().classes_)})


@app.route("/api/history/<path:state_name>")
def api_history(state_name: str):
    """
    Return the last 60 days of demand history for a state.
    Used by the frontend sparkline chart.
    """
    history = get_history()
    state_hist = (
        history[history["state"] == state_name]
        .tail(60)
        .copy()
    )
    if state_hist.empty:
        return jsonify({"dates": [], "values": []})

    return jsonify({
        "dates":  state_hist["date"].dt.strftime("%Y-%m-%d").tolist(),
        "values": state_hist["max_demand_met_day_mw"].round(1).tolist(),
    })


# ---------------------------------------------------------------------------
# Dev server
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_ENV") != "production"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
    
