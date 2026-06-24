import json
import time
import requests
import threading
import os
import sys
import logging

# Ensure parent directory and scripts directory are in sys.path
sys.path.insert(0, os.path.dirname(__file__))

from ingest_replay import replay

# Configuration
SERVICE_URL = "http://127.0.0.1:8000"
DATA_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/race_data_2026_7.json"))
CHAOS_LEVELS = [0.0, 0.05, 0.15, 0.30]
HEALTH_POLL_INTERVAL = 1.0
PROGRESS_INTERVAL = 100 # Print every 100 records

def run_chaos_test(level):
    print(f"\n--- Starting Chaos Level: {int(level*100)}% ---")
    
    # Setup Chaos level
    chaos_config = {
        "drop_rate": level,
        "duplicate_rate": level,
        "reorder_window": int(level * 10),
        "malformed_rate": level
    }
    
    # Load data
    with open(DATA_FILE, "r") as f:
        data = json.load(f)["records"]

    # Statistics
    stats = {
        "sent": 0,
        "rejected": 0,
        "late_corrected": 0,
        "health_failures": 0
    }
    
    # Internal tracker for "late" detection
    max_laps = {} # driver -> max_lap
    
    # Put log files in logs directory
    logs_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../logs"))
    os.makedirs(logs_dir, exist_ok=True)
    log_filename = os.path.join(logs_dir, f"chaos_{int(level*100)}.log")
    
    run_logger = logging.getLogger(f"Run_{level}")
    run_logger.setLevel(logging.INFO)
    handler = logging.FileHandler(log_filename, mode='w')
    run_logger.addHandler(handler)

    # Health Poll Background Thread
    stop_polling = False
    def poll_health():
        nonlocal stop_polling
        while not stop_polling:
            try:
                resp = requests.get(f"{SERVICE_URL}/health", timeout=1)
                if resp.status_code != 200:
                    stats["health_failures"] += 1
                    run_logger.error(f"HEALTH FAILURE: {resp.status_code}")
            except Exception as e:
                stats["health_failures"] += 1
                run_logger.error(f"HEALTH EXCEPTION: {e}")
            time.sleep(HEALTH_POLL_INTERVAL)

    health_thread = threading.Thread(target=poll_health)
    health_thread.start()

    # Replay Loop
    # Using high speed to simulate fast arrival
    try:
        for record in replay(data, speed=2000.0, chaos=chaos_config):
            stats["sent"] += 1
            if stats["sent"] % PROGRESS_INTERVAL == 0:
                print(f"  Processed {stats['sent']} records...", end="\r")
            
            driver = record.get("driver")
            lap = record.get("lap_number")
            
            # Client-side detection of "late" (out of order arrival)
            if driver and isinstance(lap, int):
                if driver not in max_laps:
                    max_laps[driver] = 0
                if lap < max_laps[driver]:
                    stats["late_corrected"] += 1
                    run_logger.warning(f"LATE EVENT SENT: {driver} Lap {lap} (Max seen: {max_laps[driver]})")
                max_laps[driver] = max(max_laps[driver], lap)

            try:
                # Handle malformed record possibly missing 'driver' for POST
                resp = requests.post(f"{SERVICE_URL}/ingest", json=record, timeout=2)
                if resp.status_code != 200:
                    stats["rejected"] += 1
                    run_logger.error(f"INGEST REJECTED: {resp.status_code} - {resp.text}")
            except Exception as e:
                stats["rejected"] += 1
                run_logger.error(f"INGEST EXCEPTION: {e}")
    finally:
        # Stop health polling
        stop_polling = True
        health_thread.join()

    # Final Summary
    summary = f"SUMMARY [{int(level*100)}% Chaos]: Sent: {stats['sent']}, Rejected: {stats['rejected']}, Late: {stats['late_corrected']}, Health Fails: {stats['health_failures']}"
    print(summary)
    run_logger.info(summary)
    return summary

if __name__ == "__main__":
    # service.log is locked by service.py, skipping removal
        
    all_summaries = []
    for level in CHAOS_LEVELS:
        try:
            summary = run_chaos_test(level)
            all_summaries.append(summary)
        except Exception as e:
            print(f"Failed run at {level}: {e}")

    print("\n" + "="*50)
    print("FINAL TEST HARNESS SUMMARY")
    print("="*50)
    for s in all_summaries:
        print(s)
