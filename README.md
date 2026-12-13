# AgriSmart — AI and IoT Based Smart Irrigation System

A responsive Flask dashboard prototype for smart irrigation. It includes a SQLite-backed sensor simulator, configurable crop moisture profiles, automatic/manual pump controls, zone management, water-use history, simulated sensor and flow fault alerts, solar metrics, and optional OpenWeather conditions and rainfall forecasts.

> **Simulation notice:** This project does not connect to physical sensors or a pump. All soil, tank, flow, pump, energy, and sample-history values are simulated and labeled as demo data in the dashboard. Do not connect this prototype to real farm equipment without adding validated hardware interfaces and safety controls.

## Run in VS Code

1. Install Python 3.10 or later.
2. Open this folder in VS Code and open a terminal.
3. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install the dependency:

   ```powershell
   python -m pip install -r requirements.txt
   ```

5. Start the server:

   ```powershell
   python app.py
   ```

6. Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

SQLite initializes automatically in `instance/agrismart.db` with demonstration history. The database is local to this project and can be removed to reset the demo.

## Deploy on Render

The repository includes a Render Blueprint in `render.yaml`. Open the [Render deployment page](https://render.com/deploy?repo=https://github.com/Karthika-08048/AgriSmart), sign in, connect the GitHub repository, and deploy the `agrismart` web service. Render installs `requirements.txt`, runs Flask with Gunicorn, and checks `/healthz`.

The included free web service uses an ephemeral filesystem, so SQLite settings and readings can reset when the service restarts or redeploys. Use a paid persistent disk or move the database to a managed PostgreSQL service if deployed data must survive restarts. Add `OPENWEATHER_API_KEY` in the Render service's environment settings to enable live weather; otherwise the dashboard labels its fallback as a demo forecast.

## Optional OpenWeather data

Without an API key the app clearly labels its fallback conditions as a **Demo forecast**. To use OpenWeather current conditions, provide an API key and optional city before starting Flask:

```powershell
$env:OPENWEATHER_API_KEY = "your_api_key"
$env:AGRISMART_CITY = "Coimbatore"
python app.py
```

The app avoids automatic watering when the weather response indicates rainfall. If the weather service is unavailable, the demo forecast is used instead.

## Using the demo

- **Auto / Manual:** Automatic mode starts the simulated pump when an enabled zone is below that crop's minimum and rain is not expected. Manual mode enables the pump switch.
- **Zones:** Use each zone switch to include or exclude it from automatic irrigation. “View all” lets you change an enabled zone's crop profile.
- **Crop profiles:** Rice, Tomato, Cotton, Wheat, Sugarcane, and Groundnut each have editable minimum and target moisture levels in Crop moisture profiles. Values are saved in SQLite.
- **Fault demonstrations:** Use the sensor-health and flow-sensor buttons to simulate a disconnected sensor, out-of-range reading, or abnormal flow, then observe the alerts. These controls do not connect to hardware.
- **Water usage:** Chart data and settings are stored in SQLite. The dashboard refreshes simulated conditions every 12 seconds.
- **Alerts:** Low-moisture, rainfall, tank, wet-soil, and pump-status conditions appear in Recent alerts.

## Project layout

```text
app.py                 Flask routes, simulation, weather, and SQLite persistence
templates/index.html   Dashboard markup
static/style.css       Responsive dashboard styling
static/app.js          Dashboard rendering, charts, and interactive controls
instance/agrismart.db  Created automatically at runtime
```
