import json
import os
import random
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from flask import Flask, jsonify, render_template, request


app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
DATABASE = Path(app.instance_path) / "agrismart.db"
CROPS = {
    "Rice": {"min": 55, "target": 72},
    "Tomato": {"min": 45, "target": 62},
    "Cotton": {"min": 35, "target": 52},
    "Wheat": {"min": 40, "target": 58},
    "Sugarcane": {"min": 50, "target": 68},
    "Groundnut": {"min": 35, "target": 50},
}
ZONES = [
    {"id": "north", "name": "North Field", "crop": "Rice", "moisture": 48, "enabled": True, "sensor_connected": True, "sensor_abnormal": False},
    {"id": "east", "name": "East Orchard", "crop": "Tomato", "moisture": 64, "enabled": True, "sensor_connected": True, "sensor_abnormal": False},
    {"id": "south", "name": "South Plot", "crop": "Cotton", "moisture": 39, "enabled": True, "sensor_connected": True, "sensor_abnormal": False},
]
WEATHER_CACHE = {"fetched_at": 0.0, "data": None}


@contextmanager
def connect_db():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initial_state():
    return {
        "mode": "auto",
        "pump_on": False,
        "crop": "Rice",
        "tank": 78,
        "water_today": 1240,
        "solar_power": 2.4,
        "energy_today": 3.8,
        "zones": ZONES,
        "crop_profiles": CROPS,
        "leak_simulated": False,
        "flow_lpm": 0,
        "last_pump_change": datetime.now(timezone.utc).isoformat(),
    }


def init_db():
    with connect_db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute(
            """CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recorded_at TEXT NOT NULL,
                water_liters REAL NOT NULL,
                pump_on INTEGER NOT NULL,
                zones_json TEXT NOT NULL
            )"""
        )
        if db.execute("SELECT 1 FROM settings WHERE key = 'state'").fetchone() is None:
            db.execute(
                "INSERT INTO settings (key, value) VALUES ('state', ?)",
                (json.dumps(initial_state()),),
            )
        if db.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 0:
            state = initial_state()
            now = datetime.now(timezone.utc)
            # Seed 30 days of hourly sample usage so charts work on first launch.
            for hours_ago in range(719, -1, -1):
                volume = round(random.uniform(30, 75), 1)
                db.execute(
                    "INSERT INTO readings (recorded_at, water_liters, pump_on, zones_json) VALUES (?, ?, ?, ?)",
                    (
                        (now - timedelta(hours=hours_ago)).isoformat(),
                        volume,
                        int(volume > 0),
                        json.dumps(state["zones"]),
                    ),
                )


def load_state(db):
    row = db.execute("SELECT value FROM settings WHERE key = 'state'").fetchone()
    state = json.loads(row["value"])
    state.setdefault("crop_profiles", json.loads(json.dumps(CROPS)))
    state.setdefault("leak_simulated", False)
    state.setdefault("flow_lpm", 0)
    for zone in state["zones"]:
        zone.setdefault("sensor_connected", True)
        zone.setdefault("sensor_abnormal", False)
    return state


def save_state(db, state):
    db.execute("UPDATE settings SET value = ? WHERE key = 'state'", (json.dumps(state),))


