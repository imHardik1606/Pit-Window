"""
validate_real_race.py  --  2023 Monaco GP offline validation
ASCII-only output for Windows cp1252 terminal compatibility.
"""
import json
import os
import sys

# Add backend directory to sys.path to find strategy_model
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from strategy_model import PitStrategyModel

DRIVER      = "VER"
TOTAL_LAPS  = 78
PIT_LOSS    = 24.5
FUEL_BURN   = 0.05
MONACO_MIN  = 80.0
MONACO_MAX  = 100.0

ALL_COMPOUNDS = ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET")
EXTRA_COMPOUNDS = {
    "INTERMEDIATE": {"delta_initial": 0.120, "delta_cliff": 0.600, "threshold": 10},
    "WET":          {"delta_initial": 0.200, "delta_cliff": 1.000, "threshold":  6},
}


def run_validation():
    print("=" * 92)
    print("  Pit Window -- Real Race Validation | 2023 Monaco GP | Driver: %s" % DRIVER)
    print("=" * 92)

    data_file = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/race_data_2023_6.json"))
    with open(data_file) as f:
        all_records = json.load(f)["records"]

    laps = [r for r in all_records if r["driver"] == DRIVER]
    laps.sort(key=lambda x: x["lap_number"])

    pit_laps = [l["lap_number"] for l in laps if l.get("pit_in")]
    print("\n  Actual pit laps : %s" % pit_laps)
    print("  Total laps      : %d" % len(laps))
    print("  Compounds seen  : %s\n" % sorted(set(l["compound"] for l in laps)))

    model = PitStrategyModel(pit_loss=PIT_LOSS, fuel_burn_rate=FUEL_BURN, total_laps=TOTAL_LAPS)
    for cmp, coefs in EXTRA_COMPOUNDS.items():
        if cmp not in model.coefficients:
            model.coefficients[cmp] = coefs

    hdr = (
        "  Lap  Age    Cmp   BaseTime  d_init  d_cliff  Thr  Cliff "
        " StayOut   PitNow  Delta(P-S)       Rec"
    )
    print(hdr)
    print("-" * len(hdr))

    sanity_fails = []
    rec_at_pit   = {}

    for lap in laps:
        lap_num  = lap["lap_number"]
        lap_time = lap.get("lap_time")
        compound = lap.get("compound", "")
        tire_age = lap.get("tire_age", 0)
        pit_in   = lap.get("pit_in", False)
        laps_rem = TOTAL_LAPS - lap_num

        if lap_time is None or lap_time <= 0:
            print("  [SKIP] Lap %d: null/zero lap_time" % lap_num)
            continue
        if compound not in ALL_COMPOUNDS:
            print("  [SKIP] Lap %d: unknown compound '%s'" % (lap_num, compound))
            continue
        if laps_rem < 1:
            continue

        model.update(lap)

        try:
            rec_result = model.recommend(laps_rem)
        except AssertionError as e:
            print("  [ASSERT] Lap %d: %s" % (lap_num, e))
            continue
        except Exception as e:
            print("  [ERROR]  Lap %d: %s" % (lap_num, e))
            continue

        diag = model.diagnostics()
        bt   = diag.get("base_time")
        di   = diag.get("delta_initial", 0.0)
        dc   = diag.get("delta_cliff",   0.0)
        thr  = diag.get("threshold",     0)
        clf  = diag.get("cliff_detected", False)
        so   = rec_result.get("stay_out", 0.0)
        pn   = rec_result.get("pit_now",  0.0)
        dps  = pn - so
        rv   = rec_result.get("recommended", "?")
        lc   = "*" if rec_result.get("low_confidence") else " "
        pit_mark = " <<PIT" if pit_in else ""
        bt_s = "%9.3f" % bt if bt is not None else "  fallback"

        n = min(laps_rem, 10)
        if n > 0:
            per_lap = so / n
            if not (MONACO_MIN <= per_lap <= MONACO_MAX):
                sanity_fails.append((lap_num, compound, per_lap))

        if pit_in:
            rec_at_pit[lap_num] = rv

        print(
            "  %3d  %3d  %6s  %s  %7.4f  %7.4f  %3d  %-5s  %8.2f  %8.2f  %+9.2f  %s%s%s"
            % (lap_num, tire_age, compound[:6], bt_s, di, dc, thr,
               str(clf), so, pn, dps, lc, rv.rjust(9), pit_mark)
        )

    print("\n" + "=" * 92)
    print("  SUMMARY")
    print("=" * 92)
    print("\n  Actual pit laps          : %s" % pit_laps)
    print("  Model rec at pit lap(s)  :")
    for ln, rv in rec_at_pit.items():
        print("    Lap %d --> '%s'" % (ln, rv))
    if not rec_at_pit:
        print("    (no pit laps had usable lap_time)")

    print()
    if sanity_fails:
        print("  SANITY FAILURES -- avg projected lap time outside [%.0f, %.0f]s:" % (MONACO_MIN, MONACO_MAX))
        for ln, cmp, v in sanity_fails:
            print("    Lap %d (%s): avg projected = %.3fs" % (ln, cmp, v))
    else:
        print("  OK  -- all projected lap averages within [%.0f, %.0f]s" % (MONACO_MIN, MONACO_MAX))

    diag = model.diagnostics()
    print("\n  Final model state (%s):" % diag.get("compound", "?"))
    for k, v in diag.items():
        print("    %-28s: %s" % (k, v))
    print()


if __name__ == "__main__":
    run_validation()
