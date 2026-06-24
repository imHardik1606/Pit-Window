import numpy as np
from typing import Dict, List, Optional, Set

class PitStrategyModel:
    def __init__(self, pit_loss: float, fuel_burn_rate: float, total_laps: int):
        self.pit_loss = pit_loss
        self.fuel_burn_rate = fuel_burn_rate
        self.total_laps = total_laps

        # Internal State
        self._history: List[Dict] = []
        self._laps_seen: int = 0
        self._current_compound: Optional[str] = None
        self._compound_history: Dict[str, List[float]] = {}

        # Adaptive Coefficients (Assumptions from Phase 0 — used when < 5 laps seen on compound)
        self.coefficients = {
            'SOFT':   {'delta_initial': 0.150, 'delta_cliff': 0.800, 'threshold': 8},
            'MEDIUM': {'delta_initial': 0.080, 'delta_cliff': 0.500, 'threshold': 15},
            'HARD':   {'delta_initial': 0.030, 'delta_cliff': 0.300, 'threshold': 25},
        }

        # Real-time fitted values (populated after >= 5 clean laps on compound)
        self._fitted_delta: Dict[str, float] = {}
        self._fitted_base: Dict[str, float] = {}
        self._cliff_detected: Dict[str, bool] = {}

        # --- Regression exclusion tracking ---
        # Indices (0-based in _compound_history[compound]) of laps that must NOT
        # enter the linear regression because they are structurally corrupt:
        #   _early_lap_indices: first 3 laps of each stint — dominated by track rubbering-in,
        #                       not tyre degradation; including them produces negative d_init.
        #   _anomaly_indices:   the 3 cliff-trigger laps (characterise the cliff, not wear)
        #   _sc_indices:        SC / VSC laps (lap time reflects track conditions, not wear)
        self._early_lap_indices: Dict[str, Set[int]] = {}
        self._anomaly_indices: Dict[str, Set[int]] = {}
        self._sc_indices: Dict[str, Set[int]] = {}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_adjusted_time(self, raw_time: float, lap_num: int) -> float:
        """T_adj = T_raw + (fuel_burn_rate × laps_completed)
        Adds back the cumulative fuel savings so the residual signal is
        purely tyre wear, not the faster-as-fuel-burns confound."""
        return raw_time + (self.fuel_burn_rate * lap_num)

    @staticmethod
    def _is_neutralised(track_status: str) -> bool:
        """True for Safety Car (4) and Virtual Safety Car (6) laps.
        These lap times reflect track conditions, not tyre degradation,
        and must be excluded from the regression."""
        s = str(track_status)
        return '4' in s or '6' in s

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update(self, lap_event: dict) -> None:
        """Ingest one lap. This is the ONLY way data enters the model (no-lookahead contract)."""
        lap_num = lap_event['lap_number']

        # --- Structural constraint: late / duplicate laps ---
        # Sort them into history but do not advance the live state engine.
        if self._history and lap_num <= self._history[-1]['lap_number']:
            self._history.append(lap_event)
            self._history.sort(key=lambda x: x['lap_number'])
            return

        self._history.append(lap_event)
        self._laps_seen = lap_num

        compound = lap_event['compound']
        self._current_compound = compound

        if compound not in self._compound_history:
            self._compound_history[compound] = []
            self._cliff_detected[compound]    = False
            self._early_lap_indices[compound] = set()
            self._anomaly_indices[compound]   = set()
            self._sc_indices[compound]        = set()

        adj_time = self._get_adjusted_time(lap_event['lap_time'], lap_num)
        self._compound_history[compound].append(adj_time)
        current_idx = len(self._compound_history[compound]) - 1  # 0-based

        # --- Early-lap exclusion (rubber-in bias) ---
        # The first 3 laps of any stint are dominated by track rubbering-in, not
        # tyre wear. Including them causes the regression to fit a negative slope
        # ("tyres get faster as they age"), which is physically impossible.
        if current_idx < 3:
            self._early_lap_indices[compound].add(current_idx)

        # --- SC / VSC exclusion ---
        # Tag this index *before* regression so the contaminated lap is
        # never included in the wear-rate fit, even on this first call.
        track_status = lap_event.get('track_status', '1')
        if self._is_neutralised(track_status):
            self._sc_indices[compound].add(current_idx)

        # --- Online Hybrid Fitting ---
        laps_on_compound = len(self._compound_history[compound])

        # Need >= 5 laps to fit, and stop once cliff is detected.
        if laps_on_compound < 5 or self._cliff_detected[compound]:
            return

        x = np.arange(1, laps_on_compound + 1, dtype=float)
        y = np.array(self._compound_history[compound])

        # --- Cliff Detection (requires >= 8 laps on compound) ---
        if laps_on_compound >= 8:
            baseline_delta = self._fitted_delta.get(compound, self.coefficients[compound]['delta_initial'])
            baseline_time  = self._fitted_base.get(compound, y[0])
            expected       = baseline_time + (baseline_delta * (x - 1))
            residuals      = y - expected

            if np.all(residuals[-3:] > 1.5):
                self._cliff_detected[compound] = True

                # Mark the 3 triggering laps as anomaly indices so they are
                # excluded from future regressions (they characterise the cliff,
                # not the baseline wear rate).
                for i in range(-3, 0):
                    self._anomaly_indices[compound].add(len(self._compound_history[compound]) + i)

                # delta_cliff = mean gradient of the 3 anomaly laps - delta_initial.
                # The cliff increment is *beyond* the already-fitted linear wear,
                # not the raw observed slope (which would double-count delta_initial).
                #
                # Non-negativity floor: a negative result means the 3-lap window
                # captured a backing-off / SC period rather than a true cliff.
                # In that case fall back to the assumption constant so the projection
                # formula doesn't produce a "cliff makes tyres faster" artefact.
                grad = np.mean(np.diff(y[-3:]))
                raw_cliff = grad - baseline_delta
                assumption_cliff = self.coefficients[compound]['delta_cliff']
                self.coefficients[compound]['delta_cliff'] = max(assumption_cliff, raw_cliff)

                # Threshold = estimated true cliff onset.
                # Detection requires 3 consecutive anomaly laps, so the detection
                # point (current laps_on_compound) lags the true onset by ~2 laps.
                # We backdate by 2 to give the projection formula the best estimate
                # of where the cliff *actually* started.
                self.coefficients[compound]['threshold'] = laps_on_compound - 2

                return  # Coefficients are set; regression is finished for this stint.

        # --- Linear regression for initial wear ---
        # Exclude: first-3 rubber-in laps + cliff anomaly laps + SC/VSC laps.
        excluded = (
            self._early_lap_indices[compound]
            | self._anomaly_indices[compound]
            | self._sc_indices[compound]
        )
        mask = np.array([i not in excluded for i in range(laps_on_compound)])

        if mask.sum() < 2:
            return  # Not enough clean laps to fit.

        A = np.vstack([x[mask], np.ones(mask.sum())]).T
        m, c = np.linalg.lstsq(A, y[mask], rcond=None)[0]

        # --- delta_initial floor ---
        # A negative slope is physically impossible: tyres cannot get faster as they
        # age from wear alone. If the regression returns negative, the signal is still
        # dominated by track evolution noise — reject it and keep the assumption.
        assumption_delta = self.coefficients[compound]['delta_initial']
        if m < 0:
            m = assumption_delta

        self._fitted_delta[compound] = m
        self._fitted_base[compound]  = c

    def _project_future_lap(self, compound: str, age: int, laps_from_now: int) -> float:
        """Project the lap time for a tyre of a given age, `laps_from_now` in the future.
        Uses only internal state — no lookahead into external data."""
        current_lap = self._laps_seen + laps_from_now

        delta_init  = self._fitted_delta.get(compound, self.coefficients[compound]['delta_initial'])
        # Use fitted BaseTime if available; fall back to the first lap time seen on this
        # compound rather than the 100.0 sentinel (100.0 is Monaco-inappropriate and would
        # make all scenario deltas meaningless).
        base_time   = self._fitted_base.get(
            compound,
            self._compound_history[compound][0] if self._compound_history.get(compound) else 100.0
        )
        threshold   = self.coefficients[compound]['threshold']
        delta_cliff = self.coefficients[compound]['delta_cliff']

        # T(a) = BaseTime + (δ_initial × a) + max(0, δ_cliff × (a − Threshold))
        tire_time_adj = base_time + (delta_init * age) + max(0, delta_cliff * (age - threshold))

        # Invert fuel correction to return a raw (on-track) lap time.
        return tire_time_adj - (self.fuel_burn_rate * current_lap)

    def recommend(self, laps_remaining: int) -> dict:
        """Returns projected cumulative times for 4 scenarios and a recommendation."""
        if laps_remaining > (self.total_laps - self._laps_seen):
            raise AssertionError(
                f"Lookahead Constraint Violated: Cannot project {laps_remaining} laps "
                f"when only {self.total_laps - self._laps_seen} remain."
            )

        compound = self._current_compound
        if not compound:
            return {"error": "No data ingested"}

        current_age   = self._history[-1]['tire_age']
        n             = min(laps_remaining, 10)  # Horizon N capped at 10
        low_confidence = len(self._compound_history[compound]) < 3

        def sum_laps(starting_age: int, num_laps: int, includes_pit: bool = False) -> float:
            total = self.pit_loss if includes_pit else 0.0
            start_age = 1 if includes_pit else starting_age
            for i in range(1, num_laps + 1):
                total += self._project_future_lap(compound, start_age + i - 1, i)
            return total

        stay_out = sum_laps(current_age, n)
        pit_now  = sum_laps(current_age, n, includes_pit=True)

        p2_old   = sum_laps(current_age, 2)
        p2_new   = sum_laps(0, n - 2, includes_pit=True)
        pit_in_2 = p2_old + p2_new

        p3_old   = sum_laps(current_age, 3)
        p3_new   = sum_laps(0, n - 3, includes_pit=True)
        pit_in_3 = p3_old + p3_new

        scenarios = {
            'stay_out': stay_out,
            'pit_now':  pit_now,
            'pit_in_2': pit_in_2,
            'pit_in_3': pit_in_3,
        }

        winner = min(scenarios, key=scenarios.get)

        # Tie-breaker: within 0.5 s, prefer staying out (lower incident risk).
        if winner != 'stay_out' and abs(scenarios['stay_out'] - scenarios[winner]) < 0.5:
            winner = 'stay_out'

        return {
            **scenarios,
            'recommended':    winner,
            'low_confidence': low_confidence,
        }

    # ------------------------------------------------------------------
    # Diagnostics (used by validation harness, not by service.py)
    # ------------------------------------------------------------------

    def diagnostics(self) -> dict:
        """Return current internal coefficient state for a given compound."""
        c = self._current_compound
        if not c:
            return {}
        return {
            'compound':              c,
            'laps_on_compound':      len(self._compound_history.get(c, [])),
            'cliff_detected':        self._cliff_detected.get(c, False),
            'base_time':             self._fitted_base.get(c, None),
            'delta_initial':         self._fitted_delta.get(c, self.coefficients.get(c, {}).get('delta_initial')),
            'delta_cliff':           self.coefficients.get(c, {}).get('delta_cliff'),
            'threshold':             self.coefficients.get(c, {}).get('threshold'),
            'early_laps_excluded':   len(self._early_lap_indices.get(c, set())),
            'sc_laps_excluded':      len(self._sc_indices.get(c, set())),
            'anomaly_laps_excluded': len(self._anomaly_indices.get(c, set())),
        }