def get_weather():
    if WEATHER_CACHE["data"] and time.monotonic() - WEATHER_CACHE["fetched_at"] < 600:
        return WEATHER_CACHE["data"]
    api_key = os.getenv("OPENWEATHER_API_KEY")
    city = os.getenv("AGRISMART_CITY", "Coimbatore")
    if api_key:
        query = urlencode({"q": city, "appid": api_key, "units": "metric"})
        try:
            with urlopen(
                f"https://api.openweathermap.org/data/2.5/weather?{query}", timeout=4
            ) as response:
                data = json.loads(response.read().decode("utf-8"))
            current = {
                "temperature": round(data["main"]["temp"]),
                "feels_like": round(data["main"]["feels_like"]),
                "humidity": data["main"]["humidity"],
                "condition": data["weather"][0]["description"].title(),
                "rain_expected": bool(data.get("rain", {}).get("1h", 0) >= 1),
                "rain_chance": 72 if data.get("rain", {}).get("1h", 0) >= 1 else 12,
                "city": city,
                "source": "OpenWeather",
            }
            forecast_query = urlencode({"q": city, "appid": api_key, "units": "metric"})
            with urlopen(
                f"https://api.openweathermap.org/data/2.5/forecast?{forecast_query}", timeout=4
            ) as response:
                forecast = json.loads(response.read().decode("utf-8"))
            periods = forecast.get("list", [])[:4]
            if periods:
                forecast_chance = round(max(period.get("pop", 0) for period in periods) * 100)
                current["rain_chance"] = forecast_chance
                current["rain_expected"] = current["rain_expected"] or forecast_chance >= 60
            WEATHER_CACHE["data"] = current
            WEATHER_CACHE["fetched_at"] = time.monotonic()
            return current
        except (URLError, TimeoutError, ValueError, KeyError):
            pass
    demo_weather = {
        "temperature": 28,
        "feels_like": 29,
        "humidity": 64,
        "condition": "Partly cloudy",
        "rain_expected": False,
        "rain_chance": 18,
        "city": city,
        "source": "Demo forecast",
    }
    WEATHER_CACHE["data"] = demo_weather
    WEATHER_CACHE["fetched_at"] = time.monotonic()
    return demo_weather


def make_alerts(state, weather):
    alerts = []
    profiles = state["crop_profiles"]
    for zone in state["zones"]:
        crop = profiles[zone["crop"]]
        if not zone["enabled"]:
            continue
        if not zone.get("sensor_connected", True):
            alerts.append(
                {"type": "warning", "title": f"{zone['name']} sensor disconnected", "detail": "Reconnect the simulated sensor to resume monitoring this zone."}
            )
            continue
        if zone.get("sensor_abnormal") or not 0 <= zone["moisture"] <= 100:
            alerts.append(
                {"type": "warning", "title": f"{zone['name']} sensor reading is abnormal", "detail": "The simulated sensor returned a value outside the expected 0–100% range."}
            )
            continue
        if zone["moisture"] < crop["min"]:
            alerts.append(
                {"type": "warning", "title": f"{zone['name']} needs water", "detail": f"Soil moisture is {zone['moisture']}%, below the {crop['min']}% {zone['crop']} threshold."}
            )
        elif zone["moisture"] > crop["target"] + 15:
            alerts.append(
                {"type": "info", "title": f"{zone['name']} is very wet", "detail": "Check drainage before the next irrigation cycle."}
            )
    if weather["rain_expected"] or weather["rain_chance"] >= 60:
        alerts.append(
            {"type": "info", "title": "Rain in the forecast", "detail": f"{weather['rain_chance']}% chance of rain. Automatic irrigation will be held if rainfall is likely."}
        )
    if state["tank"] < 20:
        alerts.append({"type": "warning", "title": "Water tank is running low", "detail": f"Tank level is {state['tank']}%. Refill soon to keep irrigation available."})
    if state["pump_on"]:
        alerts.append({"type": "success", "title": "Pump is running", "detail": "Water is being delivered to the selected irrigation zones."})
        if state["flow_lpm"] > 15:
            alerts.append({"type": "warning", "title": "Possible water leak detected", "detail": f"Flow sensor reads {state['flow_lpm']} L/min, above the expected operating range."})
    return alerts[:6]


