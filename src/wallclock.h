/* SPDX-License-Identifier: Apache-2.0 */
/* freebell-bk7258: wall-clock helpers: civil dates, POSIX TZ rules (daylight saving), HTTP dates. */
/* Pure C (no SDK calls), so tools on the host compile and test it: sim/tests/test_wallclock.py.
 *
 * Time zone: a POSIX TZ string, the same rule glibc and every tzfile carry, e.g.
 *   CET-1CEST,M3.5.0,M10.5.0/3        Europe/Amsterdam, Berlin, Paris (UTC+1, summer UTC+2)
 *   GMT0BST,M3.5.0/1,M10.5.0          Europe/London
 *   EST5EDT,M3.2.0,M11.1.0            America/New_York
 *   AEST-10AEDT,M10.1.0,M4.1.0/3      Australia/Sydney (summer across the new year)
 *   IST-5:30                          Asia/Kolkata (no daylight saving)
 * Note the POSIX sign: the offset is hours WEST of UTC, so CET-1 is UTC+1. The last line of the
 * tzfile (/usr/share/zoneinfo/<Area/City>) is the string for that zone. A plain number ("60",
 * "-300") is the old `sd tz MIN` form: a fixed offset in minutes EAST of UTC, no daylight saving. */
#pragma once

#include <stdint.h>
#include <stdbool.h>

typedef struct {
	uint8_t m, w, d;   /* month 1-12, week 1-5 (5 = last), weekday 0-6 (0 = Sunday) */
	int32_t t;         /* local time of day of the change, seconds (may be negative or > 24 h) */
} wc_rule_t;

typedef struct {
	int32_t std_s;     /* offset east of UTC, seconds, outside daylight saving */
	int32_t dst_s;     /* offset east of UTC during daylight saving */
	bool has_dst;
	wc_rule_t start, end;
} wc_tz_t;

/* POSIX TZ string or a plain offset in minutes east; false (tz untouched) when it is not valid */
bool wc_tz_parse(const char *s, wc_tz_t *tz);
/* offset east of UTC in seconds at the UTC instant `utc` */
int32_t wc_tz_offset(const wc_tz_t *tz, uint32_t utc);

/* Unix seconds -> civil date and time (UTC; add the offset first for local time) */
void wc_civil(uint32_t secs, int *y, int *m, int *d, int *hh, int *mm, int *ss);
/* days since 1970-01-01 of a civil date (1970-01-01 .. 2106-02-07) */
uint32_t wc_days_from_civil(int y, int m, int d);
/* HTTP "Date:" value, IMF-fixdate ("Sun, 06 Nov 1994 08:49:37 GMT") -> Unix seconds */
bool wc_http_date(const char *s, uint32_t *epoch);
