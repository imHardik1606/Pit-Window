# Pit Window: Strategy Logic Explained

This document breaks down the complex math of our race strategy model into simple concepts and visuals.

---

## 1. How Tires Get Slower (Degradation)
Tires don't just stay the same; they wear out. We use a **"Cliff Model"** adjusted for fuel.
*   **Fuel Correction:** As the car burns fuel, it gets lighter and faster. We "add back" this time advantage based on **laps completed** so we can see the tire's true performance in isolation.
*   **Live Fitting:** After 5 laps, the model learns your actual wear rate. Once the "Cliff" is detected, it **freezes** that normal wear rate and calculates the new, extreme penalty separately.
*   **The Cliff:** If pace drops by >1.5s for 3 laps, the model triggers an **Adaptive Refit** (adjusted for the 2-lap detection delay).

```mermaid
graph TD
    A[Start: Fresh Tires] -->|Add Back Fuel Gains| B(Isolate Tire Wear)
    B -->|Laps 1-5| C[Use Static Assumptions]
    B -->|After Lap 5| D[Live Learning Phase]
    D -->|3-Lap Trend Detected| E{THE CLIFF}
    E -->|Refit Cliff Penalty| F[Freeze Wear Rate + Alert]
```

---

## 2. The Cost of a Pit Stop (Pit Loss)
A pit stop isn't just the 3 seconds the car is stopped. It's the whole "detour."

```mermaid
gannt
    title Pit Stop Time Breakdown
    dateFormat  X
    axisFormat  %s
    section Pit Entry
    Slowing down & Transit :0, 15
    section Stationary
    Changing Tires :15, 18
    section Pit Exit
    Out-lap (Cold Tires) :18, 25
```
*Total Pit Loss = Driving slow in the lane + The actual stop + The slow first lap back out.*

---

## 3. How the Model Decides
Every lap, the computer asks: *"If I pit now, vs. waiting 1, 2, or 3 laps, which one finishes the race fastest?"*

```mermaid
graph LR
    Start((Current Lap)) --> Q{Compare Total Time}
    Q --> Option1[Stay Out]
    Q --> Option2[Pit Now]
    Q --> Option3[Pit in 2 Laps]
    Q --> Option4[Pit in 3 Laps]
    
    Option1 -- Fast? --> Winner[Green Light]
    Option2 -- Fast? --> Winner
    Option3 -- Fast? --> Winner
    Option4 -- Fast? --> Winner
```
*If two options are almost identical (within 0.5s), we stay out to avoid the risk of a messy pit stop.*

---

## 4. No Cheating (The "Blindfold" Rule)
The model is like a driver—it only knows what has already happened. It cannot look at future data to make decisions.

```mermaid
sequenceDiagram
    participant Race as Live Race Data
    participant Model as Strategy Brain (Isolated)
    
    Note over Model: Only remembers past laps
    Race->>Model: "Lap 10 was 1:30.5"
    Note right of Model: Update tire age...
    Model->>Model: Calculate projections based on rules
    Model-->>Race: Suggestion: PIT NOW
    Note over Model: Cannot see Lap 11 until it happens!
```

---

## 5. Handling Bad Data
Sometimes sensors glitch. We distinguish between "Network Jitter" (reordered by the system) and "Logical Bad Data" (handled by the Brain):

| If this happens... | We do this... | Why? |
| :--- | :--- | :--- |
| **Missing Lap Time** | ❌ Reject | We can't guess safety-critical data. |
| **Duplicate Lap** | ❌ Reject | One lap can only happen once. |
| **Lap Gap (Missed Lap 5)**| ⏳ Pause | We mark data as `STALE`. Interpolated laps appear on **charts only** and never re-enter the "Strategy Brain." |
| **Negative Time** | 🛠️ Fix | We use the last "good" lap time instead. |
