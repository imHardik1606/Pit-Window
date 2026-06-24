# Strategy Modeling Specification: Pit Window

This specification defines the strategy-modeling logic for the Pit Window application.

## 0. SYMBOL LEGEND

| Symbol | Definition |
| :--- | :--- |
| $T(a)$ | **Projected Lap Time**: The resulting time for a lap at tire age $a$. |
| $a$ | **Tire Age**: Number of laps completed on the current set of tires. |
| $BaseTime$ | **Core Pace**: The theoretical lap time on fresh tires (0 laps old). |
| $\delta$ (Delta) | **Change Rate**: The amount of time lost per lap ($initial$ = wear, $cliff$ = failure). |
| $Threshold$ | **The Cliff**: The lap age where tire performance drops non-linearly. |
| $T_{adj}$ | **Adjusted Time**: Lap time after removing the "masking" effect of fuel burn. |
| $T_{raw}$ | **Raw Time**: The actual stopwatch time recorded on the track. |
| $\sum T$ | **Cumulative Time**: The sum of all projected lap times over a specific window. |
| $N$ | **Lookahead Horizon**: The number of future laps evaluated by the model. |

---

## 1. DEGRADATION MODEL

The model uses a **Piecewise Linear** approach with mandatory **Fuel Correction**.

**Formula (Corrected Time):**
$T_{adj}(a) = T_{raw} + (\text{fuel\_burn\_rate} \cdot \text{laps\_completed\_since\_race\_start})$
*   $T_{adj}(a)$: Adjusted lap time (tire performance only).
*   $T_{raw}$: The actual stopwatch time.
*   $\text{fuel\_burn\_rate}$: Time gained per lap from weight loss.
*   $\text{laps\_completed\_since\_race\_start}$: Total laps run in the race so far.

*Explanation: As the car gets lighter, it gets faster. We add back the cumulative fuel time savings to isolate how much the tires have slowed down.*

**Degradation Formula:**
$T(a) = BaseTime + (\delta_{initial} \cdot a) + \max(0, \delta_{cliff} \cdot (a - Threshold))$
*   $T(a)$: Projected lap time based on tire age $a$.
*   $BaseTime$: Fastest possible time on fresh tires.
*   $\delta_{initial}$: Linear wear rate (time lost per lap).
*   $\delta_{cliff}$: Sharp time loss after reaching the cliff.
*   $Threshold$: The lap age where the cliff begins.

**Coefficient Strategy: Online Hybrid Fitting**
 
*   **Fallback (< 5 laps on compound):** Use the unverified ASSUMPTIONS listed below.
*   **Active (≥ 5 laps on compound):** Refit $\delta_{initial}$ and $BaseTime$ using a least-squares linear regression on $T_{adj}$, with **three categories of laps explicitly excluded**:
    1. **Early-stint laps (first 3 laps of each compound)** — the opening laps of any stint are dominated by track rubbering-in, not tyre wear. The track surface improves faster than tyre degradation degrades it, so these laps show a net lap-time improvement that has nothing to do with the compound. Including them causes the regression to fit a negative $\delta_{initial}$ ("tyres get faster as they age"), which is physically impossible and produces invalid projections throughout the stint.
    2. **Cliff anomaly laps** — the 3 consecutive laps that triggered the cliff refit characterise the cliff, not the linear wear rate. Including them would inflate $\delta_{initial}$ and then contaminate the cliff calculation downstream.
    3. **Neutralised laps (Safety Car / Virtual Safety Car)** — a SC or VSC lap time reflects track-condition noise, not tyre degradation. Including them pulls $BaseTime$ up and deflates $\delta_{initial}$, producing a falsely optimistic wear model for the remainder of the stint. A lap is classified as neutralised if its `track_status` field contains `'4'` (Safety Car) or `'6'` (Virtual Safety Car).
*   **Non-negativity constraint on $\delta_{initial}$:** After regression, if the fitted slope is negative, it is rejected and the assumption constant for that compound is used instead. A negative wear rate is not physically possible; a negative result means the exclusion set did not remove enough track-evolution noise from the regression window.
*   **Adaptive Cliff Refit:** If 3 consecutive laps show a >1.5s deviation from the fitted linear wear line ($BaseTime + \delta_{initial} \cdot a$), the model triggers a one-time refit:
    *   $Threshold$ is set to **(detection lap age) − 2**, which is the estimated **true cliff onset**. Because the trigger requires 3 consecutive anomaly laps, the detection point always lags the true onset by approximately 2 laps. Backdating by 2 gives the projection formula the best causal estimate of where the cliff actually started, without requiring lookahead. A 1-lap trigger would reduce this lag but would false-positive on ordinary lap-time noise (traffic, a slightly cold tyre, minor track-limits loss).
    *   $\delta_{cliff}$ is set to **max(assumption\_constant, (mean gradient of the 3 anomaly laps) − $\delta_{initial}$)**.
        *   The cliff-specific increment is *beyond* the already-fitted linear wear rate, not the raw observed slope. Using the raw gradient directly would double-count $\delta_{initial}$.
        *   **Non-negativity floor:** if the computed increment is negative (e.g., the 3-lap window captured a backing-off lap or a SC period rather than genuine cliff degradation), it is floored at the assumption constant. A negative $\delta_{cliff}$ would produce a "cliff makes tyres faster" artefact, which is physically impossible. Using the assumption constant rather than 0 is conservative: it keeps a small positive cliff penalty even when detection misfires, rather than silently zeroing it.
        *   *Remaining known limitation — upper bound:* there is no cap on $\delta_{cliff}$. When genuine graining or structural failure produces a very steep 3-lap gradient (observed: 7.4s/lap on real data), $\delta_{cliff}$ can reach values that make the 10-lap cumulative projection implausibly large (e.g., 127s/lap average). The direction of the recommendation (pit vs stay out) is still correct in these cases, but the absolute numbers are not interpretable. A configurable upper cap is a future improvement.
    *   The 3 triggering anomaly laps are immediately added to the exclusion set so they can never re-enter the regression on a subsequent call.
    *   Until triggered, the model uses the fixed assumption constants for $Threshold$ and $\delta_{cliff}$ below.
    *   The refit is one-time per stint: once triggered, $Threshold$ and $\delta_{cliff}$ do not continue to update from further laps in that stint. (Acceptable for MVP scope.)