def advance_simulation(state, weather):
    water_used = 0.0
    for zone in state["zones"]:
        if not zone["enabled"] or not zone.get("sensor_connected", True):
            continue
        if zone.get("sensor_abnormal"):
            zone["moisture"] = 110
            continue
        if state["pump_on"]:
            zone["moisture"] = min(95, zone["moisture"] + random.uniform(0.4, 1.2))
        else:
            zone["moisture"] = max(10, zone["moisture"] - random.uniform(0.03, 0.18))
        zone["moisture"] = round(zone["moisture"], 1)

    if state["mode"] == "auto":
        below_threshold = any(
            zone["enabled"]
            and zone.get("sensor_connected", True)
            and not zone.get("sensor_abnormal")
            and zone["moisture"] < state["crop_profiles"][zone["crop"]]["min"]
            for zone in state["zones"]
        )
        below_target = any(
            zone["enabled"]
            and zone.get("sensor_connected", True)
            and not zone.get("sensor_abnormal")
            and zone["moisture"] < state["crop_profiles"][zone["crop"]]["target"]
            for zone in state["zones"]
        )
        # Start below the crop minimum and keep watering until the target is reached.
        moisture_demand = below_target if state["pump_on"] else below_threshold
        should_run = moisture_demand and not weather["rain_expected"] and weather["rain_chance"] < 60 and state["tank"] > 10
        if should_run != state["pump_on"]:
            state["pump_on"] = should_run
            state["last_pump_change"] = datetime.now(timezone.utc).isoformat()

    if state["pump_on"]:
        state["flow_lpm"] = round(random.uniform(17, 20) if state["leak_simulated"] else random.uniform(8, 12), 1)
        water_used = random.uniform(0.4, 0.8)
        state["water_today"] = round(state["water_today"] + water_used, 1)
        state["tank"] = round(max(0, state["tank"] - water_used / 180), 1)
        state["energy_today"] = round(state["energy_today"] + 0.002, 2)
    else:
        state["flow_lpm"] = 0
    return water_used


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/healthz")
def health_check():
    return jsonify({"status": "ok"})


@app.get("/api/state")
def api_state():
    weather = get_weather()
    with connect_db() as db:
        state = load_state(db)
        water_used = advance_simulation(state, weather)
        save_state(db, state)
        db.execute(
            "INSERT INTO readings (recorded_at, water_liters, pump_on, zones_json) VALUES (?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), water_used, int(state["pump_on"]), json.dumps(state["zones"])),
        )
    connected_zones = [
        z for z in state["zones"] if z.get("sensor_connected", True) and not z.get("sensor_abnormal")
    ]
    moisture = round(sum(z["moisture"] for z in connected_zones) / len(connected_zones)) if connected_zones else 0
    sensors = [
        {
            "name": zone["name"],
            "status": "Disconnected" if not zone.get("sensor_connected", True) else "Abnormal" if zone.get("sensor_abnormal") else "Online",
            "reading": f"{zone['moisture']}%" if zone.get("sensor_connected", True) else "—",
        }
        for zone in state["zones"]
    ]
    return jsonify(
        {
            **state,
            "moisture": moisture,
            "temperature": weather["temperature"],
            "feels_like": weather["feels_like"],
            "humidity": weather["humidity"],
            "weather": weather,
            "alerts": make_alerts(state, weather),
            "sensors": sensors,
            "sensor_count": sum(1 for sensor in sensors if sensor["status"] == "Online"),
            "crop_profiles": state["crop_profiles"],
            "simulated": True,
            "system_status": "Running" if state["pump_on"] else "Monitoring",
        }
    )


