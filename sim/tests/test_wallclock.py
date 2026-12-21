"""src/wallclock.c on the host: time-zone rules against the tz database, HTTP dates, civil dates.

The firmware's own C is compiled here with the host compiler (the file has no SDK calls), so this
tests the code that runs on the doorbell, not a model of it.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import random
import shutil
import subprocess
import zoneinfo

import pytest

from conftest import REPO

HARNESS = r"""
#include <stdio.h>
#include <string.h>
#include "wallclock.h"
int main(void)
{
	char cmd[8], arg[128];
	unsigned long v;
	while (scanf("%7s %127s %lu", cmd, arg, &v) == 3) {
		wc_tz_t tz;
		if (!strcmp(cmd, "off")) {
			if (!wc_tz_parse(arg, &tz)) { printf("invalid\n"); continue; }
			printf("%ld\n", (long)wc_tz_offset(&tz, (uint32_t)v));
		} else if (!strcmp(cmd, "civil")) {
			int y, m, d, hh, mm, ss;
			wc_civil((uint32_t)v, &y, &m, &d, &hh, &mm, &ss);
			printf("%04d-%02d-%02d %02d:%02d:%02d %lu\n", y, m, d, hh, mm, ss, (unsigned long)wc_days_from_civil(y, m, d));
		}
	}
	return 0;
}
"""


@pytest.fixture(scope="module")
def wc(tmp_path_factory):
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        pytest.skip("no C compiler")
    d = tmp_path_factory.mktemp("wc")
    (d / "h.c").write_text(HARNESS)
    exe = d / "wc"
    subprocess.run([cc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", str(REPO / "src"), str(REPO / "src" / "wallclock.c"),
                    str(d / "h.c"), "-o", str(exe)], check=True)

    def run(lines: list[str]) -> list[str]:
        return subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout.split("\n")[:-1]
    return run


def posix_tz(key: str) -> str:
    """The POSIX TZ string at the end of the zone's tzfile (what the HA policy writer sends)."""
    for base in zoneinfo.TZPATH:
        try:
            data = open("%s/%s" % (base, key), "rb").read()
        except OSError:
            continue
        if data[4:5] >= b"2":
            return data.rstrip(b"\n").rsplit(b"\n", 1)[1].decode()
    pytest.skip("no TZif2 file for %s" % key)


# zones whose tz rule is the POSIX string from 2027 on (Casablanca and similar keep explicit transitions)
ZONES = ["Europe/Amsterdam", "Europe/London", "America/New_York", "America/Sao_Paulo", "Australia/Sydney",
         "Australia/Lord_Howe", "Asia/Kolkata", "Pacific/Chatham", "America/Nuuk", "Pacific/Auckland",
         "America/Santiago", "Asia/Tehran", "UTC"]


@pytest.mark.parametrize("key", ZONES)
def test_offsets_match_the_tz_database(wc, key):
    tz, rule = zoneinfo.ZoneInfo(key), posix_tz(key)
    rnd = random.Random(key)
    t0, t1 = int(dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc).timestamp()), int(dt.datetime(2037, 12, 31, tzinfo=dt.timezone.utc).timestamp())
    times = [rnd.randrange(t0, t1) for _ in range(3000)]
    # every transition 2027-2037 and one second either side of it
    prev, t = None, t0
    while t < t1:
        off = dt.datetime.fromtimestamp(t, tz).utcoffset()
        if prev is not None and off != prev:
            lo, hi = t - 1800, t
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if dt.datetime.fromtimestamp(mid, tz).utcoffset() == prev:
                    lo = mid
                else:
                    hi = mid
            times += [hi - 1, hi, hi + 1]
        prev, t = off, t + 1800
    got = wc(["off %s %d" % (rule, s) for s in times])
    want = [str(int(dt.datetime.fromtimestamp(s, tz).utcoffset().total_seconds())) for s in times]
    bad = [(s, g, w) for s, g, w in zip(times, got, want) if g != w]
    assert not bad, "%s (%s): %d of %d wrong, e.g. %s" % (key, rule, len(bad), len(times), bad[:3])


def test_plain_minutes_and_invalid_strings(wc):
    lines = ["off 60 0", "off -300 0", "off 0 0", "off +330 0",
             "off CET-1CEST 0", "off CET 0", "off CET-1CEST,M3.5.0 0", "off CET-1CEST,J60,J300 0", "off 2000 0",
             "off CET-1CEST,M13.5.0,M10.5.0 0", "off CET-1x 0", "off <+05>-5 0"]
    assert wc(lines) == ["3600", "-18000", "0", "19800",
                         "invalid", "invalid", "invalid", "invalid", "invalid",
                         "invalid", "invalid", "18000"]


def test_civil_and_days_from_civil(wc):
    rnd = random.Random(1)
    secs = [0, 86399, 86400, 951782400, 4107542399, 2 ** 32 - 1] + [rnd.randrange(0, 2 ** 32) for _ in range(2000)]
    for s, line in zip(secs, wc(["civil x %d" % s for s in secs])):
        want = dt.datetime.fromtimestamp(s, dt.timezone.utc)
        assert line == "%s %d" % (want.strftime("%Y-%m-%d %H:%M:%S"), s // 86400), s


def test_http_date():
    """wc_http_date through the firmware's parser, against Python's formatter (via a second tiny harness)."""
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        pytest.skip("no C compiler")
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        Path(d, "h.c").write_text(r"""
#include <stdio.h>
#include <string.h>
#include "wallclock.h"
int main(void) { char l[96]; while (fgets(l, sizeof l, stdin)) { uint32_t e; l[strcspn(l, "\n")] = 0;
  if (wc_http_date(l, &e)) printf("%lu\n", (unsigned long)e); else printf("invalid\n"); } return 0; }""")
        subprocess.run([cc, "-std=c99", "-Wall", "-Werror", "-I", str(REPO / "src"), str(REPO / "src" / "wallclock.c"),
                        str(Path(d, "h.c")), "-o", str(Path(d, "h"))], check=True)
        rnd = random.Random(2)
        secs = [rnd.randrange(1600000000, 4000000000) for _ in range(500)]
        lines = [email.utils.formatdate(s, usegmt=True) for s in secs]
        lines += ["Mon, 21 Dec 2026 10:19:38 GMT", "Monday, 21-Dec-26 10:19:38 GMT", "Mon, 21 Dec 2026 10:19:38 +0100", "", "garbage"]
        out = subprocess.run([str(Path(d, "h"))], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout.split()
    assert out[:500] == [str(s) for s in secs]
    assert out[500:] == ["1797848378", "invalid", "invalid", "invalid", "invalid"]


@pytest.mark.parametrize("key", ZONES)
def test_the_simulator_port_agrees(key):
    """sim/virtual_doorbell.py's tz_offset_min() (a Python port) against the same tz database."""
    from conftest import SIM, load_module
    vdb = load_module("virtual_doorbell", SIM)
    tz, rule = zoneinfo.ZoneInfo(key), posix_tz(key)
    rnd = random.Random(key + "sim")
    for s in (rnd.randrange(1800000000, 2150000000) for _ in range(500)):
        assert vdb.tz_offset_min(rule, s) * 60 == int(dt.datetime.fromtimestamp(s, tz).utcoffset().total_seconds()), (key, s)
