#!/usr/bin/env python3
"""
Sample a FIWARE Orion context broker for a fixed time window, compute
sensorMean (mean of all TimeInstant values) and the lag
dateModified - sensorMean, log everything to the terminal + a file,
and report p99 / mean / median at the end.

No third-party dependencies (stdlib only).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

# ----------------------------------------------------------------- helpers

def parse_duration(text: str) -> float:
    """'30m' -> 1800, '1h' -> 3600, '45' -> 45 (seconds)."""
    t = text.strip().lower()
    units = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    if t and t[-1] in units:
        return float(t[:-1]) * units[t[-1]]
    return float(t)


def parse_ts(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def iso(dt) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z" if dt else "-"


def fmt_seconds(sec) -> str:
    if sec is None:
        return "-"
    sign = "-" if sec < 0 else ""
    sec = abs(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{sign}{int(h)}h {int(m)}m {s:06.3f}s" if h else (f"{sign}{int(m)}m {s:06.3f}s" if m else f"{sign}{s:06.3f}s")


def percentile(data, p):
    """Linear-interpolation percentile."""
    s = sorted(data)
    if not s:
        return None
    k = (len(s) - 1) * p / 100.0
    f, c = math.floor(k), math.ceil(k)
    return s[int(k)] if f == c else s[f] + (s[c] - s[f]) * (k - f)


def fetch(url: str, entity_type: str, timeout: float):
    qs = "http://localhost:1026/v2/entities/urn%3Angsi-ld%3ASoilSensor%3A001?options=dateCreated%2CdateModified&metadata=*"
    headers = {
        "fiware-service": "fei",
        "fiware-servicepath": "/pel220",
        "Accept": "application/json"
    }
    req = urllib.request.Request(qs, headers=headers)

    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


# ----------------------------------------------------------------- sampling

def extract(entity: dict):
    """Return (time_instant_dt, date_modified_dt)."""
    ti = parse_ts((entity.get("TimeInstant") or {}).get("value") if isinstance(entity.get("TimeInstant"), dict) else None)
    if ti is None:                      # fall back to attribute metadata
        for name, attr in entity.items():
            if isinstance(attr, dict):
                ti = attr.get("metadata", {}).get("TimeInstant", {}).get("value")
                ti = parse_ts(ti)
                if ti:
                    break
    dm = parse_ts((entity.get("dateModified") or {}).get("value") if isinstance(entity.get("dateModified"), dict) else None)
    return ti, dm


class Logger:
    def __init__(self, path: str | None):
        self.fh = open(path, "a", encoding="utf-8") if path else None

    def log(self, msg: str, quiet: bool = False):
        if not quiet:
            print(msg, flush=True)
        if self.fh:
            self.fh.write(msg + "\n")
            self.fh.flush()

    def close(self):
        if self.fh:
            self.fh.close()


# ----------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="Orion sampling + dateModified - sensorMean statistics")
    ap.add_argument("--url", default="http://localhost:1026/ngsi-ld/v1/entities",
                    help="entities endpoint (default: NGSI-LD)")
    ap.add_argument("--type", default="WaterStation", help="entity type")
    ap.add_argument("--duration", default="30m", help="sampling window: e.g. 30m, 1h, 1800")
    ap.add_argument("--interval", type=float, default=5.0, help="seconds between polls")
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--out", default="orion_sample.log", help="text log file ('' for none)")
    ap.add_argument("--csv", default="orion_samples.csv", help="per-sample CSV ('' for none)")
    ap.add_argument("--no-dedupe", action="store_true",
                    help="record every poll even if the entity did not change")
    ap.add_argument("--quiet", action="store_true", help="only write to the file")
    args = ap.parse_args()

    window = parse_duration(args.duration)
    deadline = time.monotonic() + window
    logger = Logger(args.out or None)

    logger.log(f"# Orion sampler  url={args.url}  type={args.type}  "
               f"window={fmt_seconds(window)}  interval={args.interval}s  start={iso(datetime.now(timezone.utc))}")

    samples = []          # dicts: id, timeInstant, dateModified, lag
    seen = set()
    polls = errors = 0

    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            data = fetch(args.url, args.type, args.timeout)
            polls += 1
            if isinstance(data, dict):
                data = [data]
            for ent in data:
                ti, dm = extract(ent)
                if ti is None:
                    continue
                key = (ent.get("id"), iso(ti), iso(dm))
                if not args.no_dedupe and key in seen:
                    continue
                seen.add(key)
                samples.append({"id": ent.get("id"), "type": ent.get("type"),
                                "TimeInstant": ti, "dateModified": dm})
                logger.log(f"[poll {polls:>4}] {ent.get('id'):<40} TimeInstant={iso(ti)} "
                           f"dateModified={iso(dm)}", quiet=args.quiet)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError) as e:
            errors += 1
            logger.log(f"[poll {polls:>4}] ERROR: {e}", quiet=args.quiet)

        time.sleep(min(args.interval, max(0.0, deadline - time.monotonic())))

    logger.log(f"# sampling finished  polls={polls}  errors={errors}  samples={len(samples)}")

    if not samples:
        logger.log("No samples collected -- nothing to compute.")
        logger.close()
        return 1

    # ---- sensorMean: mean of every TimeInstant collected
    tis = [s["TimeInstant"] for s in samples]
    mean_epoch = sum(t.timestamp() for t in tis) / len(tis)
    sensor_mean = datetime.fromtimestamp(mean_epoch, timezone.utc)
    logger.log(f"sensorMean = {iso(sensor_mean)}   (mean of {len(tis)} TimeInstant values)")

    # ---- lag = dateModified - sensorMean
    lags = []
    for s in samples:
        if s["dateModified"] is None:
            continue
        lag = (s["dateModified"] - sensor_mean).total_seconds()
        s["lag_seconds"] = lag
        lags.append(lag)
        logger.log(f"  lag {s['id']:<40} = {lag:>14.3f} s  ({fmt_seconds(lag)})")

    # ---- per-sample CSV
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "type", "TimeInstant", "dateModified", "lag_seconds"])
            for s in samples:
                w.writerow([s["id"], s["type"], iso(s["TimeInstant"]),
                            iso(s["dateModified"]), f"{s.get('lag_seconds', ''):.3f}"])
        logger.log(f"# per-sample CSV written to {args.csv}")

    # ---- final statistics
    summary = []
    if lags:
        summary += [
            f"p99   = {percentile(lags, 99):>14.3f} s  ({fmt_seconds(percentile(lags, 99))})",
            f"mean  = {statistics.fmean(lags):>14.3f} s  ({fmt_seconds(statistics.fmean(lags))})",
            f"median= {statistics.median(lags):>14.3f} s  ({fmt_seconds(statistics.median(lags))})",
            f"min   = {min(lags):>14.3f} s",
            f"max   = {max(lags):>14.3f} s",
            f"stdev = {statistics.pstdev(lags):>14.3f} s",
            f"n     = {len(lags)}",
        ]
    else:
        summary.append("no dateModified values -> no lag statistics")

    logger.log("# ---- summary (dateModified - sensorMean) ----")
    for line in summary:
        logger.log(line)
    logger.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
