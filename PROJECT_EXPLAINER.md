# Pit Window — Project Explainer

> What this project is, how it works, what every file does,
> and how to present it on a resume.

---

## What is Pit Window?

**Pit Window** is a real-time F1 race strategy engine. It answers one question
every lap, automatically, using only data that has already happened:

> *"Should this driver pit now, in 2 laps, in 3 laps, or stay out — and by how much?"*

It is not a dashboard that shows telemetry. It is not a lap-time tracker.
It is a **decision-support system** that models tyre degradation, pit stop cost,
and fuel burn simultaneously, then compares four strategic scenarios every time a
new lap of data arrives.

It runs live (via a FastAPI backend + WebSocket push to a Next.js frontend) or
in replay mode against cached FastF1 data — so it works both during a race and
offline for analysis.

---

## The Core Problem It Solves

In real F1, strategy decisions are made by engineers watching hundreds of data
channels simultaneously. The critical question — *when does the tyre cliff
actually arrive?* — is hard because:

1. The car gets faster as fuel burns off, masking tyre degradation
2. Safety car laps corrupt the wear signal
3. The first few laps of a stint show track rubbering-in, not tyre wear
4. You cannot look at future laps to decide — you only know what has happened

Pit Window solves all four with a **piecewise linear degradation model** that
is fitted online (lap by lap), uses explicit exclusion sets to keep bad laps
out of the regression, and enforces a strict no-lookahead contract.

---

## How It Works — End to End

```
FastF1 / Live Timing Feed
        |
        | (lap object: lap_time, compound, tire_age, track_status)
        v
  [ingest_replay.py]          -- fetches + caches real race data as JSON
        |
        v
  [service.py]  FastAPI        -- /ingest POST endpoint
        |                         buffers + reorders laps (2s window)
        |                         one DriverState + PitStrategyModel per driver
        v
  [strategy_model.py]          -- the brain
        |
        |  update(lap)  -->  fuel correction
        |                    exclusion tagging (early laps, SC, cliff anomalies)
        |                    online linear regression (>= 5 clean laps)
        |                    cliff detection (3 consecutive 1.5s+ deviations)
        |                    adaptive refit (threshold, delta_cliff)
        |
        |  recommend(laps_remaining)  -->  4 scenarios projected over 10-lap horizon
        |                                  stay_out / pit_now / pit_in_2 / pit_in_3
        |                                  tie-breaker: prefer staying out within 0.5s
        v
  WebSocket broadcast --> [frontend/]  Next.js dashboard
```

---

## The Maths (Plain English)

### 1. Fuel Correction
Raw lap times get faster as the car burns fuel. To isolate tyre degradation:

```
T_adjusted = T_raw + (fuel_burn_rate x laps_completed_in_race)
```

You add back the time the car "saved" from being lighter, so what's left is
purely how much the tyre has slowed you down.

### 2. Tyre Degradation Model (Piecewise Linear)
```
T(age) = BaseTime + (d_initial x age) + max(0, d_cliff x (age - threshold))
```

- `BaseTime` — theoretical lap time on fresh tyres
- `d_initial` — time lost per lap from normal wear (e.g. 0.08s/lap on MEDIUM)
- `d_cliff` — extra penalty per lap *after* the cliff threshold
- `threshold` — the age at which the cliff begins

### 3. Online Regression
After 5 clean laps on a compound, the model fits `BaseTime` and `d_initial`
using least-squares regression on the adjusted lap times. Three lap categories
are always excluded from the regression window:

| Excluded | Why |
|---|---|
| First 3 laps of each stint | Track rubbering-in dominates — causes negative d_initial |
| Safety Car / VSC laps | Lap time reflects track conditions, not tyre wear |
| Cliff anomaly laps | These characterise the cliff, not the baseline wear rate |

Both `d_initial` and `d_cliff` have a **non-negativity floor** — if the fitted
value is negative (physically impossible), the assumption constant is used instead.

