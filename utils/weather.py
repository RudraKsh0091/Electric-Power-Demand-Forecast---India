"""
weather.py
----------
Fetches current or near-term weather data from the OpenWeatherMap API.

Limitations & design decisions
--------------------------------
* OpenWeatherMap's free tier supports a 5-day / 3-hour forecast.
  For dates beyond ~5 days from today, we cannot fetch real weather.
* For far-future dates (2025, 2026 …) the user MUST supply weather
  inputs manually. This module cleanly signals that to the caller.
* State → lat/lon mapping uses approximate centroid coordinates.
  Accuracy is sufficient for daily-average weather.
"""

import os
import logging
from datetime import date, timedelta

import requests

logger = logging.getLogger(__name__)

# Approximate centroid coordinates for each Indian state/UT
STATE_COORDS: dict[str, tuple[float, float]] = {
    "Andhra Pradesh":               (15.9129, 79.7400),
    "Arunachal Pradesh":            (28.2180, 94.7278),
    "Assam":                        (26.2006, 92.9376),
    "Bihar":                        (25.0961, 85.3131),
    "Chandigarh":                   (30.7333, 76.7794),
    "Chhattisgarh":                 (21.2787, 81.8661),
    "Delhi":                        (28.7041, 77.1025),
    "Goa":                          (15.2993, 74.1240),
    "Gujarat":                      (22.2587, 71.1924),
    "Haryana":                      (29.0588, 76.0856),
    "Himachal Pradesh":             (31.1048, 77.1734),
    "Jammu and Kashmir & Ladakh":   (33.7782, 76.5762),
    "Jharkhand":                    (23.6102, 85.2799),
    "Karnataka":                    (15.3173, 75.7139),
    "Kerala":                       (10.8505, 76.2711),
    "Madhya Pradesh":               (22.9734, 78.6569),
    "Maharashtra":                  (19.7515, 75.7139),
    "Manipur":                      (24.6637, 93.9063),
    "Meghalaya":                    (25.4670, 91.3662),
    "Mizoram":                      (23.1645, 92.9376),
    "Nagaland":                     (26.1584, 94.5624),
    "Odisha":                       (20.9517, 85.0985),
    "Puducherry":                   (11.9416, 79.8083),
    "Punjab":                       (31.1471, 75.3412),
    "Rajasthan":                    (27.0238, 74.2179),
    "Sikkim":                       (27.5330, 88.5122),
    "Tamil Nadu":                   (11.1271, 78.6569),
    "Telangana":                    (18.1124, 79.0193),
    "Tripura":                      (23.9408, 91.9882),
    "Uttar Pradesh":                (26.8467, 80.9462),
    "Uttarakhand":                  (30.0668, 79.0193),
    "West Bengal":                  (22.9868, 87.8550),
}

FORECAST_WINDOW_DAYS = 5   # OWM free-tier limit


def can_fetch_weather(prediction_date: date) -> bool:
    """Return True only if prediction_date is within the 5-day OWM window."""
    delta = (prediction_date - date.today()).days
    return 0 <= delta <= FORECAST_WINDOW_DAYS


def fetch_weather(state_name: str, prediction_date: date, api_key: str) -> dict | None:
    """
    Attempt to fetch daily weather averages from OWM for the given state
    and date.

    Returns a dict with keys:
        temperature_mean, pressure_mean, rainfall_sum, wind_speed_max
    or None on failure / out-of-range date.

    Wind speed is converted from m/s → km/h to match training data units.
    """
    if not api_key:
        logger.debug("No OWM API key configured.")
        return None

    if not can_fetch_weather(prediction_date):
        logger.debug("Date %s is outside OWM 5-day window.", prediction_date)
        return None

    coords = STATE_COORDS.get(state_name)
    if coords is None:
        logger.warning("No coords for state: %s", state_name)
        return None

    lat, lon = coords
    url = (
        f"https://api.openweathermap.org/data/2.5/forecast"
        f"?lat={lat}&lon={lon}&appid={api_key}&units=metric"
    )

    try:
        resp = requests.get(url, timeout=8)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logger.error("OWM request failed: %s", exc)
        return None

    # Filter the 3-hourly slots that fall on prediction_date
    target_str = prediction_date.strftime("%Y-%m-%d")
    slots = [
        item for item in data.get("list", [])
        if item["dt_txt"].startswith(target_str)
    ]

    if not slots:
        return None

    temps     = [s["main"]["temp"]     for s in slots]
    pressures = [s["main"]["pressure"] for s in slots]
    rains     = [s.get("rain", {}).get("3h", 0.0) for s in slots]
    winds     = [s["wind"]["speed"]    for s in slots]

    return {
        "temperature_mean": sum(temps)     / len(temps),
        "pressure_mean":    sum(pressures) / len(pressures),
        "rainfall_sum":     sum(rains),
        "wind_speed_max":   max(winds) * 3.6,   # m/s → km/h
    }
