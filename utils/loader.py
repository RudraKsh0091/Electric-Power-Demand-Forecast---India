"""
loader.py
---------
Handles one-time loading of the XGBoost model, feature columns,
state label encoder, and the historical demand dataset.

All objects are cached at module level so Flask only pays the I/O
cost once at startup, not on every request.
"""

import os
import pickle
import logging

import pandas as pd

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(BASE_DIR, "models")
DATA_DIR  = os.path.join(BASE_DIR, "data")

# ---------------------------------------------------------------------------
# Internal cache – populated by load_all() at app startup
# ---------------------------------------------------------------------------
_cache: dict = {}


def load_all() -> None:
    """Load every artifact needed by the app. Call once from app.py."""
    _cache["model"]          = _load_pickle("final_xgb_model.pkl")
    _cache["feature_cols"]   = _load_pickle("feature_columns.pkl")
    _cache["label_encoder"]  = _load_pickle("state_label_encoder.pkl")
    _cache["history"]        = _load_history()
    logger.info("All model artifacts and history loaded successfully.")


# ---------------------------------------------------------------------------
# Public accessors
# ---------------------------------------------------------------------------

def get_model():
    return _cache["model"]


def get_feature_cols() -> list:
    return _cache["feature_cols"]


def get_label_encoder():
    return _cache["label_encoder"]


def get_history() -> pd.DataFrame:
    """
    Returns the full per-state daily demand history DataFrame with columns:
        date (datetime), state (str), max_demand_met_day_mw (float)
    Sorted by [state, date].
    """
    return _cache["history"]


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------

def _load_pickle(filename: str):
    path = os.path.join(MODEL_DIR, filename)
    with open(path, "rb") as fh:
        obj = pickle.load(fh)
    logger.info("Loaded %s", filename)
    return obj


def _load_history() -> pd.DataFrame:
    """
    Load the richest historical dataset available.
    Priority: Final_featured_all_states_power_demand > featured_all_states_power_demand
    We only keep [date, state, max_demand_met_day_mw] for lag/rolling look-ups.
    """
    candidates = [
        os.path.join(DATA_DIR, "Final_featured_all_states_power_demand"),
        os.path.join(DATA_DIR, "featured_all_states_power_demand.csv"),
        os.path.join(DATA_DIR, "psp_all_states_timeseries.csv"),
    ]

    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            df = pd.read_csv(path, index_col=0, low_memory=False)

            # Normalise column names
            df.columns = df.columns.str.strip()

            # Detect the date column
            date_col = None
            for c in ["date", "report_date"]:
                if c in df.columns:
                    date_col = c
                    break

            if date_col is None or "state" not in df.columns or "max_demand_met_day_mw" not in df.columns:
                continue

            df = df[[date_col, "state", "max_demand_met_day_mw"]].copy()
            df.rename(columns={date_col: "date"}, inplace=True)
            df["date"] = pd.to_datetime(df["date"])
            df["max_demand_met_day_mw"] = pd.to_numeric(
                df["max_demand_met_day_mw"], errors="coerce"
            )
            df.dropna(subset=["max_demand_met_day_mw"], inplace=True)
            df.sort_values(["state", "date"], inplace=True)
            df.reset_index(drop=True, inplace=True)

            logger.info("History loaded from %s  (%d rows)", path, len(df))
            return df

        except Exception as exc:
            logger.warning("Could not load history from %s: %s", path, exc)
            continue

    # Fallback: empty frame
    logger.warning("No historical demand file found – lag features will be zero.")
    return pd.DataFrame(columns=["date", "state", "max_demand_met_day_mw"])
