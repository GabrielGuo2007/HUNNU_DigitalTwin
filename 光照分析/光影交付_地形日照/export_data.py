# -*- coding: utf-8 -*-
"""export_data.py — 导出可交付数据：CSV 表 + GeoTIFF 栅格"""
import sys, os, csv
import numpy as np
import rasterio
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")
BASE = r"C:\3d\大作业\光影交付"
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
DEM_PATH = r"C:\3d\大作业\DEM_4547_feather_v2.tif"

from solar_core import (sun_position, sunrise_sunset, solar_noon, declination_and_eot,
                        julian_day, LAT, LON)

d = np.load(os.path.join(BASE, "illum.npz"))
hor, annual, per_month, mask_nod = d["hor"], d["annual"], d["per_month"], d["mask_nod"]
month_days = d["month_days"].astype(int)

with rasterio.open(DEM_PATH) as s:
    prof_ref, tr = s.profile.copy(), s.transform
res = 4.777314267823385

CAMPUS_X, CAMPUS_Y = 395819.0, 3120248.0
CR = int((tr.f - CAMPUS_Y) / (-tr.e))
CC = int((CAMPUS_X - tr.c) / tr.a)


def hz_at(az, row=CR, col=CC):
    return float(np.interp(az % 360, np.arange(36) * 10.0, hor[:, row, col].astype(float)))


# ---------- 1) 关键日逐 15 分钟太阳位置 ----------
keydays = [("春分", datetime(2026, 3, 20)), ("夏至", datetime(2026, 6, 21)),
           ("秋分", datetime(2026, 9, 23)), ("冬至", datetime(2026, 12, 22))]
rows_out = []
day_meta = []
for nm, day in keydays:
    sr, ss = sunrise_sunset(day)
    nt, na, nd = solar_noon(day)
    day_meta.append((nm, day, sr, ss, nt, na, nd))
    t = day.replace(hour=0, minute=0)
    while t <= day.replace(hour=23, minute=45):
        p = sun_position(t)
        hz = hz_at(p["az"])
        blocked = (p["alt"] <= hz) or (p["alt"] <= 0)
        rows_out.append([
            nm, day.strftime("%Y-%m-%d"), t.strftime("%H:%M"),
            f"{p['tst_min']/60:.3f}", f"{p['decl']:.3f}", f"{p['eot']:.2f}",
            f"{p['ha']:.2f}", f"{p['alt']:.3f}", f"{p['az']:.3f}", f"{p['pro_heading']:.3f}",
            ("—" if p["alt"] <= 0.5 else f"{p['shadow_ratio']:.3f}"),
            f"{hz:.2f}", "是" if blocked else "否",
        ])
        t += timedelta(minutes=15)

with open(os.path.join(DATA, "01_关键日太阳位置_逐15分.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["节气", "日期", "北京时间", "真太阳时(h)", "太阳赤纬(°)", "时差方程(min)",
                "时角(°)", "太阳高度角(°)", "太阳方位角(°)[北起顺时针]", "Pro相机heading(°)[北起逆时针]",
                "影长比L/H", "该方位地形遮挡角(°)", "是否处于山影"])
    w.writerows(rows_out)
print("01 关键日逐时表", len(rows_out), "行")

# ---------- 2) 全年逐日 ----------
daily = []
d0 = datetime(2026, 1, 1)
for i in range(365):
    day = d0 + timedelta(days=i)
    sr, ss = sunrise_sunset(day)
    nt, na, nd = solar_noon(day)
    dl = (ss - sr).total_seconds() / 3600
    ratio = 1 / np.tan(np.radians(na))
    daily.append([day.strftime("%Y-%m-%d"), f"{sr:%H:%M}", f"{ss:%H:%M}", f"{nt:%H:%M}",
                  f"{dl:.3f}", f"{nd:.3f}", f"{na:.3f}", f"{ratio:.4f}", f"{ratio*10:.2f}"])

with open(os.path.join(DATA, "02_全年逐日太阳参数.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["日期", "日出(北京时间)", "日落(北京时间)", "太阳正午(北京时间)", "昼长(h)",
                "太阳赤纬(°)", "正午高度角(°)", "正午影长比L/H", "10m高物体正午影长(m)"])
    w.writerows(daily)
print("02 全年逐日表", len(daily), "行")

