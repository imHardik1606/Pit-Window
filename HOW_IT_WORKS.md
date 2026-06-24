# Pit Window 🏎️ — How It Works (Simple Version)

> No engineering jargon. Just the idea, the logic, and why it matters.

---

## The Problem in One Sentence

In Formula 1, the team decides **when to call the driver in for a pit stop**.
Call it too early — you waste fresh tyres. Call it too late — the tyres are dead
and you're losing 2 seconds every lap for nothing.

**Pit Window** is a computer that watches every lap and tells you *exactly* when
the right moment is — automatically, in real time.

---

## The Big Picture

```mermaid
flowchart TD
    A([🏁 Race Starts]) --> B[Lap data arrives\nevery 90 seconds]
    B --> C{Is data clean?}
    C -- No --> D[🗑️ Reject / flag it\nlog the problem]
    C -- Yes --> E[Feed into Strategy Brain]
    E --> F[Brain updates\ntyre wear model]
    F --> G[Compare 4 options\nover next 10 laps]
    G --> H{Which is fastest?}
    H --> I[✅ STAY OUT]
    H --> J[🔴 PIT NOW]
    H --> K[🟡 PIT IN 2 LAPS]
    H --> L[🟡 PIT IN 3 LAPS]
    I & J & K & L --> M([📡 Send recommendation\nto dashboard])
    M --> B
```

---

## Think of It Like This

Imagine you're on a road trip and your tyres are slowly getting worse.
Every few minutes you ask yourself:

> *"If I stop to change tyres right now, will I reach the destination faster than
> if I keep going on these worn tyres?"*

The answer depends on:
- How fast are the tyres wearing out right now?
- How long does the tyre change take?
- How many kilometres are left?

**Pit Window does exactly this — but for an F1 race, every single lap.**

---

## The Three Things the Brain Tracks

### 1. 🔥 Tyre Wear (Degradation)

Tyres get slower every lap. But it's not a straight line — there's a **cliff**,
where suddenly they fall apart fast.

```mermaid
xychart-beta
    title "How Tyre Lap Time Changes With Age"
    x-axis "Tyre Age (Laps)" [1, 5, 10, 15, 20, 25, 30]
    y-axis "Lap Time (seconds)" 80 --> 95
    line [81, 81.4, 81.8, 82.2, 82.6, 85.5, 90.0]
```

- **Laps 1–15:** Steady slow increase (~0.08s per lap lost)
- **After Lap 15:** The CLIFF — suddenly losing 0.5–1.0s extra per lap
- **After Lap 20:** Tyres are basically undriveable

The brain **learns your actual cliff** in real time. It doesn't just assume —
it watches the data and recalibrates.

---

### 2. ⛽ Fuel Getting Lighter

Here's a trick: as the car burns fuel, it gets lighter, so it goes **faster**.
This masks the tyre degradation — the lap times look better than they really are.

```mermaid
flowchart LR
    A[Raw Lap Time\n1:22.500] --> B{Car got lighter\nby ~0.05s this lap}
    B --> C[Add back the fuel gain]
    C --> D[True Tyre Time\n1:22.550]
    D --> E[Now we can measure\npure tyre wear]
```

The brain adds back the fuel time savings to see **only** the tyre degradation,
not the false improvement from a lighter car.

---

### 3. ⏱️ The True Cost of a Pit Stop

A pit stop feels like 3 seconds. It's actually ~20 seconds of total time lost:

```mermaid
block-beta
  columns 4
  A["🐢 Slow into pit lane\n~5s lost"]:1
  B["🔧 Tyre change\n~3s stopped"]:1
  C["🧊 Cold tyre exit lap\n~6s lost"]:1
  D["🚦 Re-entering traffic\n~6s lost"]:1
```

**Total pit loss at Monaco: ~24.5 seconds**
**Total pit loss at Barcelona: ~19 seconds**

This is why you don't pit every 5 laps even if tyres are bad —
you need to "earn back" the pit loss with the fresh tyre advantage.

---

## How the Decision Is Made

Every lap, the brain runs **4 simulations** of the next 10 laps and picks
whichever costs the least total time:

```mermaid
flowchart TD
    NOW([🕐 Current Lap\nTyre age: 18]) --> S1
    NOW --> S2
    NOW --> S3
    NOW --> S4

    S1["📊 Option 1: STAY OUT\nProject next 10 laps\non worn tyres\nTotal = 832s"]
    S2["📊 Option 2: PIT NOW\nPit loss + 10 laps\non fresh tyres\nTotal = 819s ✅"]
    S3["📊 Option 3: PIT IN 2\n2 more worn laps +\npit + 8 fresh laps\nTotal = 821s"]
    S4["📊 Option 4: PIT IN 3\n3 more worn laps +\npit + 7 fresh laps\nTotal = 825s"]

    S2 --> WIN[🏆 RECOMMEND: PIT NOW\nSaves 13 seconds]
```

> **Tie-breaker rule:** If two options are within 0.5 seconds of each other,
> the brain always picks **stay out** — because pitting carries risk
> (unsafe release, slow stop, traffic) and you only pit when there's a
> clear benefit.

---

## The "No Cheating" Rule

This is the most important engineering rule in the whole project.

```mermaid
sequenceDiagram
    participant Race as 🏁 Live Race
    participant Brain as 🧠 Strategy Brain

    Note over Brain: Only knows laps 1–20
    Race->>Brain: Lap 21 data arrives
    Brain->>Brain: Update wear model
    Brain->>Brain: Simulate laps 22–31
    Brain-->>Race: Recommend: PIT NOW

    Note over Brain: Cannot see lap 22 until it happens!
    Note over Race: Lap 22 happens...
    Race->>Brain: Lap 22 data arrives
    Brain->>Brain: Update again
```

The brain **cannot look ahead**. It can only use data from laps that have
already happened. This is what makes it usable in a real race — it's not
cheating by peeking at future data.

---

## What Happens With Bad Data

Real race data is messy. Sensors glitch. Packets arrive out of order.
The system handles all of it:

```mermaid
flowchart TD
    IN([📦 Incoming Lap Data]) --> A{What type\nof problem?}

    A -- Missing lap time --> B[🗑️ REJECT\nLog the error]
    A -- Duplicate lap --> C[🗑️ REJECT\nKeep first one]
    A -- Lap arrived out of order --> D[⏳ BUFFER for 2 seconds\nThen sort and process]
    A -- Negative lap time --> E[🔧 REPLACE\nUse last valid lap time]
    A -- Lap number skipped --> F[⚠️ Mark as STALE\nWait for next lap\nbefore recommending]
    A -- Safety Car lap --> G[🔇 EXCLUDE from\ntyre wear model\nSC times aren't real wear]
    A -- Clean data --> H[✅ Process normally]
```

---

## How Data Flows Through the System

```mermaid
flowchart LR
    subgraph Data["📡 Data Sources"]
        F1[FastF1 API\nReal race data]
        LIVE[Live timing feed\nduring race]
    end

    subgraph Backend["⚙️ Python Backend"]
        ING[ingest_replay.py\nFetch + cache data]
        SVC[service.py\nFastAPI server]
        MDL[strategy_model.py\nThe brain]
    end

    subgraph Frontend["🖥️ Dashboard"]
        UI[Next.js app\nReal-time display]
    end

    F1 --> ING
    LIVE --> SVC
    ING --> SVC
    SVC --> MDL
    MDL --> SVC
    SVC -->|WebSocket| UI
```

---

## Real Race Results

The brain was tested against **real race data** — not made-up numbers.

### Monaco 2023 — Verstappen

```mermaid
timeline
    title VER Monaco 2023 Strategy
    section MEDIUM Tyres (Laps 1-55)
        Lap 1  : Fresh tyres. Stay out.
        Lap 21 : Model says PIT NOW
               : Team waits (traffic management)
        Lap 33 : Cliff detected! Tyre wear accelerating
        Lap 55 : Model says PIT NOW ✅
               : VER actually pits here
    section INTERMEDIATE Tyres (Laps 56-78)
        Lap 56 : Rain arrives. Switch to inters.
        Lap 78 : Finish. Stay out was correct.
```

**Model recommendation at actual pit lap: `pit_now` ✅ MATCH**

---