**Assumptions (Fallbacks):**
* **SOFT**
    * $\delta_{initial}$: ASSUMPTION: 0.150s, unverified.
    * $\delta_{cliff}$: ASSUMPTION: 0.800s, unverified.
    * $Threshold$: ASSUMPTION: 8 laps, unverified.
* **MEDIUM**
    * $\delta_{initial}$: ASSUMPTION: 0.080s, unverified.
    * $\delta_{cliff}$: ASSUMPTION: 0.500s, unverified.
    * $Threshold$: ASSUMPTION: 15 laps, unverified.
* **HARD**
    * $\delta_{initial}$: ASSUMPTION: 0.030s, unverified.
    * $\delta_{cliff}$: ASSUMPTION: 0.300s, unverified.
    * $Threshold$: ASSUMPTION: 25 laps, unverified.

---

## 2. PIT LOSS MODEL

The total time cost of a pit stop is defined as:
$PitLossSeconds = T_{transit} + T_{stationary} + \Delta T_{out\_lap}$

* **$T_{transit}$**: The time spent traveling the pit lane at speed limit minus the time it would have taken to travel the equivalent distance on the main track at racing speed.
* **$T_{stationary}$**: The duration the wheels are stopped (service time).
* **$\Delta T_{out\_lap}$**: The pace delta of the out-lap (cold tires, exit merging) compared to a flying lap.

**Requirement:** All three components must be exposed as user-configurable inputs per track profile, as pit lane lengths and technical service times vary significantly across series and circuits.

---

## 3. DECISION RULE

The model evaluates four scenarios by projecting the cumulative time $(\sum T)$ over a lookahead horizon of $N$ laps. 

**Comparison Formulas:**
1. **stay_out**: $\sum_{i=1}^{N} T(age + i)$
2. **pit_now**: $PitLoss + \sum_{i=1}^{N} T(i)$
3. **pit_in_2**: $T(age + 1) + T(age + 2) + PitLoss + \sum_{i=1}^{N-2} T(i)$
4. **pit_in_3**: $T(age + 1) + T(age + 2) + T(age + 3) + PitLoss + \sum_{i=1}^{N-3} T(i)$

*Where:*
*   $\sum$: Sum of lap times over the window.
*   $N$: The projection horizon (number of future laps).
*   $T(i)$: Projected time for a tire of age $i$.
*   $PitLoss$: Total time cost of the pit stop (from Section 2).

**Tie-Breaking Rule:**
If the projected cumulative time of any two scenarios is within **$X$ seconds** (ASSUMPTION: 0.5s, unverified), the model will default to the scenario with the **lowest pit count** or, if counts are equal, the **latest pit lap** (e.g., "Stay Out" is preferred over "Pit Now"). This accounts for the inherent risk of incidents during pit entry/exit.

---

## 4. NO-LOOKAHEAD CONSTRAINT

To ensure the model never cheats by accessing future telemetry, the strategy engine will be implemented through an **Encapsulated Event-Push Architecture**:

* **State Isolation**: The `StrategyModel` object maintains an internal `History` buffer but has no reference to the `FullRaceData` array.
* **Update Mechanism**: The only way for the model to move forward in time is through a `.update(last_lap_data)` method call. 
* **Stateless Projection**: All "future" calculations must be derived strictly from the current state (Internal Age + Degradation Coefficients) using simulation, not by glancing at the next index in a CSV or API stream.

---

## 5. MALFORMED INPUT TAXONOMY

*Note: Network-level jitter and arrival-order reordering are handled by the Phase 3 Ingestion Layer. The Model Layer only identifies logical data corruption.*

| failure type | example | required handling |
| :--- | :--- | :--- |
| **Missing Field** | Lap object without `lap_time` | **Reject**: Discard lap; log error. |
| **Duplicate Lap** | Two entries for `Lap 14` | **Reject**: Keep first entry; flag for user. |
| **Out-of-order Data** | Lap 15 `race_time` < Lap 14 | **Log-and-skip**: Detects logical clock drift; ignore lap. |
| **Lap Number Gap** | Data for Lap 10, then Lap 12 | **Backfill-and-Recompute**: Treat Lap 11 as "unknown". `recommend()` returns `STALE` flag until Lap 12 arrives. Interpolated values update the UI history but are **never** re-passed to the live `update()` state engine. |
| **Non-Positive Lap Time** | `lap_time: -5.3` or `0` | **Default-fill**: Replace with `last_valid_lap`. |

---

## OPEN QUESTIONS (ITERATION 1)

1. **Traffic Factor**: Should $PitLoss$ include a "Traffic Penalty" buffer, or do we assume a "clear air" pit release?
2. **Horizon Length ($N$)**: Should the lookahead horizon $N$ be the remaining laps in the race, or a fixed window (e.g., 10 laps)?
3. **In-Lap Delta**: Total pit loss usually includes the "In-Lap" deceleration delta; should this be merged into $T_{transit}$ or listed separately?
