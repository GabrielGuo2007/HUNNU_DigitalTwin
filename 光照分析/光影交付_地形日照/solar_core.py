# -*- coding: utf-8 -*-
"""
solar_core.py — 太阳位置计算内核（NOAA Solar Position Algorithm 简化版）
误差量级：赤纬/时差 < 0.01°，高度角 < 0.02°（1950-2050 年区间）。
约定：
  azimuth  从正北起顺时针，0=N, 90=E, 180=S, 270=W  ← 与 WeatherApplier.SetSunVector 一致
  altitude 地平高度角，度，地平线为 0
"""
import math
from datetime import datetime, timedelta, timezone

DEG = math.pi / 180.0
RAD = 180.0 / math.pi

# 项目位置：由 DEM_4547_feather_v2.tif（EPSG:4547）中心反算
LAT = 28.188231
LON = 112.950458
TZ_OFFSET = 8.0          # 北京时间 UTC+8（无夏令时）
TZ_MERIDIAN = 120.0      # 东八区标准子午线


def julian_day(dt_utc):
    """datetime(UTC) -> 儒略日"""
    y, m = dt_utc.year, dt_utc.month
    d = dt_utc.day + (dt_utc.hour + dt_utc.minute / 60.0 + dt_utc.second / 3600.0) / 24.0
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + b - 1524.5


def _geom(jd):
    """返回 (L0 几何平黄经, M 平近点角, e 偏心率, eps 真黄赤交角) 单位度"""
    T = (jd - 2451545.0) / 36525.0
    L0 = 280.46646 + T * (36000.76983 + T * 0.0003032)
    M = 357.52911 + T * (35999.05029 - 0.0001537 * T)
    e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T)
    eps0 = 23.0 + (26.0 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60.0) / 60.0
    omega = 125.04 - 1934.136 * T
    eps = eps0 + 0.00256 * math.cos(omega * DEG)
    return T, L0, M, e, eps, omega


def declination_and_eot(jd):
    """太阳赤纬(度) 与 时差方程(分钟)"""
    T, L0, M, e, eps, omega = _geom(jd)
    Mr = M * DEG
    C = (math.sin(Mr) * (1.914602 - T * (0.004817 + 0.000014 * T))
         + math.sin(2 * Mr) * (0.019993 - 0.000101 * T)
         + math.sin(3 * Mr) * 0.000289)
    true_long = L0 + C
    lam = true_long - 0.00569 - 0.00478 * math.sin(omega * DEG)
    decl = math.asin(math.sin(eps * DEG) * math.sin(lam * DEG)) * RAD

    y = math.tan(eps * DEG / 2.0) ** 2
    L0r = L0 * DEG
    eot = 4.0 * RAD * (y * math.sin(2 * L0r)
                       - 2 * e * math.sin(Mr)
                       + 4 * e * y * math.sin(Mr) * math.cos(2 * L0r)
                       - 0.5 * y * y * math.sin(4 * L0r)
                       - 1.25 * e * e * math.sin(2 * Mr))
    return decl, eot


def sun_position(dt_local, lat=LAT, lon=LON, tz=TZ_OFFSET):
    """输入当地钟表时间(datetime, naive 视为 UTC+tz)，返回 dict"""
    dt_utc = dt_local - timedelta(hours=tz)
    jd = julian_day(dt_utc)
    decl, eot = declination_and_eot(jd)

    minutes_utc = dt_utc.hour * 60 + dt_utc.minute + dt_utc.second / 60.0
    # 真太阳时(分钟)
    tst = (minutes_utc + eot + 4.0 * lon) % 1440.0
    ha = tst / 4.0 - 180.0                      # 时角，度，下午为正
    if ha < -180:
        ha += 360

    phr, dhr, Hhr = lat * DEG, decl * DEG, ha * DEG
    sin_alt = math.sin(phr) * math.sin(dhr) + math.cos(phr) * math.cos(dhr) * math.cos(Hhr)
    sin_alt = max(-1.0, min(1.0, sin_alt))
    alt = math.asin(sin_alt) * RAD

    # 地平坐标向量：E, N, U
    E = -math.cos(dhr) * math.sin(Hhr)
    N = math.sin(dhr) * math.cos(phr) - math.cos(dhr) * math.cos(Hhr) * math.sin(phr)
    U = sin_alt
    az = math.atan2(E, N) * RAD
    if az < 0:
        az += 360.0

    return {
        "az": az, "alt": alt, "decl": decl, "eot": eot,
        "ha": ha, "tst_min": tst,
        # Pro 相机 heading（0=N，90=W，逆时针）与方位角互补
        "pro_heading": (360.0 - az) % 360.0,
        # 影长比 = 1/tan(alt)，高度角<=0 时无意义
        "shadow_ratio": (1.0 / math.tan(alt * DEG)) if alt > 0.5 else float("inf"),
    }