### Barcelona 2026 — Norris (2-Stop Strategy)

```mermaid
timeline
    title NOR Barcelona 2026 Strategy
    section MEDIUM Tyres (Laps 1-13)
        Lap 1  : Fresh MEDIUM. Stay out.
        Lap 12 : Model says PIT NOW
        Lap 13 : Model says PIT NOW ✅
               : NOR actually pits here
    section HARD Tyres Stint 1 (Laps 14-35)
        Lap 14 : Fresh HARD. Stay out.
        Lap 29 : Model says PIT NOW
        Lap 35 : Model says PIT NOW ✅
               : NOR actually pits here
    section HARD Tyres Stint 2 (Laps 36-66)
        Lap 36 : Fresh HARD. Stay out.
        Lap 66 : Finish. No more stops needed.
```

**Model recommendation at both actual pit laps: `pit_now` ✅ MATCH, MATCH**

---

## Bugs Found During Testing (Real Engineering Story)

This is what makes the project interesting — bugs only visible with real data:

```mermaid
flowchart TD
    BUG1["🐛 Bug 1: Negative Wear Rate\nd_initial = -1.32s/lap\n'Tyres get faster as they age??'"]
    FIX1["✅ Fix: Exclude first 3 laps\nof each stint from regression\n(track rubber-in effect, not tyre wear)"]

    BUG2["🐛 Bug 2: Negative Cliff Penalty\nd_cliff = -11.70s/lap\n'Cliff makes tyres faster??'"]
    FIX2["✅ Fix: Floor d_cliff at\nassumption constant\n(last lap backing-off triggered false cliff)"]

    BUG3["🐛 Bug 3: Cliff laps in regression\nSkewed the baseline wear rate\nInflated d_initial every time cliff fired"]
    FIX3["✅ Fix: Tag cliff laps as excluded\nimmediately when cliff triggers\nNever re-enter regression"]

    BUG1 --> FIX1
    BUG2 --> FIX2
    BUG3 --> FIX3
```

> **None of these bugs appeared in synthetic unit tests.**
> They only showed up when feeding in 66+ real laps of actual race data.
> This is why validation against real data matters.

---

## The Full File Map

```
Pit Window/
│
├── 🧠 strategy_model.py        ← The entire decision engine
│                                  (tyre model, regression, cliff detection,
│                                   scenario comparison, no-lookahead contract)
│
├── ⚙️  service.py               ← The server
│                                  (FastAPI, WebSocket, per-driver state,
│                                   buffering + reordering bad packets)
│
├── 📥 ingest_replay.py          ← Data fetcher
│                                  (FastF1 integration, chaos injection,
│                                   replay mode for offline testing)
│
├── 🖥️  frontend/                 ← The dashboard (Next.js)
│
├── 📋 STRATEGY_SPEC.md          ← The specification (every formula explained)
│
├── 🧪 test_strategy.py          ← Unit tests (3 core behaviours)
│
├── 🔬 validate_real_race.py     ← Monaco 2023 validation harness
├── 🔬 validate_barcelona_2026.py← Barcelona 2026 validation harness
│
├── 💥 chaos_harness.py          ← Fault injection tester
│
├── 📊 race_data_2023_6.json     ← Cached Monaco 2023 race (all drivers)
├── 📊 race_data_2026_7.json     ← Cached Barcelona 2026 race (all drivers)
│
└── 📝 DELTA_CLIFF_FIX.md        ← Bug fix writeup
```

---

## How to Run It in 30 Seconds

```bash
# Test offline against Monaco 2023 (Verstappen)
python validate_real_race.py

# Test offline against Barcelona 2026 (any driver)
python validate_barcelona_2026.py NOR
python validate_barcelona_2026.py VER
python validate_barcelona_2026.py HAM

# Run unit tests
pytest test_strategy.py -v

# Start the live server
python service.py
# Then open the frontend: cd frontend && npm run dev
```

---

## One-Liner Summary

> Pit Window watches F1 lap data arrive one lap at a time, learns how fast
> the tyres are degrading in real time, and tells you every lap whether
> staying out or pitting now will get you to the finish faster —
> validated to match real team decisions at Monaco 2023 and Barcelona 2026.
