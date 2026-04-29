"""
features.py
-----------
Converts raw user inputs into the exact 21-column feature vector
expected by final_xgb_model.pkl.

Feature columns (from feature_columns.pkl):
 0  state
 1  is_weekend
 2  is_holiday
 3  max_demand_met_day_mw_lag_1
 4  max_demand_met_day_mw_lag_7
 5  max_demand_met_day_mw_lag_14
 6  max_demand_met_day_mw_lag_30
 7  max_demand_met_day_mw_roll_mean_7
 8  max_demand_met_day_mw_roll_std_7
 9  max_demand_met_day_mw_roll_mean_14
10  max_demand_met_day_mw_roll_std_14
11  max_demand_met_day_mw_roll_mean_30
12  max_demand_met_day_mw_roll_std_30
13  temperature_mean
14  pressure_mean
15  rainfall_sum
16  wind_speed_max
17  month_sin
18  month_cos
19  day_sin
20  day_cos

Cyclical encoding formulas (verified against the training notebook):
    month_sin = sin(2π * month / 12)
    month_cos = cos(2π * month / 12)
    day_sin   = sin(2π * day   / 31)
    day_cos   = cos(2π * day   / 31)
"""

import logging
from datetime import date, timedelta

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Public entry-point
# ---------------------------------------------------------------------------

def build_feature_vector(
    user_input: dict,
    history: pd.DataFrame,
    feature_cols: list,
    label_encoder,
) -> pd.DataFrame:
    """
    Parameters
    ----------
    user_input : dict with keys
        state          – human-readable state name (str)
        prediction_date – datetime.date
        is_weekend     – int 0/1  (auto-derived if not supplied)
        is_holiday     – int 0/1
        temperature_mean  – float °C
        pressure_mean     – float hPa
        rainfall_sum      – float mm
        wind_speed_max    – float km/h
        (optional) manual lag values if history is thin

    history : pd.DataFrame [date, state, max_demand_met_day_mw]

    feature_cols : list – ordered feature names from feature_columns.pkl

    label_encoder : fitted sklearn LabelEncoder

    Returns
    -------
    pd.DataFrame with exactly one row and columns == feature_cols
    """

    pred_date: date = user_input["prediction_date"]
    state_name: str = user_input["state"]

    # ---- 1. Encode state ------------------------------------------------
    state_encoded = int(label_encoder.transform([state_name])[0])

    # ---- 2. Calendar flags ----------------------------------------------
    pd_date = pd.Timestamp(pred_date)

    # is_weekend: Saturday=5, Sunday=6
    is_weekend = int(pd_date.dayofweek in (5, 6))
    # Allow user override
    is_weekend = user_input.get("is_weekend", is_weekend)
    is_holiday = int(user_input.get("is_holiday", 0))

    # ---- 3. Cyclic features ---------------------------------------------
    month = pd_date.month
    day   = pd_date.day

    month_sin = np.sin(2 * np.pi * month / 12)
    month_cos = np.cos(2 * np.pi * month / 12)
    day_sin   = np.sin(2 * np.pi * day   / 31)
    day_cos   = np.cos(2 * np.pi * day   / 31)

    # ---- 4. Weather features --------------------------------------------
    temperature_mean = float(user_input.get("temperature_mean", 25.0))
    pressure_mean    = float(user_input.get("pressure_mean", 1010.0))
    rainfall_sum     = float(user_input.get("rainfall_sum", 0.0))
    wind_speed_max   = float(user_input.get("wind_speed_max", 10.0))

    # ---- 5. Lag & rolling features from history -------------------------
    lag_roll = _compute_lag_roll(state_name, pred_date, history, user_input)

    # ---- 6. Assemble in exact order of feature_cols ---------------------
    row = {
        "state":                            state_encoded,
        "is_weekend":                       is_weekend,
        "is_holiday":                       is_holiday,
        "max_demand_met_day_mw_lag_1":      lag_roll["lag_1"],
        "max_demand_met_day_mw_lag_7":      lag_roll["lag_7"],
        "max_demand_met_day_mw_lag_14":     lag_roll["lag_14"],
        "max_demand_met_day_mw_lag_30":     lag_roll["lag_30"],
        "max_demand_met_day_mw_roll_mean_7":  lag_roll["roll_mean_7"],
        "max_demand_met_day_mw_roll_std_7":   lag_roll["roll_std_7"],
        "max_demand_met_day_mw_roll_mean_14": lag_roll["roll_mean_14"],
        "max_demand_met_day_mw_roll_std_14":  lag_roll["roll_std_14"],
        "max_demand_met_day_mw_roll_mean_30": lag_roll["roll_mean_30"],
        "max_demand_met_day_mw_roll_std_30":  lag_roll["roll_std_30"],
        "temperature_mean":                 temperature_mean,
        "pressure_mean":                    pressure_mean,
        "rainfall_sum":                     rainfall_sum,
        "wind_speed_max":                   wind_speed_max,
        "month_sin":                        month_sin,
        "month_cos":                        month_cos,
        "day_sin":                          day_sin,
        "day_cos":                          day_cos,
    }

    df = pd.DataFrame([row])[feature_cols]
    return df


