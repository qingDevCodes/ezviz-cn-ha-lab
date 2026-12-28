"""Offline ffprobe JSON checker. Never echo input, filenames or metadata."""
import json
import math
import sys


def inspect_frames(report):
    if not isinstance(report, dict) or not isinstance(report.get("frames"), list):
        raise ValueError
    times = []
    for frame in report["frames"]:
        if not isinstance(frame, dict):
            raise ValueError
        if frame.get("media_type") != "video":
            continue
        raw = frame.get("best_effort_timestamp_time")
        if type(raw) not in (str, int, float):
            raise ValueError
        stamp = float(raw)
        if not math.isfinite(stamp):
            raise ValueError
        times.append(stamp)
    gaps = [b - a for a, b in zip(times, times[1:])]
    span = times[-1] - times[0] if times else 0
    if not math.isfinite(span) or any(not math.isfinite(g) for g in gaps):
        raise ValueError
    ok = len(times) >= 10 and span >= 2 and all(0 < g <= 1 for g in gaps)
    return {"frames": len(times), "span_s": round(span, 4),
            "max_gap_s": round(max([0] + gaps), 4), "continuous": ok}


def main():
    try:
        result = inspect_frames(json.load(sys.stdin))
    except (ValueError, OverflowError, RecursionError):
        print("Invalid frame report", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0 if result["continuous"] else 1


if __name__ == "__main__":
    sys.exit(main())