# ---------- 3) 校园点地平线角 ----------
with open(os.path.join(DATA, "03_校园点地平线角.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["方位角(°)", "方位说明", "地平线角(°)", "对应遮挡高度角",
                "该方向地形最高点相对高差(m)"])
    names = {0: "北", 45: "东北", 90: "东", 135: "东南", 180: "南", 225: "西南", 270: "西", 315: "西北"}
    for i in range(36):
        az = i * 10
        hz = float(hor[i, CR, CC])
        # 沿该方位搜索最高地形
        best = -1e9
        for k in range(1, 301):
            dy = int(round(-k * np.cos(np.radians(az))))
            dx = int(round(k * np.sin(np.radians(az))))
            r, c = CR + dy, CC + dx
            if 0 <= r < mask_nod.shape[0] and 0 <= c < mask_nod.shape[1] and not mask_nod[r, c]:
                best = max(best, float(d["dem"][r, c]) - float(d["dem"][CR, CC]))
        w.writerow([az, names.get(az, ""), f"{hz:.2f}", f"{hz:.2f}",
                    f"{best:.1f}" if best > -1e8 else "—"])
print("03 地平线角 36 行")

# ---------- 4) 日照分级统计 ----------
v = annual[~mask_nod]
edges = [(0, 3600), (3600, 3800), (3800, 3900), (3900, 4100), (4100, 4200), (4200, 4300), (4300, 9999)]
with open(os.path.join(DATA, "04_日照面积统计.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["年日照区间(h)", "像元数", "面积(km²)", "占有效面积(%)", "说明"])
    px_area = res * res / 1e6
    desc = {0: "严重遮挡", 1: "强遮挡", 2: "中度遮挡", 3: "轻度遮挡", 4: "接近开阔", 5: "开阔", 6: "最优"}
    for i, (lo, hi) in enumerate(edges):
        n = int(((v >= lo) & (v < hi)).sum())
        lab = f"{lo}–{hi}" if hi < 9999 else f"≥{lo}"
        w.writerow([lab, n, f"{n*px_area:.3f}", f"{n/len(v)*100:.2f}", desc[i]])
    w.writerow(["合计", len(v), f"{len(v)*px_area:.3f}", "100.00", ""])
print("04 统计表")

# ---------- 5) 月度日照 ----------
with open(os.path.join(DATA, "05_月度日照统计.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["月份", "代表日", "该日峰值(h)", "该日均值(h)", "该日校园点(h)",
                "该月折算(h)", "该月理论昼长(h)"])
    day15 = [datetime(2026, m, 15) for m in range(1, 13)]
    for mi in range(12):
        pm = per_month[mi]
        w.writerow([f"{mi+1}月", f"{day15[mi]:%m-%d}", f"{pm.max():.2f}",
                    f"{pm[~mask_nod].mean():.2f}", f"{pm[CR, CC]:.2f}",
                    f"{pm.mean()*month_days[mi]:.0f}", f"{d['flat_hours'][mi]*month_days[mi]:.0f}"])
print("05 月度表")

# ---------- 6) GeoTIFF ----------
prof = prof_ref.copy()
prof.update(dtype="float32", count=1, nodata=-9999.0, compress="deflate",
            tiled=True, blockxsize=256, blockysize=256)
ann_out = np.where(mask_nod, -9999.0, annual).astype(np.float32)
with rasterio.open(os.path.join(DATA, "06_年日照时数.tif"), "w", **prof) as dst:
    dst.write(ann_out, 1)
    dst.update_tags(UNITS="hours/year", SOURCE="DEM_4547_feather_v2.tif",
                    METHOD="36-azimuth horizon angle, 12 representative days, 10-min step",
                    CRS_NOTE="CGCS2000 3-degree Gauss-Kruger CM 114E (EPSG:4547)")

prof12 = prof.copy(); prof12.update(count=12)
with rasterio.open(os.path.join(DATA, "07_月度日照时数_12波段.tif"), "w", **prof12) as dst:
    for mi in range(12):
        dst.write(np.where(mask_nod, -9999.0, per_month[mi]).astype(np.float32), mi + 1)
        dst.set_band_description(mi + 1, f"{mi+1}月代表日")
print("06/07 GeoTIFF 已写出")

print("\n=== 汇总 ===")
print(f"校园点年日照 {annual[CR,CC]:.0f} h")
print(f"全域均值 {v.mean():.0f} h  中位 {np.median(v):.0f} h")
