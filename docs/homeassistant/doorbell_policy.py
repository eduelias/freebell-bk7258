#!/usr/bin/env python3
"""Write /config/www/doorbell/policy.json for the doorbell's boot-time policy pull (fw 0.25).

Run by shell_command.doorbell_policy_write inside the Home Assistant core container with the
helper states as arguments (in this order):

  doorbell_policy.py VOLUME PIR_SENS PIR_WAKE DAY_MIN NIGHT_MIN DARK_MV NIGHT_LIGHT

Values are what HA's templates render: numbers ("60.0"), "0"/"1"/"2", "on"/"off". The file is a
flat JSON object with the keys the firmware whitelists (policy.c) plus "rev" = the write time as
a Unix timestamp, so the boot report's policy_rev shows which file the device applied. Written
atomically (tmp + rename), world-readable so HA serves it at /local/doorbell/policy.json.

fw 0.34: "tz" = Home Assistant's own time zone as a POSIX TZ rule (daylight saving included), taken
from the last line of the zone's tzfile; the device uses it for local time. DOORBELL_TZ overrides it
(a POSIX rule, or minutes east of UTC); an empty DOORBELL_TZ leaves the key out.
"""
import json
import os
import sys
import time
import zoneinfo

OUT = os.environ.get("DOORBELL_POLICY_FILE", "/config/www/doorbell/policy.json")
DAY_START = os.environ.get("DOORBELL_DAY_START", "07:00")
DAY_END = os.environ.get("DOORBELL_DAY_END", "22:00")


def num(s, lo, hi, default):
    try:
        v = int(float(s))
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v))


def flag(s, default):
    s = str(s).strip().lower()
    return 1 if s in ("on", "1", "true") else 0 if s in ("off", "0", "false") else default


def ha_time_zone(config="/config"):
    """The IANA zone set in Home Assistant (Settings > System > General)."""
    try:
        with open(os.path.join(config, ".storage", "core.config")) as f:
            return json.load(f)["data"]["time_zone"]
    except (OSError, ValueError, KeyError):
        return None


def posix_tz(key):
    """The POSIX TZ rule at the end of the zone's tzfile (TZif version 2+), or None."""
    paths = [os.path.join(base, key) for base in zoneinfo.TZPATH]
    try:
        import importlib.resources
        paths.append(str(importlib.resources.files("tzdata").joinpath("zoneinfo", *key.split("/"))))
    except (ImportError, ModuleNotFoundError):
        pass
    for path in paths:
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            continue
        if data[:4] == b"TZif" and data[4:5] >= b"2":
            rule = data.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode("ascii", "replace")
            return rule if rule and len(rule) < 48 else None
    return None


def main(argv):
    if len(argv) != 7:
        sys.exit("usage: doorbell_policy.py VOLUME PIR_SENS PIR_WAKE DAY_MIN NIGHT_MIN DARK_MV NIGHT_LIGHT")
    volume, pir_sens, pir_wake, day_min, night_min, dark_mv, night_light = argv
    policy = {
        "rev": int(time.time()),
        "day_start": DAY_START,
        "day_end": DAY_END,
        "day_min": num(day_min, 1, 1440, 15),
        "night_min": num(night_min, 1, 1440, 60),
        "wake_pir": flag(pir_wake, 1),
        "pir_sens": num(pir_sens, 0, 2, 0),
        "dark_mv": num(dark_mv, 100, 4000, 1400),
        "volume": num(volume, 0, 100, 100),
        "night_auto": flag(night_light, 1),
    }
    tz = os.environ.get("DOORBELL_TZ")
    if tz is None:
        zone = ha_time_zone()
        tz = posix_tz(zone) if zone else None
    if tz:
        policy["tz"] = tz
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(policy, f, separators=(",", ":"))
        f.write("\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)
    print(json.dumps(policy))


if __name__ == "__main__":
    main(sys.argv[1:])