# ---------------------------------------------------------------------------
# Lag / rolling helper
# ---------------------------------------------------------------------------

def _compute_lag_roll(
    state_name: str,
    pred_date: date,
    history: pd.DataFrame,
    user_input: dict,
) -> dict:
    """
    Look up the required lag and rolling window statistics for the given
    state, relative to pred_date.

    The training notebook used:
        lag_k     = demand on (pred_date - k days)
        roll_mean = rolling mean of the k days *before* lag-1 day
                    (i.e. shifted-1 window of length k)
        roll_std  = same

    If historical data is missing for a particular lag, fall back to:
        1) user-supplied value in user_input (key: "lag_1" etc.)
        2) median demand of all available data for that state
        3) global median
    """

    # Filter history for this state
    state_hist = history[history["state"] == state_name].copy()
    state_hist = state_hist.sort_values("date").reset_index(drop=True)

    pred_ts = pd.Timestamp(pred_date)

    # Compute a fallback median once
    fallback = (
        state_hist["max_demand_met_day_mw"].median()
        if not state_hist.empty
        else history["max_demand_met_day_mw"].median()
    )
    if pd.isna(fallback):
        fallback = 5000.0

    def _get_demand_on(target_date: pd.Timestamp) -> float:
        """Return demand on target_date; fallback if missing."""
        row = state_hist[state_hist["date"] == target_date]
        if not row.empty:
            return float(row.iloc[-1]["max_demand_met_day_mw"])
        return fallback

    def _get_window_before(end_date_exclusive: pd.Timestamp, n: int) -> pd.Series:
        """
        Return up to n daily demand values strictly before end_date_exclusive.
        These are the values in the window [end_date_exclusive - n days, end_date_exclusive).
        """
        mask = (state_hist["date"] < end_date_exclusive)
        recent = state_hist[mask].tail(n)["max_demand_met_day_mw"]
        return recent

    # Lag values: demand k days before prediction date
    lag_1_date  = pred_ts - pd.Timedelta(days=1)
    lag_7_date  = pred_ts - pd.Timedelta(days=7)
    lag_14_date = pred_ts - pd.Timedelta(days=14)
    lag_30_date = pred_ts - pd.Timedelta(days=30)

    lag_1  = user_input.get("lag_1",  _get_demand_on(lag_1_date))
    lag_7  = user_input.get("lag_7",  _get_demand_on(lag_7_date))
    lag_14 = user_input.get("lag_14", _get_demand_on(lag_14_date))
    lag_30 = user_input.get("lag_30", _get_demand_on(lag_30_date))

    # Rolling windows: computed over the window ending at lag_1_date (exclusive)
    # i.e. the k values just before the lag-1 day, consistent with training code
    # where rolling was applied on shifted (shift=1) series.
    window_7  = _get_window_before(lag_1_date, 7)
    window_14 = _get_window_before(lag_1_date, 14)
    window_30 = _get_window_before(lag_1_date, 30)

    def safe_mean(s):
        return float(s.mean()) if len(s) >= 1 else fallback

    def safe_std(s):
        return float(s.std()) if len(s) >= 2 else 0.0

    return {
        "lag_1":        lag_1,
        "lag_7":        lag_7,
        "lag_14":       lag_14,
        "lag_30":       lag_30,
        "roll_mean_7":  safe_mean(window_7),
        "roll_std_7":   safe_std(window_7),
        "roll_mean_14": safe_mean(window_14),
        "roll_std_14":  safe_std(window_14),
        "roll_mean_30": safe_mean(window_30),
        "roll_std_30":  safe_std(window_30),
    }
