"use client";

import React, { useState, useEffect, useRef, useCallback } from "react";

interface Recommendation {
  stay_out?: number;
  pit_now?: number;
  pit_in_2?: number;
  pit_in_3?: number;
  recommended?: string;
  low_confidence?: boolean;
}

interface DriverData {
  current_lap: number;
  tire_age: number;
  compound: string;
  latest_recommendation: Recommendation;
  lastUpdated?: number;
}

export default function Home() {
  const [drivers, setDrivers] = useState<Record<string, DriverData>>({});
  const [host, setHost] = useState<string>("localhost:8000");
  const [connStatus, setConnStatus] = useState<"connecting" | "connected" | "reconnecting" | "disconnected">("connecting");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const isResyncingRef = useRef<boolean>(false);
  const pendingDiffsRef = useRef<Array<{ driver: string; diff: any }>>([]);

  const httpUrl = `http://${host}`;
  const wsUrl = `ws://${host}/live`;

  // Fetch full state to resync
  const fetchState = useCallback(async () => {
    isResyncingRef.current = true;
    try {
      const res = await fetch(`${httpUrl}/state`);
      if (!res.ok) {
        throw new Error(`HTTP error! status: ${res.status}`);
      }
      const data = await res.json();
      
      setDrivers((prev) => {
        const next = { ...prev };
        for (const [driverId, driverState] of Object.entries(data) as [string, any][]) {
          const existing = next[driverId] || {
            current_lap: 0,
            tire_age: 0,
            compound: "",
            latest_recommendation: {},
          };
          next[driverId] = {
            ...existing,
            current_lap: driverState.current_lap ?? existing.current_lap,
            tire_age: driverState.tire_age ?? existing.tire_age,
            compound: driverState.compound ?? existing.compound,
            latest_recommendation: {
              ...existing.latest_recommendation,
              ...driverState.latest_recommendation,
            },
            lastUpdated: Date.now(),
          };
        }
        return next;
      });

      // Flush pending diffs that came during the sync window
      const pending = pendingDiffsRef.current;
      pendingDiffsRef.current = [];
      if (pending.length > 0) {
        setDrivers((prev) => {
          const next = { ...prev };
          for (const item of pending) {
            const existing = next[item.driver] || {
              current_lap: 0,
              tire_age: 0,
              compound: "",
              latest_recommendation: {},
            };
            next[item.driver] = {
              ...existing,
              latest_recommendation: {
                ...existing.latest_recommendation,
                ...item.diff,
              },
              lastUpdated: Date.now(),
            };
          }
          return next;
        });
      }
      setErrorMsg(null);
    } catch (err: any) {
      console.error("Resync failed:", err);
      setErrorMsg("Resync failed. Retrying...");
    } finally {
      isResyncingRef.current = false;
    }
  }, [httpUrl]);

  // Re-trigger GET /state to sync lap numbers/tire age on updates since websocket only sends rec diffs
  const triggerSingleStateUpdate = useCallback(async () => {
    try {
      const res = await fetch(`${httpUrl}/state`);
      if (res.ok) {
        const data = await res.json();
        setDrivers((prev) => {
          const next = { ...prev };
          for (const [driverId, driverState] of Object.entries(data) as [string, any][]) {
            if (next[driverId]) {
              next[driverId] = {
                ...next[driverId],
                current_lap: driverState.current_lap ?? next[driverId].current_lap,
                tire_age: driverState.tire_age ?? next[driverId].tire_age,
                compound: driverState.compound ?? next[driverId].compound,
                latest_recommendation: {
                  ...next[driverId].latest_recommendation,
                  ...driverState.latest_recommendation,
                },
                lastUpdated: Date.now(),
              };
            } else {
              next[driverId] = {
                current_lap: driverState.current_lap,
                tire_age: driverState.tire_age,
                compound: driverState.compound,
                latest_recommendation: driverState.latest_recommendation,
                lastUpdated: Date.now(),
              };
            }
          }
          return next;
        });
      }
    } catch (err) {
      console.error("Single state update failed:", err);
    }
  }, [httpUrl]);

  const connectWS = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close();
    }

    setConnStatus((prev) => (prev === "disconnected" ? "connecting" : prev));

    try {
      const socket = new WebSocket(wsUrl);
      wsRef.current = socket;

      socket.onopen = async () => {
        console.log("WebSocket connected to", wsUrl);
        setConnStatus("connected");
        // Re-sync fully before resuming normal websocket processing
        await fetchState();
      };

      socket.onmessage = (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.type === "recommendation_update") {
            const { driver, diff } = message;
            
            if (isResyncingRef.current) {
              // Queue the diff while resyncing
              pendingDiffsRef.current.push({ driver, diff });
            } else {
              // Apply directly
              setDrivers((prev) => {
                const existing = prev[driver] || {
                  current_lap: 0,
                  tire_age: 0,
                  compound: "UNKNOWN",
                  latest_recommendation: {},
                };
                return {
                  ...prev,
                  [driver]: {
                    ...existing,
                    latest_recommendation: {
                      ...existing.latest_recommendation,
                      ...diff,
                    },
                    lastUpdated: Date.now(),
                  },
                };
              });
              // Fetch latest lap, compound, and tire age since WebSocket only streams recommendation diffs
              triggerSingleStateUpdate();
            }
          }
        } catch (e) {
          console.error("Error parsing message", e);
        }
      };

      socket.onclose = (event) => {
        console.log("WebSocket disconnected", event);
        setConnStatus("reconnecting");
        // Reconnect loop
        if (reconnectTimeoutRef.current) {
          clearTimeout(reconnectTimeoutRef.current);
        }
        reconnectTimeoutRef.current = setTimeout(() => {
          connectWS();
        }, 2000);
      };

      socket.onerror = (error) => {
        console.error("WebSocket error", error);
        socket.close();
      };
    } catch (e: any) {
      console.error("Connection initiation failed", e);
      setConnStatus("reconnecting");
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
      reconnectTimeoutRef.current = setTimeout(() => {
        connectWS();
      }, 3000);
    }
  }, [wsUrl, fetchState, triggerSingleStateUpdate]);

  useEffect(() => {
    connectWS();
    return () => {
      if (wsRef.current) {
        wsRef.current.onclose = null;
        wsRef.current.close();
      }
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
      }
    };
  }, [connectWS]);

  // Format time in seconds to mm:ss.SSS
  const formatTime = (timeInSecs?: number) => {
    if (timeInSecs === undefined || timeInSecs === null || isNaN(timeInSecs)) {
      return "--:--.---";
    }
    const minutes = Math.floor(timeInSecs / 60);
    const seconds = (timeInSecs % 60).toFixed(3);
    const paddedSeconds = parseFloat(seconds) < 10 ? `0${seconds}` : seconds;
    return `${minutes}:${paddedSeconds}`;
  };

  // Color mappings for tire compounds
  const getCompoundColor = (compound?: string) => {
    if (!compound) return { bg: "#334155", text: "#94a3b8", border: "#475569" };
    const comp = compound.toUpperCase();
    if (comp.includes("SOFT")) return { bg: "rgba(239, 68, 68, 0.15)", text: "#ef4444", border: "rgba(239, 68, 68, 0.3)" }; // Red
    if (comp.includes("MEDIUM")) return { bg: "rgba(250, 204, 21, 0.15)", text: "#facc15", border: "rgba(250, 204, 21, 0.3)" }; // Yellow
    if (comp.includes("HARD")) return { bg: "rgba(243, 244, 246, 0.15)", text: "#f3f4f6", border: "rgba(243, 244, 246, 0.3)" }; // White
    if (comp.includes("INTER")) return { bg: "rgba(34, 197, 94, 0.15)", text: "#22c55e", border: "rgba(34, 197, 94, 0.3)" }; // Green
    if (comp.includes("WET")) return { bg: "rgba(59, 130, 246, 0.15)", text: "#3b82f6", border: "rgba(59, 130, 246, 0.3)" }; // Blue
    return { bg: "#334155", text: "#94a3b8", border: "#475569" };
  };

  const hasDrivers = Object.keys(drivers).length > 0;

  return (
    <div className="dashboard-container">
      <header className="dashboard-header">
        <div className="header-brand">
          <div className="f1-indicator"></div>
          <h1>PIT WINDOW STRATEGY</h1>
          <span className="subtitle">LIVE TELEMETRY & DECISION ENGINE</span>
        </div>

        <div className="header-controls">
          <div className="host-input-group">
            <label htmlFor="backendHost">Backend Host:</label>
            <input
              id="backendHost"
              type="text"
              value={host}
              onChange={(e) => setHost(e.target.value)}
              placeholder="localhost:8000"
            />
          </div>

          <div className={`status-badge ${connStatus}`}>
            <span className="pulse-dot"></span>
            <span className="status-text">
              {connStatus === "connected" && "LIVE CONNECTION"}
              {connStatus === "connecting" && "CONNECTING..."}
              {connStatus === "reconnecting" && "RECONNECTING..."}
              {connStatus === "disconnected" && "DISCONNECTED"}
            </span>
          </div>
        </div>
      </header>

      {errorMsg && <div className="error-banner">{errorMsg}</div>}

      {connStatus === "reconnecting" && (
        <div className="reconnecting-overlay">
          <div className="spinner"></div>
          <p>Websocket disconnected. Reconnecting to strategy engine...</p>
          <span className="subtext">Displaying cached lap information</span>
        </div>
      )}

      <main className="dashboard-main">
        {!hasDrivers ? (
          <div className="empty-state">
            <div className="empty-icon">🏎️</div>
            <h2>Waiting for Telemetry Ingestion...</h2>
            <p>
              Please start ingestion on your backend server by running the replay script
              or sending data to `/ingest`.
            </p>
            <div className="instructions">
              <code>python chaos_harness.py</code> or <code>python ingest_replay.py</code>
            </div>
          </div>
        ) : (
          <div className="driver-grid">
            {Object.entries(drivers).map(([driverId, data]) => {
              const rec = data.latest_recommendation;
              const winner = rec.recommended;
              const isLowConfidence = rec.low_confidence;

              return (
                <div key={driverId} className={`driver-card ${isLowConfidence ? "low-confidence-card" : ""}`}>
                  <div className="driver-card-header">
                    <div className="driver-info">
                      <span className="driver-number">#</span>
                      <h2 className="driver-name">{driverId}</h2>
                    </div>
                    <div className="driver-lap-status">
                      <div className="stat-pill">
                        <span className="label">LAP</span>
                        <span className="value">{data.current_lap}</span>
                      </div>
                      <div
                        className="stat-pill compound-pill"
                        style={{
                          backgroundColor: getCompoundColor(data.compound).bg,
                          color: getCompoundColor(data.compound).text,
                          borderColor: getCompoundColor(data.compound).border,
                        }}
                      >
                        <span className="compound-icon">⬤</span>
                        <span className="value">{data.compound || "N/A"}</span>
                      </div>
                      <div className="stat-pill">
                        <span className="label">TIRE AGE</span>
                        <span className="value">{data.tire_age} Laps</span>
                      </div>
                    </div>
                  </div>

                  {/* Tire Wear Progress Bar */}
                  <div className="tire-wear-visual">
                    <div className="tire-wear-bar-container">
                      <div 
                        className="tire-wear-bar-fill" 
                        style={{
                          width: `${Math.min((data.tire_age / 35) * 100, 100)}%`,
                          backgroundColor: getCompoundColor(data.compound).text
                        }}
                      ></div>
                    </div>
                  </div>

                  {isLowConfidence && (
                    <div className="confidence-banner">
                      <span className="warning-icon">⚠️</span>
                      <span>LOW CONFIDENCE - INSUFFICIENT DATA ON TIRE COMPOUND</span>
                    </div>
                  )}

                  <div className="recommendations-container">
                    <h3 className="section-title">PROJECTED STRATEGY TIMES (10 LAP HORIZON)</h3>
                    <div className="scenarios-grid">
                      {/* Stay Out */}
                      <div className={`scenario-box ${winner === "stay_out" ? "winner" : ""}`}>
                        <div className="scenario-label">
                          <span>STAY OUT</span>
                          {winner === "stay_out" && <span className="winner-badge">BEST OPTION</span>}
                        </div>
                        <div className="scenario-time">{formatTime(rec.stay_out)}</div>
                        <div className="scenario-desc">Continue current stint</div>
                      </div>

                      {/* Pit Now */}
                      <div className={`scenario-box ${winner === "pit_now" ? "winner" : ""}`}>
                        <div className="scenario-label">
                          <span>PIT NOW</span>
                          {winner === "pit_now" && <span className="winner-badge">BEST OPTION</span>}
                        </div>
                        <div className="scenario-time">{formatTime(rec.pit_now)}</div>
                        <div className="scenario-desc">Box this lap for fresh rubber</div>
                      </div>

                      {/* Pit in 2 Laps */}
                      <div className={`scenario-box ${winner === "pit_in_2" ? "winner" : ""}`}>
                        <div className="scenario-label">
                          <span>PIT IN 2 LAPS</span>
                          {winner === "pit_in_2" && <span className="winner-badge">BEST OPTION</span>}
                        </div>
                        <div className="scenario-time">{formatTime(rec.pit_in_2)}</div>
                        <div className="scenario-desc">Run 2 more laps before box</div>
                      </div>

                      {/* Pit in 3 Laps */}
                      <div className={`scenario-box ${winner === "pit_in_3" ? "winner" : ""}`}>
                        <div className="scenario-label">
                          <span>PIT IN 3 LAPS</span>
                          {winner === "pit_in_3" && <span className="winner-badge">BEST OPTION</span>}
                        </div>
                        <div className="scenario-time">{formatTime(rec.pit_in_3)}</div>
                        <div className="scenario-desc">Run 3 more laps before box</div>
                      </div>
                    </div>
                  </div>
                  
                  <div className="driver-footer">
                    <span className="last-sync">
                      Last Updated: {data.lastUpdated ? new Date(data.lastUpdated).toLocaleTimeString() : "Never"}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>
    </div>
  );
}
