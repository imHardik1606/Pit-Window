# 🏎️ F1 Pit Strategy Dashboard - Project Workflow

This document explains the complete, end-to-end architecture and data flow of the Pit Window Strategy system. The project integrates historical F1 race telemetry, real-time prediction modeling, network-robust WebSocket streams, and a premium reactive dashboard.

---

## 🏗️ System Architecture Overview

```mermaid
graph TD
    A[FastF1 API / Historical Cache] -->|ingest_replay.py| B[Race Data JSON]
    B -->|Post Ingest / chaos_harness.py| C[FastAPI Backend service.py]
    C -->|update| D[PitStrategyModel strategy_model.py]
    D -->|recommend| C
    C -->|WebSocket Broadcast type: recommendation_update| E[Next.js Dashboard page.tsx]
    E -->|GET /state on mount / reconnect / updates| C
```

---

## 🔄 End-to-End Data Flow

### 1. Ingestion Pipeline & Telemetry Simulation
- **Data Source**: Historical race events (specifically Monaco GP) are fetched via `fastf1` and cached locally under `fastf1_cache/`.
- **Telemetry Replay**: `ingest_replay.py` exports these events into `race_data_2023_6.json`.
- **Harness/Chaos Simulation**: `chaos_harness.py` simulates real-time data arrival rates. It introduces network defects such as package drop rates, duplicates, out-of-order latency, and malformed structures to test stability.
- **Backend Entry (`/ingest`)**:
  - Events are buffered on FastAPI for `BUFFER_SECONDS = 2` to re-order out-of-order records.
  - The backend returns an immediate preliminary strategy to ensure responsive API response times (p95 < 200ms).

### 2. Math Modeling & Wear Projection (`PitStrategyModel`)
- **Fuel Weight Correction**: Calculates adjusted lap times using $T_{\text{adj}} = T_{\text{raw}} + (\text{fuel\_burn\_rate} \times \text{lap})$. This isolates pure tire degradation from weight reduction benefits.
- **Wear Regression**: Fits a linear model on adjusted wear rates after 5 laps of telemetry are observed on a given tire set.
- **Cliff Detection**: If 3 consecutive laps deviate from the initial linear wear prediction by $>1.5\text{s}$, a tire cliff is triggered. The model adapts its piecewise prediction threshold and cliff wear coefficient dynamically.
- **Strategy Projection**: Returns lap projections for 4 core scenarios over a 10-lap horizon:
  1. `stay_out`: Project current stint.
  2. `pit_now`: Box this lap, run remaining on fresh tires.
  3. `pit_in_2`: Box in 2 laps, run remaining on fresh tires.
  4. `pit_in_3`: Box in 3 laps, run remaining on fresh tires.
  - *Decision Rule*: Selects the fastest scenario. Applies a `0.5s` safety margin tie-breaker favoring `stay_out`.

### 3. Server-to-Client WebSocket Broadcasts
- **Recommendation Diffs**: Instead of sending full snapshots, the backend computes changes between the previous recommendation and the newly calculated recommendation.
- **WS Payload**: Diffs are broadcasted over the `/live` websocket stream using a minimal format:
  ```json
  {
    "type": "recommendation_update",
    "driver": "VER",
    "diff": {
      "stay_out": 99.421,
      "recommended": "stay_out"
    }
  }
  ```

---

## 💻 Frontend State Synchronization & UI Strategy

### State Merging & Flickering Prevention
To prevent layout flickering and data loss (since diffs do not include unmodified fields), the React dashboard maintains a single state object keyed by driver name:
```typescript
interface DriverData {
  current_lap: number;
  tire_age: number;
  compound: string;
  latest_recommendation: Recommendation;
}
```
When WebSocket updates arrive, properties are merged granularly:
```typescript
setDrivers(prev => ({
  ...prev,
  [driver]: {
    ...prev[driver],
    latest_recommendation: {
      ...prev[driver].latest_recommendation,
      ...diff
    }
  }
}));
```

### Metadata Synchronization
Since the WebSocket stream only delivers recommendation changes, the frontend triggers a quick asynchronous fetch to `GET /state` when updates are received. This updates race statistics like `current_lap`, `compound`, and `tire_age` dynamically.

### Robust Reconnection & Missed Diffs Queue
```mermaid
sequenceDiagram
    participant WS as WebSocket
    participant UI as Dashboard State
    participant API as GET /state
    
    Note over WS,UI: WS Connection Dropped
    UI->>UI: Set Status to "Reconnecting..." (Show cached data)
    Note over WS,UI: Connection Restored
    UI->>UI: Block incoming WS diffs (isResyncingRef = True)
    UI->>API: Call GET /state
    WS->>UI: Missed Diff arrives -> Queue in pendingDiffsRef
    API-->>UI: Return full up-to-date state
    UI->>UI: Merge state snapshot into local state
    UI->>UI: Process & Flush queued pendingDiffsRef
    UI->>UI: Resume normal WS stream (isResyncingRef = False)
```

1. **Disconnect state**: The dashboard changes to `reconnecting` and displays a translucent glassmorphic overlay. The last known values are preserved so strategy engineers never look at frozen/stale data thinking it is live.
2. **Re-sync state**: Blocks incoming WS diffs by buffering them in a `pendingDiffsRef` queue.
3. **Fetch State**: Invokes `GET /state` to fetch the complete truth.
4. **Flush Queue**: Merges the full snapshot into local state, applies any queued diffs, and sets the flag back to resume live operations.
