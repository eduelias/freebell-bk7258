/* SPDX-License-Identifier: Apache-2.0 */
/* freebell-bk7258: wall-clock helpers (see wallclock.h). No SDK calls: also built on the host for tests. */
#include "wallclock.h"
#include <string.h>

/* Howard Hinnant's civil_from_days, 32-bit (no intermediate wraps for any uint32 second: formal/Civil.lean) */
void wc_civil(uint32_t secs, int *y, int *m, int *d, int *hh, int *mm, int *ss)
{
	uint32_t days = secs / 86400, rem = secs % 86400;
	uint32_t z = days + 719468;
	uint32_t era = z / 146097;
	uint32_t doe = z - era * 146097;
	uint32_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
	uint32_t yy = yoe + era * 400;
	uint32_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
	uint32_t mp = (5 * doy + 2) / 153;

	*hh = (int)(rem / 3600);
	*mm = (int)((rem % 3600) / 60);
	*ss = (int)(rem % 60);
	*d = (int)(doy - (153 * mp + 2) / 5 + 1);
	*m = (int)(mp < 10 ? mp + 3 : mp - 9);
	*y = (int)(yy + (*m <= 2 ? 1 : 0));
}

/* the inverse (days_from_civil) */
uint32_t wc_days_from_civil(int y, int m, int d)
{
	uint32_t yy = (uint32_t)(y - (m <= 2)), era = yy / 400, yoe = yy - era * 400;
	uint32_t doy = (153 * (uint32_t)(m > 2 ? m - 3 : m + 9) + 2) / 5 + (uint32_t)d - 1;
	uint32_t doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;

	return era * 146097 + doe - 719468;
}

/* ---- POSIX TZ ---- */

static bool num(const char **p, int32_t *out, int max_digits)
{
	int32_t v = 0;
	int n = 0;

	while (**p >= '0' && **p <= '9' && n < max_digits) {
		v = v * 10 + (*(*p)++ - '0');
		n++;
	}
	*out = v;
	return n > 0;
}

/* [+-]hh[:mm[:ss]] -> seconds (sign kept as written) */
static bool hms(const char **p, int32_t *out, int32_t max_h)
{
	int32_t h, mi = 0, s = 0, sign = 1;

	if (**p == '+' || **p == '-')
		sign = *(*p)++ == '-' ? -1 : 1;
	if (!num(p, &h, 3) || h > max_h)
		return false;
	if (**p == ':') {
		(*p)++;
		if (!num(p, &mi, 2) || mi > 59)
			return false;
		if (**p == ':') {
			(*p)++;
			if (!num(p, &s, 2) || s > 59)
				return false;
		}
	}
	*out = sign * (h * 3600 + mi * 60 + s);
	return true;
}

/* a zone name: 3+ letters, or <...> with letters, digits, + and - */
static bool name(const char **p)
{
	const char *s = *p;

	if (*s == '<') {
		while (*++s && *s != '>')
			if (!((*s >= 'A' && *s <= 'Z') || (*s >= 'a' && *s <= 'z') || (*s >= '0' && *s <= '9') || *s == '+' || *s == '-'))
				return false;
		if (*s != '>' || s - *p < 4)
			return false;
		*p = s + 1;
		return true;
	}
	while ((*s >= 'A' && *s <= 'Z') || (*s >= 'a' && *s <= 'z'))
		s++;
	if (s - *p < 3)
		return false;
	*p = s;
	return true;
}

/* ,Mm.w.d[/time]; shortcut: the Jn and n day forms are refused (no zone in today's tz database uses them) */
static bool rule(const char **p, wc_rule_t *r)
{
	int32_t m, w, d;

	if (*(*p)++ != ',' || *(*p)++ != 'M')
		return false;
	if (!num(p, &m, 2) || m < 1 || m > 12 || *(*p)++ != '.' || !num(p, &w, 1) || w < 1 || w > 5
	    || *(*p)++ != '.' || !num(p, &d, 1) || d > 6)
		return false;
	r->m = (uint8_t)m;
	r->w = (uint8_t)w;
	r->d = (uint8_t)d;
	r->t = 2 * 3600;   /* POSIX default 02:00 */
	if (**p == '/') {
		(*p)++;
		if (!hms(p, &r->t, 167))
			return false;
	}
	return true;
}