def sunrise_sunset(day_local, lat=LAT, lon=LON, tz=TZ_OFFSET, horizon=-0.833):
    """返回 (日出, 日落) 当地钟表时间；极昼/极夜返回 None。horizon=-0.833 含大气折射与日面半径"""
    d0 = datetime(day_local.year, day_local.month, day_local.day)
    noon = d0 + timedelta(hours=12)
    jd_noon = julian_day(noon - timedelta(hours=tz))
    decl, eot = declination_and_eot(jd_noon)

    cosH = ((math.sin(horizon * DEG) - math.sin(lat * DEG) * math.sin(decl * DEG))
            / (math.cos(lat * DEG) * math.cos(decl * DEG)))
    if cosH > 1.0:
        return None, None      # 极夜
    if cosH < -1.0:
        return None, None      # 极昼
    H = math.acos(cosH) * RAD

    # 真太阳时(分钟) = 12:00 ∓ H*4
    def clock(tst_min):
        # tst = local_clock + eot + 4*lon  (tz 相对 UTC，先换算)
        # 当地钟表分钟 = tst - eot - 4*(lon - 15*tz)
        m = tst_min - eot - 4.0 * (lon - 15.0 * tz)
        m %= 1440.0
        return d0 + timedelta(minutes=m)

    sr = clock(720.0 - H * 4.0)
    ss = clock(720.0 + H * 4.0)
    return sr, ss


def solar_noon(day_local, lat=LAT, lon=LON, tz=TZ_OFFSET):
    """当地钟表时间正午（太阳过子午线）与正午高度角"""
    d0 = datetime(day_local.year, day_local.month, day_local.day)
    jd = julian_day(d0 + timedelta(hours=12 - tz))
    decl, eot = declination_and_eot(jd)
    m = 720.0 - eot - 4.0 * (lon - 15.0 * tz)
    t = d0 + timedelta(minutes=m % 1440.0)
    alt_noon = 90.0 - abs(lat - decl)
    return t, alt_noon, decl


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    print("=== 自检：长沙(112.95E,28.19N) 日出日落 vs 公开天文值 ===")
    for label, d in [("夏至", datetime(2026, 6, 21)), ("冬至", datetime(2026, 12, 22)),
                     ("春分", datetime(2026, 3, 20)), ("秋分", datetime(2026, 9, 23))]:
        sr, ss = sunrise_sunset(d)
        noon_t, alt_noon, decl = solar_noon(d)
        day_len = (ss - sr).total_seconds() / 3600.0
        print(f"{label} {d:%Y-%m-%d}  赤纬{decl:+.2f}°  日出{sr:%H:%M}  日落{ss:%H:%M}  "
              f"昼长{day_len:.2f}h  正午{noon_t:%H:%M} 高度{alt_noon:.2f}°")

    print("\n=== 反解硬编码太阳 (az=229.73, alt=22.29) ===")
    from scipy.optimize import fsolve

    def eqs(x):
        decl, H = x
        phr, dhr, Hhr = LAT * DEG, decl * DEG, H * DEG
        alt = math.asin(math.sin(phr) * math.sin(dhr) + math.cos(phr) * math.cos(dhr) * math.cos(Hhr)) * RAD
        E = -math.cos(dhr) * math.sin(Hhr)
        N = math.sin(dhr) * math.cos(phr) - math.cos(dhr) * math.cos(Hhr) * math.sin(phr)
        az = math.atan2(E, N) * RAD % 360
        return [alt - 22.29, az - 229.73]

    for guess in ([0, 60], [10, 50], [-10, 70], [20, 40]):
        sol, info, ier, msg = fsolve(eqs, guess, full_output=True)
        if ier == 1:
            decl, H = sol
            print(f"  解: 赤纬 {decl:+.2f}°  时角 {H:+.2f}° (真太阳时 {12+H/15:.2f}h)")
