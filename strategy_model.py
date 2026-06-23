import numpy as np
from typing import Dict, List, Optional, Union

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
        
        # Adaptive Coefficients (Assumptions from Phase 0)
        self.coefficients = {
            'SOFT': {'delta_initial': 0.150, 'delta_cliff': 0.800, 'threshold': 8},
            'MEDIUM': {'delta_initial': 0.080, 'delta_cliff': 0.500, 'threshold': 15},
            'HARD': {'delta_initial': 0.030, 'delta_cliff': 0.300, 'threshold': 25}
        }
        
        # Real-time fitted values
        self._fitted_delta: Dict[str, float] = {}
        self._fitted_base: Dict[str, float] = {}
        self._cliff_detected: Dict[str, bool] = {}

    def _get_adjusted_time(self, raw_time: float, lap_num: int) -> float:
        # T_adj(a) = T_raw + (fuel_burn_rate * laps_completed)
        return raw_time + (self.fuel_burn_rate * lap_num)

    def update(self, lap_event: dict) -> None:
        """Ingest one lap. Must be the ONLY way data enters the model."""
        lap_num = lap_event['lap_number']
        
        # Structural Constraint: Cannot ingest out-of-order or duplicate laps in update
        if self._history and lap_num <= self._history[-1]['lap_number']:
            # Log as Late Correction but do not treat as fatal error for the service
            self._history.append(lap_event)
            self._history.sort(key=lambda x: x['lap_number'])
            return

        self._history.append(lap_event)
        self._laps_seen = lap_num
        
        compound = lap_event['compound']
        self._current_compound = compound
        
        if compound not in self._compound_history:
            self._compound_history[compound] = []
            self._cliff_detected[compound] = False
            
        adj_time = self._get_adjusted_time(lap_event['lap_time'], lap_num)
        self._compound_history[compound].append(adj_time)
        
        # Refit Logic (Online Hybrid Fitting)
        laps_on_compound = len(self._compound_history[compound])
        if laps_on_compound >= 5 and not self._cliff_detected[compound]:
            # Simple linear regression (y = mx + b)
            # x is tire age (1 to n), y is adjusted time
            x = np.arange(1, laps_on_compound + 1)
            y = np.array(self._compound_history[compound])
            
            # Check for Cliff Detection (3 laps deviation > 1.5s)
            if laps_on_compound >= 8:
                # Predict based on current fit or assumptions
                baseline_delta = self._fitted_delta.get(compound, self.coefficients[compound]['delta_initial'])
                baseline_time = self._fitted_base.get(compound, y[0])
                expected = baseline_time + (baseline_delta * (x - 1))
                residuals = y - expected
                
                if np.all(residuals[-3:] > 1.5):
                    self._cliff_detected[compound] = True
                    # Adaptive Cliff Refit: 
                    # δ_cliff = mean_gradient_of_3_anomaly_laps - δ_initial
                    grad = np.mean(np.diff(y[-3:]))
                    self.coefficients[compound]['delta_cliff'] = grad - baseline_delta
                    self.coefficients[compound]['threshold'] = laps_on_compound - 2
                    return # Stop fitting linear wear

            # Linear regression for initial wear
            A = np.vstack([x, np.ones(len(x))]).T
            m, c = np.linalg.lstsq(A, y, rcond=None)[0]
            self._fitted_delta[compound] = m
            self._fitted_base[compound] = c

    def _project_future_lap(self, compound: str, age: int, laps_from_now: int) -> float:
        # Ensure no lookahead: Uses only internal state/coefficients
        current_lap = self._laps_seen + laps_from_now
        
        # 1. Get Coefficients
        delta_init = self._fitted_delta.get(compound, self.coefficients[compound]['delta_initial'])
        base_time = self._fitted_base.get(compound, 100.0) # Fallback 100s if no data
        threshold = self.coefficients[compound]['threshold']
        delta_cliff = self.coefficients[compound]['delta_cliff']
        
        # 2. Tire Degradation Formula (Piecewise)
        # T(a) = BaseTime + (δ_initial * a) + max(0, δ_cliff * (a - Threshold))
        tire_time_adj = base_time + (delta_init * age) + max(0, delta_cliff * (age - threshold))
        
        # 3. Apply Fuel (Invert correction to get back to Raw Time)
        # T_raw = T_adj - (fuel_burn_rate * laps_completed)
        return tire_time_adj - (self.fuel_burn_rate * current_lap)

    def recommend(self, laps_remaining: int) -> dict:
        """Returns projected times for 4 scenarios."""
        # Assertion: Lookahead Constraint
        if laps_remaining > (self.total_laps - self._laps_seen):
             raise AssertionError("Lookahead Constraint Violated: Cannot project beyond race distance.")

        compound = self._current_compound
        if not compound:
             return {"error": "No data ingested"}

        current_age = self._history[-1]['tire_age']
        n = min(laps_remaining, 10) # Horizon N = 10 as per spec question
        
        # Confidence Check
        low_confidence = len(self._compound_history[compound]) < 3

        def sum_laps(starting_age, num_laps, includes_pit=False):
            total = 0
            if includes_pit:
                total += self.pit_loss
                # New tires (age 1)
                for i in range(1, num_laps + 1):
                    total += self._project_future_lap(compound, i, i)
            else:
                for i in range(1, num_laps + 1):
                    total += self._project_future_lap(compound, starting_age + i, i)
            return total

        # Scenarios
        stay_out = sum_laps(current_age, n)
        pit_now = sum_laps(current_age, n, includes_pit=True)
        
        # pit_in_2: 2 laps old + (n-2) fresh
        p2_old = sum_laps(current_age, 2)
        p2_new = sum_laps(0, n-2, includes_pit=True)
        pit_in_2 = p2_old + p2_new

        # pit_in_3: 3 laps old + (n-3) fresh
        p3_old = sum_laps(current_age, 3)
        p3_new = sum_laps(0, n-3, includes_pit=True)
        pit_in_3 = p3_old + p3_new

        scenarios = {
            'stay_out': stay_out,
            'pit_now': pit_now,
            'pit_in_2': pit_in_2,
            'pit_in_3': pit_in_3
        }
        
        winner = min(scenarios, key=scenarios.get)
        
        # Tie-breaker logic (0.5s margin)
        if abs(scenarios['stay_out'] - scenarios[winner]) < 0.5 and winner != 'stay_out':
            winner = 'stay_out'

        return {
            **scenarios,
            'recommended': winner,
            'low_confidence': low_confidence
        }