bool wc_tz_parse(const char *s, wc_tz_t *tz)
{
	const char *p = s;
	wc_tz_t t = {0};
	int32_t v;

	if (!s || !*s)
		return false;
	/* the old `sd tz MIN` form: minutes east of UTC */
	if (*p == '-' || *p == '+' || (*p >= '0' && *p <= '9')) {
		int32_t sign = 1;
		if (*p == '-' || *p == '+')
			sign = *p++ == '-' ? -1 : 1;
		if (!num(&p, &v, 4) || *p || v > 14 * 60)
			return false;
		tz->std_s = tz->dst_s = sign * v * 60;
		tz->has_dst = false;
		return true;
	}
	if (!name(&p) || !hms(&p, &v, 24))
		return false;
	t.std_s = t.dst_s = -v;   /* POSIX counts west */
	if (*p) {
		if (!name(&p))
			return false;
		t.dst_s = t.std_s + 3600;
		if (*p && *p != ',') {
			if (!hms(&p, &v, 24))
				return false;
			t.dst_s = -v;
		}
		/* shortcut: a DST name without rules is refused (POSIX leaves the rule to the implementation) */
		if (!rule(&p, &t.start) || !rule(&p, &t.end) || *p)
			return false;
		t.has_dst = true;
	}
	*tz = t;
	return true;
}

/* day number (since 1970-01-01) of the w-th weekday d of month m in year y (w = 5: the last one) */
static int32_t rule_day(int y, const wc_rule_t *r)
{
	int32_t first = (int32_t)wc_days_from_civil(y, r->m, 1);
	int32_t next = (int32_t)(r->m == 12 ? wc_days_from_civil(y + 1, 1, 1) : wc_days_from_civil(y, r->m + 1, 1));
	int32_t wd1 = (first + 4) % 7;   /* 1970-01-01 was a Thursday */
	int32_t day = first + (r->d - wd1 + 7) % 7 + 7 * (r->w - 1);

	while (day >= next)
		day -= 7;
	return day;
}

int32_t wc_tz_offset(const wc_tz_t *tz, uint32_t utc)
{
	int y, m, d, hh, mm, ss;
	int64_t t = utc, start, end;

	if (!tz->has_dst)
		return tz->std_s;
	wc_civil((uint32_t)((int64_t)utc + tz->std_s), &y, &m, &d, &hh, &mm, &ss);
	/* POSIX: the start time is local standard time, the end time local daylight time */
	start = (int64_t)rule_day(y, &tz->start) * 86400 + tz->start.t - tz->std_s;
	end = (int64_t)rule_day(y, &tz->end) * 86400 + tz->end.t - tz->dst_s;
	if (start < end)
		return t >= start && t < end ? tz->dst_s : tz->std_s;
	return t >= start || t < end ? tz->dst_s : tz->std_s;   /* southern hemisphere: summer across the new year */
}

/* ---- HTTP Date ---- */

bool wc_http_date(const char *s, uint32_t *epoch)
{
	static const char months[] = "JanFebMarAprMayJunJulAugSepOctNovDec";
	const char *p = s, *mo;
	int32_t d, y, hh, mi, ss;
	int m;

	if (!s || !(p = strchr(s, ',')) || *++p != ' ')
		return false;
	p++;
	if (!num(&p, &d, 2) || *p++ != ' ')
		return false;
	for (mo = months, m = 1; *mo; mo += 3, m++)
		if (strncmp(p, mo, 3) == 0)
			break;
	if (!*mo || p[3] != ' ')
		return false;
	p += 4;
	if (!num(&p, &y, 4) || *p++ != ' ' || !num(&p, &hh, 2) || *p++ != ':' || !num(&p, &mi, 2) || *p++ != ':'
	    || !num(&p, &ss, 2) || strncmp(p, " GMT", 4) != 0)
		return false;
	if (y < 2020 || y > 2105 || d < 1 || d > 31 || hh > 23 || mi > 59 || ss > 60)
		return false;
	*epoch = wc_days_from_civil(y, m, d) * 86400 + (uint32_t)(hh * 3600 + mi * 60 + ss);
	return true;
}
