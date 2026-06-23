# 🏎️ Pit Window: F1 Strategy Decision Engine

A real-time Formula 1 race strategy simulation and modeling engine designed to predict the optimal lap for a driver to pit. By combining tire degradation modeling, fuel correction curves, and a live web dashboard, Pit Window translates chaotic track telemetry into actionable pit-stop recommendations.

---

## 🎯 Project Purpose

During an F1 race, selecting the optimal lap to pit is critical. The decision requires balancing:
1. **Tire Wear:** Older tires degrade, increasing lap times and leading to a "tire cliff" where performance drops exponentially.
2. **Pit Stop Loss:** Pitting incurs a major time penalty (e.g., ~24.5s in Monaco).
3. **Fuel Burn:** Cars become faster as fuel weight decreases (~0.05s per lap).

This engine ingests live-updating lap data, strips out the noise (like fuel burn variations), dynamically calculates tire degradation trends using linear regression, and recommends the strategy that yields the lowest overall time over a 10-lap horizon.

---

## 📂 File Directory

*   **`service.py`**: The FastAPI backend server. Features CORS middleware support, WebSockets for live telemetry broadcasts, and endpoint logic (`/ingest`, `/state`, `/health`).
*   **`strategy_model.py`**: The core strategy engine containing the `PitStrategyModel`. Handles model updates, telemetry history, linear regression fitting for tire wear, and recommendations.
*   **`frontend/`**: A modern web dashboard built with Next.js and TypeScript. Renders live telemetry cards for each driver and flags low-confidence predictions.
*   **`chaos_harness.py`**: A simulator that tests the engine's resilience under network stress (e.g. packet drops, duplicate values, and out-of-order logs).
*   **`ingest_replay.py`**: Interacts with the `FastF1` library to pull historical telemetry data and exports it into a JSON replay format.
*   **`test_strategy.py`**: Unit tests verifying model accuracy, causality constraints, and low confidence triggers.
*   **`race_data_2023_6.json`**: Pre-downloaded lap telemetry of the 2023 Monaco GP for quick replay.

---

## 🚀 Getting Started

### Prerequisites
*   Python 3.8+
*   Node.js 18+

### Step 1: Install Python Backend Dependencies
Install FastAPI, Uvicorn, Pydantic, and FastF1:
```bash
pip install fastapi uvicorn pydantic fastf1 requests pytest
```

### Step 2: Start the Backend Service
Start the FastAPI server:
```bash
python service.py
```
The backend server runs on `http://localhost:8000`.

### Step 3: Set Up and Start the Frontend Dashboard
Navigate to the `frontend` folder, install npm packages, and run the Next.js development server:
```bash
cd frontend
npm install
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) in your web browser. You will see the **Live Connection** dashboard.

### Step 4: Stream Replay Telemetry
To simulate a live race and feed telemetry into the dashboard, run the chaos test harness in a new terminal:
```bash
python chaos_harness.py
```

---

## 📊 How the Math Works

The engine relies on three mathematical components defined in `STRATEGY_SPEC.md`:

1.  **Fuel Weight Adjustment:**
    $$\text{LapTime}_{\text{adjusted}} = \text{LapTime}_{\text{observed}} + (\text{Total Laps} - \text{Lap Number}) \times \text{Fuel Burn Rate}$$
2.  **Degradation Rate (Linear Regression):**
    After $5$ laps on a compound, the model fits a line over the adjusted lap times to determine the rate of tire decay per lap ($m$).
3.  **Total Projected Time ($T_{\text{scenario}}$):**
    Projects the cumulative lap time over the next $N$ laps (default $10$):
    $$T_{\text{scenario}} = \sum_{i=1}^{N} \text{ProjectedLapTime}_i + (\text{Pit Loss} \text{ if pitting})$$

The engine compares the projected totals for **Stay Out**, **Pit Now**, **Pit in 2 Laps**, and **Pit in 3 Laps**, choosing the lowest outcome (applying a $0.5$s tie-breaker margin to favor staying out).
