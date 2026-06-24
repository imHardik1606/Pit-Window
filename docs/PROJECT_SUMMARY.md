# Pit Window Project Overview

This project is a race strategy simulation and modeling engine designed to predict the optimal time for a Formula 1 car to pit based on tire degradation and track data.

## 📂 File Directory

### 1. `STRATEGY_SPEC.md`
**The "Source of Truth" Document.** 
This is the technical specification that defines exactly how the math works. It covers:
*   **The Degradation Formula:** How we calculate tire wear while accounting for the "Tire Cliff."
*   **Fuel Correction:** How we isolate tire wear from the speed gained as fuel weight drops.
*   **Decision Rules:** The logic used to compare "Stay Out" vs "Pit Now" (including the 0.5s tie-breaker).
*   **Data Handling:** How we handle missing laps or corrupted data.

### 2. `STRATEGY_EXPLAINER.md`
**The Simplified Guide.**
A user-friendly version of the spec. It uses **Mermaid diagrams** and simple analogies (like the "Blindfold Rule") to explain the complex math to non-technical stakeholders or collaborators.

### 3. `ingest_replay.py`
**The Data Pipeline.**
This script handles the bridge between the real world and our model:
*   **Ingestion:** Uses the `FastF1` library to pull real historical lap data (lap times, tire compounds, safety cars).
*   **Caching:** Stores F1 data locally in `fastf1_cache/` to make subsequent runs instant.
*   **Replay Generator:** A "Chaos-enabled" generator that simulates live-arriving data. It can intentionally drop laps, duplicate records, or reorder events to test the model's robustness.

### 4. `strategy_model.py`
**The Brain (PitStrategyModel).**
The core Python implementation of the specification.
*   **`update()`:** The only way data enters the model. It ensures the model never "cheats" by looking at future laps.
*   **Live Fitting:** After 5 laps, it uses linear regression to calculate the *actual* wear rate of the tires on track.
*   **`recommend()`:** Projects the total race time for four different pit scenarios and suggests the fastest one.

### 5. `test_strategy.py`
**The Quality Guard.**
A suite of `pytest` scripts that verify the model's integrity.
*   Tests that the model actually responds to high vs low tire wear.
*   Ensures the "No-Lookahead" constraint is physically enforced (it raises an error if you try to see the future).
*   Checks that the system correctly identifies "Low Confidence" recommendations during the start of a tire's life.

### 6. `race_data_2023_6.json`
**The Sample Dataset.**
A flat JSON file containing every lap from the 2023 Monaco Grand Prix. This is used by the replay generator to simulate a race scenario without hitting external APIs every time.

---

## 🛠 Project Workflow
1.  **Pull Data:** Run `ingest_replay.py` to get a JSON file of a specific race.
2.  **Simulation:** Use the `replay()` generator to feed the model one lap at a time.
3.  **Strategy:** The `PitStrategyModel` calculates the best window based on those live laps.
4.  **Verification:** Run `pytest` to ensure any changes to the math didn't break the fundamental rules.
