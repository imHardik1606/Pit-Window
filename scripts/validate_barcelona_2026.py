"""
validate_barcelona_2026.py
--------------------------
Feeds Barcelona 2026 data through PitStrategyModel lap-by-lap.
Checks: BaseTime sanity, d_init positivity, cliff detection, SC exclusion,
        recommendation at actual pit laps, cross-compound stint resets.

Run: python validate_barcelona_2026.py [DRIVER]
     default driver: NOR
"""
import json
import sys
import os

# Add backend directory to sys.path to find strategy_model
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../backend")))

from strategy_model import PitStrategyModel

DRIVER     = sys.argv[1] if len(sys.argv) > 1 else "NOR"
DATA_FILE  = os.path.abspath(os.path.join(os.path.dirname(__file__), "../data/race_data_2026_7.json"))
TOTAL_LAPS = 66
PIT_LOSS   = 19.0    # Barcelona pit lane ~18-20s
FUEL_BURN  = 0.05
LAP_MIN    = 73.0    # Barcelona flying lap floor (s)
LAP_MAX    = 90.0    # Barcelona lap ceiling (s)

ALL_COMPOUNDS = ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET")


def run():
    print("=" * 96)
    print("  Pit Window -- Barcelona 2026 Validation | Driver: %s" % DRIVER)
    print("=" * 96)

    with open(DATA_FILE) as f:
        all_records = json.load(f)["records"]

    laps = [r for r in all_records if r["driver"] == DRIVER]
    laps.sort(key=lambda x: x["lap_number"])

    if not laps:
        print("ERROR: driver %s not found. Available: %s" % (
            DRIVER, sorted(set(r["driver"] for r in all_records))))
        return

    pit_laps = [l["lap_number"] for l in laps if l.get("pit_in")]
    compounds_seen = sorted(set(l["compound"] for l in laps if l["compound"] in ALL_COMPOUNDS))
    print("\n  Actual pit laps : %s" % pit_laps)
    print("  Compounds seen  : %s" % compounds_seen)
    print("  Total laps      : %d\n" % len(laps))

    model = PitStrategyModel(pit_loss=PIT_LOSS, fuel_burn_rate=FUEL_BURN, total_laps=TOTAL_LAPS)

    hdr = (
        "  Lap  Age    Cmp   BaseTime  d_init  d_cliff  Thr  Cliff"
        "  EarlyX  ScX  CliffX  StayOut   PitNow  Delta(P-S)       Rec"
    )
    print(hdr)
    print("-" * len(hdr))

    sanity_fails  = []
    rec_at_pit    = {}
    neg_d_init    = []   # laps where floor clamp triggered
    prev_compound = None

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

        # Flag compound switches (stint resets)
        stint_switch = prev_compound is not None and compound != prev_compound
        prev_compound = compound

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
        ex   = diag.get("early_laps_excluded", 0)
        scx  = diag.get("sc_laps_excluded", 0)
        anx  = diag.get("anomaly_laps_excluded", 0)
        so   = rec_result.get("stay_out", 0.0)
        pn   = rec_result.get("pit_now",  0.0)
        dps  = pn - so
        rv   = rec_result.get("recommended", "?")
        lc   = "*" if rec_result.get("low_confidence") else " "
        bt_s = "%9.3f" % bt if bt is not None else "  fallback"

        n = min(laps_rem, 10)
        if n > 0:
            per_lap = so / n
            if not (LAP_MIN <= per_lap <= LAP_MAX):
                sanity_fails.append((lap_num, compound, per_lap))

        if pit_in:
            rec_at_pit[lap_num] = rv

        # Detect if floor clamp fired: d_init equals assumption exactly after enough laps
        # (rough heuristic: if laps_on_compound >= 5 and d_init == assumption constant)
        laps_on = diag.get("laps_on_compound", 0)
        assumption = model.coefficients.get(compound, {}).get("delta_initial", -1)
        if laps_on >= 5 and abs(di - assumption) < 1e-6:
            neg_d_init.append((lap_num, compound))

        pit_mark    = " <<PIT"       if pit_in      else ""
        switch_mark = " [NEW STINT]" if stint_switch else ""

        print(
            "  %3d  %3d  %6s  %s  %7.4f  %7.4f  %3d  %-5s  %5d  %3d  %5d  %8.2f  %8.2f  %+9.2f  %s%s%s%s"
            % (lap_num, tire_age, compound[:6], bt_s, di, dc, thr,
               str(clf), ex, scx, anx, so, pn, dps, lc, rv.rjust(9),
               pit_mark, switch_mark)
        )

    # -----------------------------------------------------------------------
    print("\n" + "=" * 96)
    print("  SUMMARY")
    print("=" * 96)
    print("\n  Actual pit laps         : %s" % pit_laps)
    print("  Model rec at pit laps   :")
    for ln, rv in rec_at_pit.items():
        match = "MATCH" if "pit" in rv else "MISS"
        print("    Lap %d --> '%s'  [%s]" % (ln, rv, match))
    if not rec_at_pit:
        print("    (no pit laps had usable lap_time)")

    if neg_d_init:
        # deduplicate — only report first occurrence per compound
        seen = set()
        print("\n  FLOOR CLAMP triggered (fitted slope was negative, assumption used):")
        for ln, cmp in neg_d_init:
            if cmp not in seen:
                print("    First triggered: Lap %d (%s)" % (ln, cmp))
                seen.add(cmp)
    else:
        print("\n  d_init floor clamp: not triggered (regression stayed positive throughout)")

    if sanity_fails:
        print("\n  SANITY FAILURES -- avg projected lap outside [%.0f, %.0f]s:" % (LAP_MIN, LAP_MAX))
        for ln, cmp, v in sanity_fails:
            print("    Lap %d (%s): %.3fs" % (ln, cmp, v))
    else:
        print("\n  Sanity check: all projected averages within [%.0f, %.0f]s" % (LAP_MIN, LAP_MAX))

    diag = model.diagnostics()
    print("\n  Final model state (%s):" % diag.get("compound", "?"))
    for k, v in diag.items():
        print("    %-28s: %s" % (k, v))
    print()


if __name__ == "__main__":
    run()