### 4. Decision Rule
Every lap, 4 cumulative times are compared over a 10-lap horizon:

```
stay_out  = sum of T(current_age + 1..10)
pit_now   = pit_loss + sum of T(1..10) on fresh tyres
pit_in_2  = T(age+1) + T(age+2) + pit_loss + sum of T(1..8) on fresh tyres
pit_in_3  = T(age+1) + T(age+2) + T(age+3) + pit_loss + sum of T(1..7) on fresh tyres
```

The scenario with the lowest cumulative time wins. If two scenarios are within
0.5s, the model prefers staying out (lower incident risk).

---

## Validation Results (Real Race Data)

The model was validated against two real races using FastF1 cached data:

| Race | Driver | Actual Pit Lap(s) | Model Recommendation | Result |
|---|---|---|---|---|
| Monaco 2023 | VER | Lap 55 | `pit_now` | MATCH |
| Barcelona 2026 | NOR | Laps 13, 35 | `pit_now`, `pit_now` | MATCH, MATCH |

Bugs found and fixed during validation:
- Negative `d_initial` from rubber-in effect (early lap exclusion added)
- Negative `d_cliff` from backing-off on final lap (assumption floor added)
- Both constraints now in the spec

---

## File-by-File Guide

### Core Logic

| File | What it does |
|---|---|
| `strategy_model.py` | **The entire strategy brain.** `PitStrategyModel` class: fuel correction, online regression, cliff detection, all 4 scenario projections, no-lookahead contract. This is the most technically interesting file. |
| `service.py` | **FastAPI backend.** `/ingest` POST receives lap events, buffers and reorders them (2s window), runs `strategy_model.update()` + `recommend()`, and broadcasts diffs over WebSocket to connected frontends. One `DriverState` object per driver. |
| `ingest_replay.py` | **Data fetcher + replay engine.** Uses FastF1 to pull any race session and export it as JSON. Also has a `replay()` generator that feeds records one by one with configurable chaos: drop rate, duplicate rate, reorder window, malformed data rate. |

### Specs and Documentation

| File | What it does |
|---|---|
| `STRATEGY_SPEC.md` | **The closed specification.** Defines every formula, every exclusion rule, every coefficient constraint with rationale. Every implemented behaviour is either specified or documented as a known limitation. |
| `STRATEGY_EXPLAINER.md` | Plain-English + Mermaid diagram walkthrough of the strategy logic for non-technical readers. |
| `DELTA_CLIFF_FIX.md` | Before/after writeup of the `d_cliff` non-negativity fix found during Barcelona 2026 validation. |
| `WORKFLOW.md` | Development workflow and phase breakdown. |

### Validation and Testing

| File | What it does |
|---|---|
| `validate_real_race.py` | **Monaco 2023 validation harness.** Feeds VER lap by lap, prints every lap's internal model state (BaseTime, d_init, d_cliff, exclusion counts, all 4 scenario times), runs sanity checks against expected lap time range. |
| `validate_barcelona_2026.py` | **Barcelona 2026 validation harness.** Same as above but for a 2-stop dry race. Tests compound switching, SC exclusion (7 laps), and cliff detection on HARD tyres. Accepts a driver argument: `python validate_barcelona_2026.py SAI` |
| `test_strategy.py` | **Pytest unit tests.** 3 tests: degradation slope changes the recommendation, lookahead constraint violation raises AssertionError, low-confidence flag triggers correctly. |
| `chaos_harness.py` | **Chaos / resilience testing.** Hammers the live service with malformed, duplicate, reordered, and dropped lap events at configurable rates. |

### Data

| File | What it does |
|---|---|
| `race_data_2023_6.json` | Monaco 2023 cached race data (all drivers, 78 laps) — used by `validate_real_race.py` |
| `race_data_2026_7.json` | Barcelona 2026 cached race data (all drivers, 66 laps) — used by `validate_barcelona_2026.py` |
| `fastf1_cache/` | FastF1's local HTTP cache — prevents re-downloading race data on every run |

