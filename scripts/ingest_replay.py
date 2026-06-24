import fastf1
import json
import time
import random
import sys
from datetime import timedelta

def fetch_race_data(year, round_idx):
    """
    Pulls race telemetry using FastF1 and returns a list of lap records.
    """
    import os
    cache_dir = 'fastf1_cache'
    if not os.path.exists(cache_dir):
        os.makedirs(cache_dir)
    fastf1.Cache.enable_cache(cache_dir)

    print(f"Fetching data for {year} Round {round_idx}...")
    session = fastf1.get_session(year, round_idx, 'R')
    session.load()
    
    records = []
    
    for driver in session.drivers:
        driver_laps = session.laps.pick_drivers(driver)
        for _, lap in driver_laps.iterrows():
            # Convert Timedelta to seconds
            lap_time = lap['LapTime'].total_seconds() if not hasattr(lap['LapTime'], 'is_na') or not lap['LapTime'].is_na() else None
            
            record = {
                "lap_number": int(lap['LapNumber']),
                "driver": str(lap['Driver']),
                "lap_time": lap_time,
                "compound": str(lap['Compound']),
                "tire_age": int(lap['TyreLife']),
                "pit_in": str(lap['PitInTime']) != 'NaT',
                "pit_out": str(lap['PitOutTime']) != 'NaT',
                "track_status": str(lap['TrackStatus'])
            }
            records.append(record)
    
    # Sort by lap number ascending
    records.sort(key=lambda x: x['lap_number'])
    return records

def export_json(data, filename):
    schema = {
        "description": "F1 Race Lap Telemetry",
        "fields": {
            "lap_number": "int - Sequential lap count",
            "driver": "string - 3-letter driver code",
            "lap_time": "float/null - Lap duration in seconds",
            "compound": "string - Tire compound (SOFT, MEDIUM, HARD, etc.)",
            "tire_age": "int - Laps run on current set",
            "pit_in": "bool - True if driver enters pits this lap",
            "pit_out": "bool - True if driver exits pits this lap",
            "track_status": "string - Track flag status (1=Green, 4=SC, 6=VSC, etc.)"
        }
    }
    
    output = {
        "_schema": schema,
        "records": data
    }
    
    with open(filename, 'w') as f:
        json.dump(output, f, indent=4)
    print(f"Exported {len(data)} records to {filename}")

def replay(data, speed=1.0, chaos=None):
    """
    Generator that yields records one by one with simulated delay and chaos.
    """
    if chaos is None:
        chaos = {}
    
    drop_rate = chaos.get('drop_rate', 0.0)
    duplicate_rate = chaos.get('duplicate_rate', 0.0)
    reorder_window = chaos.get('reorder_window', 0)
    malformed_rate = chaos.get('malformed_rate', 0.0)
    
    buffer = []
    
    for record in data:
        # Chaos: Drop Rate
        if random.random() < drop_rate:
            continue
        
        current_record = record.copy()
        
        # Chaos: Malformed Data
        if random.random() < malformed_rate:
            key = random.choice(list(current_record.keys()))
            current_record[key] = random.choice([None, "CORRUPT", -999, {}])
            
        buffer.append(current_record)
        
        # Chaos: Reorder Window
        if len(buffer) >= reorder_window:
            random.shuffle(buffer)
            # Yield from buffer
            while buffer:
                item = buffer.pop(0)
                
                # Fixed 1s interval divided by speed for simulation
                time.sleep(1.0 / speed)
                yield item
                
                # Chaos: Duplicate Rate
                if random.random() < duplicate_rate:
                    yield item

    # Empty remaining buffer
    random.shuffle(buffer)
    for item in buffer:
        time.sleep(1.0 / speed)
        yield item

if __name__ == "__main__":
    # Fetching 2023 Monaco GP (Round 6) as a representative sample
    try:
        import os
        race_data = fetch_race_data(2026, 7)
        data_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data"))
        export_json(race_data, os.path.join(data_dir, "race_data_2026_7.json"))
    except Exception as e:
        print(f"Error fetching data: {e}")
