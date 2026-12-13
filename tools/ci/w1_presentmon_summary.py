"""Summarize locally captured Q03 frame intervals without a new capture or network."""
import argparse
import csv
import json
import math
from pathlib import Path


def number(raw):
    try:
        value = float(raw)
        return value if math.isfinite(value) else None
    except (TypeError, ValueError):
        return None


def intervals(samples, source, budget):
    ordered = sorted(samples)

    def nearest_rank(percentile):
        return ordered[math.ceil(len(ordered) * percentile / 100) - 1] if ordered else None

    return {
        "source_column": source,
        "samples": len(ordered),
        "p50": nearest_rank(50),
        "p95": nearest_rank(95),
        "p99": nearest_rank(99),
        "max": ordered[-1] if ordered else None,
        "over_budget": sum(value > budget for value in ordered) if budget is not None and ordered else None,
    }


def summarize(stream, *, pid, swap_chain=None, start_ms=None, end_ms=None, frame_budget_ms=None):
    if pid <= 0:
        raise ValueError("the process ID must be positive")
    if frame_budget_ms is not None and (not math.isfinite(frame_budget_ms) or frame_budget_ms <= 0):
        raise ValueError("frame budget must be a positive finite number of milliseconds")
    bounded = start_ms is not None or end_ms is not None
    if bounded and (start_ms is None or end_ms is None or not math.isfinite(start_ms) or
                    not math.isfinite(end_ms) or start_ms < 0 or end_ms <= start_ms):
        raise ValueError("supply both start and end in milliseconds, with 0 <= start < end")

    table = csv.DictReader(stream)
    fields = table.fieldnames or []
    if len(set(fields)) != len(fields) or not {"ProcessID", "SwapChainAddress"}.issubset(fields):
        raise ValueError("expected unambiguous PresentMon ProcessID and SwapChainAddress columns")
    if "MsBetweenPresents" not in fields and not {"DisplayedTime", "MsBetweenDisplayChange"}.intersection(fields):
        raise ValueError("no supported PresentMon present or display interval column")
    if bounded and "CPUStartQPCTime" not in fields:
        raise ValueError("the selected window requires CPUStartQPCTime from --qpc_time_ms; raw ticks are not milliseconds")

    present_key = "MsBetweenPresents" if "MsBetweenPresents" in fields else None
    display_key = next((key for key in ("DisplayedTime", "MsBetweenDisplayChange") if key in fields), None)
    chains = set()
    selected = 0
    present = []
    displayed = []
    explicit_outcomes = hidden = modern_na = 0
    for row in table:
        process = (row.get("ProcessID") or "").strip()
        if process != str(pid):
            continue
        chain = (row.get("SwapChainAddress") or "").strip().casefold()
        if not chain:
            raise ValueError("target process has a row with unknown swap chain")
        chains.add(chain)
        if swap_chain is not None and chain != swap_chain.strip().casefold():
            continue
        if bounded:
            stamp = number(row.get("CPUStartQPCTime"))
            if stamp is None:
                raise ValueError("selected swap chain has a missing or invalid CPUStartQPCTime")
            if not start_ms <= stamp < end_ms:
                continue

        selected += 1
        queued = number(row.get(present_key))
        if queued is not None and queued > 0:
            present.append(queued)
        duration_text = row.get(display_key) or ""
        on_screen = number(duration_text)
        dropped = (row.get("Dropped") or "").strip()
        if on_screen is not None and on_screen > 0 and dropped != "1":
            displayed.append(on_screen)
        if dropped in {"0", "1"}:
            explicit_outcomes += 1
            hidden += dropped == "1"
        elif display_key == "DisplayedTime" and duration_text.strip().casefold() == "na":
            modern_na += 1

    if swap_chain is None and len(chains) > 1:
        raise ValueError("multiple swap chains for this process; choose one with --swap-chain")
    if not selected:
        raise ValueError("no rows for this process, swap chain and time window")
    if explicit_outcomes:
        known = explicit_outcomes
    elif display_key == "DisplayedTime" and displayed:
        # NA means not displayed when display data is actually available.
        # Do not report an all-NA trace as 100% dropped: capability is unproven.
        known = len(displayed) + modern_na
        hidden = modern_na
    else:
        known = 0
    return {
        "rows": selected,
        "frame_budget_ms": frame_budget_ms,
        "window_qpc_ms": [start_ms, end_ms] if bounded else None,
        "present_interval_ms": intervals(present, present_key, frame_budget_ms),
        "display_duration_ms": intervals(displayed, display_key, frame_budget_ms),
        "not_displayed_known_rows": known,
        "not_displayed_rows": hidden if known else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Local PresentMon CSV, with display tracking enabled for display timings.")
    parser.add_argument("--pid", required=True, type=int, help="Process ID printed by the W1 graphics baseline.")
    parser.add_argument("--swap-chain", help="Required when the chosen process has multiple present streams.")
    parser.add_argument("--start-ms", type=float, help="Optional inclusive CPUStartQPCTime boundary.")
    parser.add_argument("--end-ms", type=float, help="Optional exclusive CPUStartQPCTime boundary.")
    parser.add_argument("--frame-budget-ms", type=float, help="Optional reference threshold in milliseconds.")
    args = parser.parse_args()
    try:
        with args.capture.open(encoding="utf-8-sig", newline="") as stream:
            report = summarize(stream, pid=args.pid, swap_chain=args.swap_chain,
                               start_ms=args.start_ms, end_ms=args.end_ms, frame_budget_ms=args.frame_budget_ms)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
