"""Maghrib and Isha times, calculated offline from the sun's position (NOAA formulas).

Maghrib = sunset. Isha = sun 17° below the horizon (Muslim World League method).
No internet needed. Adjust ISHA_ANGLE / *_OFFSET in .env to match the prayer app you trust.
"""
import math
from datetime import date, datetime, timedelta


def _sun(day, minutes_utc):
    """Solar declination (radians) and equation of time (minutes) at a moment of the day."""
    n = day.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1 + (minutes_utc / 60 - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    return decl, eqt


def evening_time(day, lat, lng, tz_hours, altitude_deg):
    """Local clock time (minutes after midnight) when the sun goes down to altitude_deg in the evening."""
    lat_r = math.radians(lat)
    minutes = 18 * 60 - tz_hours * 60  # first guess, in UTC minutes
    for _ in range(3):  # refine: the sun's position depends on the time we're solving for
        decl, eqt = _sun(day, minutes)
        cos_h = (math.sin(math.radians(altitude_deg)) - math.sin(lat_r) * math.sin(decl)) / (math.cos(lat_r) * math.cos(decl))
        if abs(cos_h) > 1:
            return None  # the sun never gets that low (far north in summer)
        hour_angle = math.degrees(math.acos(cos_h))
        minutes = 720 - 4 * lng - eqt + 4 * hour_angle
    return minutes + tz_hours * 60


def times_for(day, lat, lng, tz, isha_angle=17.0, maghrib_offset=0, isha_offset=0):
    """{"maghrib": datetime, "isha": datetime} for that day, timezone-aware."""
    tz_hours = tz.utcoffset(datetime.combine(day, datetime.min.time())).total_seconds() / 3600
    midnight = datetime.combine(day, datetime.min.time(), tzinfo=tz)
    out = {}
    for name, alt, offset in (("maghrib", -0.833, maghrib_offset), ("isha", -isha_angle, isha_offset)):
        m = evening_time(day, lat, lng, tz_hours, alt)
        if m is not None:
            out[name] = (midnight + timedelta(minutes=round(m) + offset)).replace(second=0, microsecond=0)
    return out


NAMES = {"maghrib": "🌇 Maghrib", "isha": "🌙 Isha"}


def today_text(day: date, cfg):
    t = times_for(day, cfg.LATITUDE, cfg.LONGITUDE, cfg.TZ, cfg.ISHA_ANGLE, cfg.MAGHRIB_OFFSET, cfg.ISHA_OFFSET)
    return " · ".join(f"{NAMES[k]} {t[k]:%H:%M}" for k in cfg.PRAYERS if k in t)