### Frontend

| File/Dir | What it does |
|---|---|
| `frontend/` | **Next.js dashboard.** Connects to the WebSocket `/live` endpoint, displays real-time strategy recommendations per driver. |

### Logs

| File | What it does |
|---|---|
| `service.log` | Full request/response log from the FastAPI service |
| `chaos_*.log` | Output logs from chaos harness runs at 0%, 5%, 15%, 30% fault injection rates |

---

## How to Run It

### Offline validation (no server needed)
```bash
# Monaco 2023, Verstappen
python validate_real_race.py

# Barcelona 2026, any driver
python validate_barcelona_2026.py NOR
python validate_barcelona_2026.py SAI
python validate_barcelona_2026.py VER
```

### Fetch any race
```python
# Edit ingest_replay.py main block:
race_data = fetch_race_data(2026, 7)   # year, round number
export_json(race_data, "race_data_2026_7.json")
```

### Run the live service
```bash
python service.py
# POST to http://localhost:8000/ingest
# WebSocket at ws://localhost:8000/live
# State at http://localhost:8000/state
```

### Run unit tests
```bash
pytest test_strategy.py -v
```

---

## Resume: How to Present This Project

### One-line description
> Real-time F1 pit strategy engine — online tyre degradation model fitted lap-by-lap against FastF1 data, with a causal no-lookahead constraint, validated against Monaco 2023 and Barcelona 2026 with 100% recommendation match at actual pit laps.

### Bullet points for resume (pick 3-4)

- Built a **piecewise linear tyre degradation model** with online least-squares regression, adaptive cliff detection, and explicit exclusion of Safety Car and early-stint laps — validated against real FastF1 race data
- Designed a **causal event-push architecture** (FastAPI + WebSocket) where the strategy engine only receives data via a single `update()` call, enforcing a strict no-lookahead constraint by construction
- Found and fixed **3 model bugs** through real-race validation (negative `d_initial` from track rubber-in effect, negative `d_cliff` from end-of-race backing-off, cliff anomaly laps contaminating the regression) that were invisible in synthetic unit tests
- Implemented **fault-injection testing** at 5%, 15%, 30% chaos rates covering packet drops, duplicates, reordering, and malformed payloads — service maintained correct state under all conditions
- Validated recommendation accuracy on two real races: **100% match rate** at actual pit stops (VER Monaco 2023 Lap 55, NOR Barcelona 2026 Laps 13 + 35)

### Skills you can claim from this project

| Skill | Evidence in project |
|---|---|
| Statistical modelling / regression | `strategy_model.py` — online least-squares, exclusion sets, coefficient floors |
| Real-time systems / event-driven architecture | `service.py` — async FastAPI, WebSocket, per-driver state isolation |
| Data engineering | `ingest_replay.py` — FastF1 integration, chaos injection, JSON schema |
| Validation discipline | `validate_real_race.py`, `validate_barcelona_2026.py` — lap-by-lap harnesses against real data |
| Technical writing / spec design | `STRATEGY_SPEC.md` — fully closed specification with rationale for every decision |
| Python (numpy, pandas, FastAPI, pytest) | Used throughout |
| Next.js / TypeScript | `frontend/` |

### What makes it stand out on a resume

Most "F1 data projects" on GitHub are dashboards — they fetch data and display it.
This project makes **real-time decisions** using a model that was:

1. Designed against a written spec before a line of code was written
2. Run against actual race data and checked for physical plausibility
3. Debugged by finding real failure modes that synthetic tests missed (the rubber-in
   effect producing negative wear rates, the end-of-race backing-off producing negative
   cliff penalties)

That end-to-end loop — spec → build → validate against reality → fix → re-validate —
is what engineering teams actually do, and it is rare to see in portfolio projects.