@app.post("/api/control")
def api_control():
    data = request.get_json(silent=True) or {}
    with connect_db() as db:
        state = load_state(db)
        if "mode" in data:
            if data["mode"] not in ("auto", "manual"):
                return jsonify({"error": "Mode must be 'auto' or 'manual'."}), 400
            state["mode"] = data["mode"]
        if "pump_on" in data:
            if state["mode"] != "manual":
                return jsonify({"error": "Switch to manual mode before controlling the pump."}), 409
            if not isinstance(data["pump_on"], bool):
                return jsonify({"error": "pump_on must be a boolean."}), 400
            if data["pump_on"] and state["tank"] <= 0:
                return jsonify({"error": "The water tank is empty."}), 409
            state["pump_on"] = data["pump_on"]
            state["last_pump_change"] = datetime.now(timezone.utc).isoformat()
        if "crop" in data:
            if data["crop"] not in CROPS:
                return jsonify({"error": "Choose a supported crop."}), 400
            state["crop"] = data["crop"]
        if "profile" in data:
            profile = data["profile"]
            crop_name = data.get("crop_name")
            if crop_name not in state["crop_profiles"] or not isinstance(profile, dict):
                return jsonify({"error": "Choose a supported crop profile."}), 400
            minimum = profile.get("min")
            target = profile.get("target")
            if (
                not isinstance(minimum, int)
                or isinstance(minimum, bool)
                or not isinstance(target, int)
                or isinstance(target, bool)
                or not 0 <= minimum < target <= 100
            ):
                return jsonify({"error": "Moisture values must be whole percentages with minimum below target."}), 400
            state["crop_profiles"][crop_name] = {"min": minimum, "target": target}
        if "leak_simulated" in data:
            if not isinstance(data["leak_simulated"], bool):
                return jsonify({"error": "leak_simulated must be a boolean."}), 400
            state["leak_simulated"] = data["leak_simulated"]
        if "zone_id" in data and "enabled" in data:
            if not isinstance(data["enabled"], bool):
                return jsonify({"error": "enabled must be a boolean."}), 400
            zone = next((z for z in state["zones"] if z["id"] == data["zone_id"]), None)
            if zone is None:
                return jsonify({"error": "Irrigation zone not found."}), 404
            zone["enabled"] = data["enabled"]
        if "zone_id" in data and "crop" in data:
            if data["crop"] not in CROPS:
                return jsonify({"error": "Choose a supported crop."}), 400
            zone = next((z for z in state["zones"] if z["id"] == data["zone_id"]), None)
            if zone is None:
                return jsonify({"error": "Irrigation zone not found."}), 404
            zone["crop"] = data["crop"]
        if "zone_id" in data and "sensor_connected" in data:
            if not isinstance(data["sensor_connected"], bool):
                return jsonify({"error": "sensor_connected must be a boolean."}), 400
            zone = next((z for z in state["zones"] if z["id"] == data["zone_id"]), None)
            if zone is None:
                return jsonify({"error": "Irrigation zone not found."}), 404
            zone["sensor_connected"] = data["sensor_connected"]
            if data["sensor_connected"]:
                zone["sensor_abnormal"] = False
        if "zone_id" in data and "sensor_abnormal" in data:
            if not isinstance(data["sensor_abnormal"], bool):
                return jsonify({"error": "sensor_abnormal must be a boolean."}), 400
            zone = next((z for z in state["zones"] if z["id"] == data["zone_id"]), None)
            if zone is None:
                return jsonify({"error": "Irrigation zone not found."}), 404
            zone["sensor_abnormal"] = data["sensor_abnormal"]
            if not data["sensor_abnormal"] and zone.get("sensor_connected", True):
                zone["moisture"] = min(zone["moisture"], 95)
        save_state(db, state)
    return jsonify({"ok": True})


@app.get("/api/history")
def api_history():
    with connect_db() as db:
        month_ago = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        rows = db.execute(
            "SELECT recorded_at, water_liters FROM readings WHERE recorded_at >= ? ORDER BY recorded_at DESC",
            (month_ago,),
        ).fetchall()
    hourly = {}
    for row in reversed(rows):
        hour = row["recorded_at"][:13]
        hourly[hour] = hourly.get(hour, 0) + float(row["water_liters"])
    now_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    last_24 = [(now_hour - timedelta(hours=offset)).strftime("%Y-%m-%dT%H") for offset in range(23, -1, -1)]
    points = [(hour, hourly.get(hour, 0)) for hour in last_24]
    weekly = sum(float(row["water_liters"]) for row in rows if row["recorded_at"] >= week_ago)
    monthly = sum(float(row["water_liters"]) for row in rows)
    daily = {}
    for row in rows:
        day = row["recorded_at"][:10]
        if row["recorded_at"] >= week_ago:
            daily[day] = daily.get(day, 0) + float(row["water_liters"])
    last_7_days = [(now_hour.date() - timedelta(days=offset)).isoformat() for offset in range(6, -1, -1)]
    return jsonify(
        {
            "labels": [datetime.fromisoformat(k + ":00+00:00").astimezone().strftime("%H:%M") for k, _ in points],
            "values": [v for _, v in points],
            "weekly_labels": [datetime.fromisoformat(day).strftime("%a") for day in last_7_days],
            "weekly_values": [daily.get(day, 0) for day in last_7_days],
            "weekly": round(weekly, 1),
            "monthly": round(monthly, 1),
        }
    )


init_db()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1")
