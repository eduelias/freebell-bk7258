#!/usr/bin/env python3
"""Score movement inside the doorbell's "own lot" zone (log-only prototype, 2026-10-12).

Run by shell_command.doorbell_zone_score inside the Home Assistant core container after a PIR
motion (or a ring, as ground truth):

  doorbell_zone.py TAG          TAG = motion | ring | manual

The PIR only says "something warm moved", not where. This grabs FRAMES snapshots from the device
(GET /snapshot.jpg, which waits for the exposure settle gate after a cold wake), turns each into a
small grey image and measures, between consecutive distinct frames, the share of zone pixels whose
brightness changed by more than THRESH levels (after removing the global exposure shift). zone_max
is the best pair: high = something moved on the drive, low = the trigger was elsewhere (street).
Outside-the-zone movement is reported next to it for context.

Prints one JSON line (HA's response_variable stdout), appends a CSV row and keeps the frames plus
a diff mask of the best pair in /media/doorbell_zone/ (auth-protected, unlike /config/www) for
KEEP_DAYS days, so the threshold can be tuned on real cars and visitors before it moves into the
firmware. Needs Pillow only.
"""
import csv
import glob
import hashlib
import io
import json
import os
import sys
import time
import urllib.request

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

URL = os.environ.get("DOORBELL_SNAPSHOT_URL", "http://<device-ip>:8080/snapshot.jpg")
OUT = os.environ.get("DOORBELL_ZONE_DIR", "/media/doorbell_zone")
FRAMES = 5
INTERVAL_S = 0.5
SIZE = (160, 128)    # 2026-11-09: fw 0.30 reads the full 1280x1024 sensor (5:4); was (160, 90) for the 1280x720 crop
THRESH = 25          # grey levels (0-255) on the blurred small image
KEEP_DAYS = 7
# "own lot" = the drive with the parked cars up to where the paving meets the street (x, y as fractions of
# the frame). Recalibrated 2026-10-17 after the doorbell fell off the wall (10-14) and was remounted:
# calibrated on frames of the author's own drive (recalibrate for yours),
# on the 1280x720 frame the firmware read from the TOP of the sensor then:
#   [(0, 1.0), (0, 0.903), (0.289, 0.872), (0.391, 0.892), (0.508, 0.892), (0.68, 0.872), (0.68, 1.0)]
# 2026-11-09: fw 0.30 reads all 1024 rows (`cam fov full`): the frame is the old one plus 304 rows below it, so
# the far edge of the lot keeps its pixel row (y * 720 / 1024) and the zone now runs down to the bottom of the
# frame (the paving in front of the door is own lot too). Geometric remap, not a new calibration photo.
ZONE = [(0, 1.0), (0, 0.635), (0.289, 0.613), (0.391, 0.627), (0.508, 0.627), (0.68, 0.613), (0.68, 1.0)]


def grab():
    with urllib.request.urlopen(URL, timeout=8) as r:
        return r.read()


def small(jpeg):
    im = Image.open(io.BytesIO(jpeg)).convert("L").resize(SIZE, Image.BOX)
    return im.filter(ImageFilter.GaussianBlur(1))


def zone_mask():
    m = Image.new("L", SIZE, 0)
    ImageDraw.Draw(m).polygon([(x * (SIZE[0] - 1), y * (SIZE[1] - 1)) for x, y in ZONE], fill=255)
    return m


def changed_pct(a, b, mask):
    """% of mask pixels changed by > THRESH between a and b, b shifted to a's mean brightness."""
    shift = ImageStat.Stat(a, mask).mean[0] - ImageStat.Stat(b, mask).mean[0]
    b = b.point(lambda v: max(0, min(255, int(v + shift))))
    hit = ImageChops.difference(a, b).point(lambda v: 255 if v > THRESH else 0)
    n = ImageStat.Stat(mask).sum[0] / 255
    return 100.0 * ImageStat.Stat(hit, mask).sum[0] / 255 / max(n, 1), hit


def prune():
    cut = time.time() - KEEP_DAYS * 86400
    for f in glob.glob(os.path.join(OUT, "*.jpg")) + glob.glob(os.path.join(OUT, "*.png")):
        if os.path.getmtime(f) < cut:
            os.remove(f)


def main(argv):
    tag = argv[0] if argv else "manual"
    t0 = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    os.makedirs(OUT, exist_ok=True)
    res = {"tag": tag, "ts": stamp, "ok": False}
    jpegs, seen, errors = [], set(), 0
    for i in range(FRAMES):
        if i:
            time.sleep(INTERVAL_S)
        try:
            j = grab()
        except Exception as e:   # device asleep / busy: score what we have
            errors += 1
            res["error"] = str(e)[:80]
            if "503" not in str(e):
                continue
            time.sleep(0.3)      # 503 = camera still opening after the wake; the first frame matters most
            try:
                j = grab()
            except Exception:
                continue
        h = hashlib.sha1(j).digest()
        if h not in seen:        # /snapshot.jpg can hand out the same frame twice
            seen.add(h)
            jpegs.append(j)
    res["frames"] = len(jpegs)
    res["errors"] = errors
    if len(jpegs) >= 2:
        zm = zone_mask()
        om = ImageChops.invert(zm)
        ims = [small(j) for j in jpegs]
        zone, outside, best = [], [], (-1, None)
        for a, b in zip(ims, ims[1:]):
            z, hit = changed_pct(a, b, zm)
            o, _ = changed_pct(a, b, om)
            zone.append(round(z, 2))
            outside.append(round(o, 2))
            if z > best[0]:
                best = (z, hit)
        res.update(ok=True, zone=zone, outside=outside, zone_max=max(zone), outside_max=max(outside),
                   luma=round(ImageStat.Stat(ims[-1], zm).mean[0], 1))   # zone brightness: ~20 = night, too dark to judge
        Image.merge("RGB", (best[1], zm.point(lambda v: v // 3), Image.new("L", SIZE, 0))).resize(
            (640, 360), Image.NEAREST).save(os.path.join(OUT, f"{stamp}_{tag}_diff.png"))
    for i, j in enumerate(jpegs):
        with open(os.path.join(OUT, f"{stamp}_{tag}_{i}.jpg"), "wb") as f:
            f.write(j)
    res["ms"] = int((time.time() - t0) * 1000)
    log = os.path.join(OUT, "log.csv")
    new = not os.path.exists(log)
    with open(log, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["ts", "tag", "frames", "zone_max", "outside_max", "zone", "outside", "ms", "error", "luma"])
        w.writerow([stamp, tag, res["frames"], res.get("zone_max", ""), res.get("outside_max", ""),
                    " ".join(map(str, res.get("zone", []))), " ".join(map(str, res.get("outside", []))),
                    res["ms"], res.get("error", ""), res.get("luma", "")])
    prune()
    print(json.dumps(res))


if __name__ == "__main__":
    main(sys.argv[1:])
