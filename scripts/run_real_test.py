import json
import os
import sys

# Add backend directory to sys.path to find strategy_model
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from strategy_model import PitStrategyModel

def run_real_race_test():
    data_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/race_data_2023_6.json"))
    with open(data_file, "r") as f:
        data = json.load(f)["records"]

    # Monaco 2023: Total 78 laps
    # Focus on Max Verstappen (VER)
    ver_laps = [l for l in data if l['driver'] == 'VER']
    
    # Track setup for Monaco 2023
    # Pit loss at Monaco is approx 23-25s due to long lane, fuel burn approx 0.05s/lap
    model = PitStrategyModel(pit_loss=24.5, fuel_burn_rate=0.05, total_laps=78)
    
    # Process up to Lap 20
    for i in range(20):
        model.update(ver_laps[i])
    
    # Get recommendation at Lap 20 (Targeting Verstappen's real strategy window)
    laps_rem = 78 - 20
    rec = model.recommend(laps_rem)
    
    actual_pit_lap = next((l['lap_number'] for l in ver_laps if l['pit_in']), None)
    
    print("-" * 30)
    print(f"Driver: VER | Current Lap: 20")
    print(f"Model Recommendation: {rec['recommended']}")
    print(f"Model Projected Time (Stay Out): {rec['stay_out']:.2f}s (Horizon 10 laps)")
    print(f"Model Projected Time (Pit Now): {rec['pit_now']:.2f}s (Horizon 10 laps)")
    print(f"Actual Team Decision: Pit on Lap {actual_pit_lap}")
    print("-" * 30)

if __name__ == "__main__":
    run_real_race_test()
