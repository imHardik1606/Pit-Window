import pytest
import json
import os
import sys

# Add backend directory to sys.path to find strategy_model
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from strategy_model import PitStrategyModel

def test_degradation_slope_impact():
    """
    Test 1: Synthetic data with a known degradation slope 
    Assert recommended pit lap shifts later when slope is lowered.
    """
    # High degradation case
    model_high = PitStrategyModel(pit_loss=20.0, fuel_burn_rate=0.0, total_laps=50)
    for i in range(1, 11):
        # Driver losing 0.5s per lap (extreme wear)
        model_high.update({'lap_number': i, 'lap_time': 90.0 + (0.5 * i), 'compound': 'MEDIUM', 'tire_age': i})
    
    rec_high = model_high.recommend(laps_remaining=20)
    
    # Low degradation case
    model_low = PitStrategyModel(pit_loss=20.0, fuel_burn_rate=0.0, total_laps=50)
    for i in range(1, 11):
        # Driver losing only 0.01s per lap
        model_low.update({'lap_number': i, 'lap_time': 90.0 + (0.01 * i), 'compound': 'MEDIUM', 'tire_age': i})
    
    rec_low = model_low.recommend(laps_remaining=20)
    
    # If degradation is high, should recommend pitting sooner (pit_now)
    # If degradation is low, should recommend staying out
    assert rec_high['recommended'] in ['pit_now', 'pit_in_2']
    assert rec_low['recommended'] == 'stay_out'

def test_lookahead_violation():
    """
    Test 2: Feed laps 1-20 of a real race, then attempt to look ahead.
    Assert this raises an error.
    """
    model = PitStrategyModel(pit_loss=20.0, fuel_burn_rate=0.05, total_laps=50)
    for i in range(1, 21):
        model.update({'lap_number': i, 'lap_time': 90.0, 'compound': 'HARD', 'tire_age': i})
    
    # Total laps is 50. Ingested 20. Remaining is 30.
    # If we ask for 40 laps remaining, we are asking for data beyond the total race distance (which the model shouldn't allow)
    with pytest.raises(AssertionError, match="Lookahead Constraint Violated"):
        model.recommend(laps_remaining=40)

def test_confidence_flag():
    """
    Test 3: Confidence flag test.
    Call recommend() after only 1 lap of a compound, assert low_confidence is True.
    """
    model = PitStrategyModel(pit_loss=20.0, fuel_burn_rate=0.05, total_laps=50)
    model.update({'lap_number': 1, 'lap_time': 90.0, 'compound': 'SOFT', 'tire_age': 1})
    
    res = model.recommend(laps_remaining=10)
    assert res['low_confidence'] is True
    
    # Add more laps to gain confidence
    model.update({'lap_number': 2, 'lap_time': 90.1, 'compound': 'SOFT', 'tire_age': 2})
    model.update({'lap_number': 3, 'lap_time': 90.2, 'compound': 'SOFT', 'tire_age': 3})
    
    res_high = model.recommend(laps_remaining=10)
    assert res_high['low_confidence'] is False

if __name__ == "__main__":
    # Internal dev check
    pytest.main([__file__])
