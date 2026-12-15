# -*- coding: utf-8 -*-
"""
terrain_shade.py — 基于真实 DEM 的地形日照计算
方法：
  1) Horn 3x3 算子求坡度、坡向（与 ArcGIS Slope/Aspect 同法）
  2) 36 方位地平线角（horizon angle）：沿方位步进 300 步（≈1433 m）取最大仰角
  3) 太阳高度角 > 地平线角 且 > 0 判为受照
  4) 12 个代表日 × 10 min 步长累计 → 日/季/年日照时数
输出：illum.npz
"""
import sys, time, json
import numpy as np
import rasterio

sys.stdout.reconfigure(encoding="utf-8")

DEM_PATH = r"C:\3d\大作业\DEM_4547_feather_v2.tif"
OUT = r"C:\3d\大作业\光影交付\illum.npz"

from solar_core import sun_position, sunrise_sunset, LAT, LON
from datetime import datetime, timedelta

N_AZ = 36          # 方位采样数（10°）
MAX_STEPS = 300    # 射线最大步数
STEP_MIN = 10.0    # 日照累计步长（分钟）


def shift_to(a, dy, dx, fill):
    """out[y,x] = a[y+dy, x+dx]，越界填 fill"""
    h, w = a.shape
    out = np.full((h, w), fill, dtype=a.dtype)
    sy0, sy1 = max(0, dy), h + min(0, dy)
    ty0, ty1 = max(0, -dy), h + min(0, -dy)
    sx0, sx1 = max(0, dx), w + min(0, dx)
    tx0, tx1 = max(0, -dx), w + min(0, -dx)
    out[ty0:ty1, tx0:tx1] = a[sy0:sy1, sx0:sx1]
    return out


def main():
    t_all = time.time()
    with rasterio.open(DEM_PATH) as s:
        dem_raw = s.read(1).astype(np.float32)
        nod = s.nodata
        res = float(s.res[0])
        transform, crs, profile = s.transform, s.crs, s.profile
    print(f"DEM {dem_raw.shape} res={res:.4f} m crs={crs}")

    mask_nod = dem_raw <= -9990 if nod is None else (dem_raw == nod)
    n_nd = int(mask_nod.sum())
    print(f"nodata 像元 {n_nd} ({n_nd/dem_raw.size*100:.2f}%)")

    # 无数据区填成低值，使其不遮挡任何视线
    dem = dem_raw.copy()
    dem[mask_nod] = -1000.0

    # ---------- 1) 坡度 / 坡向（Horn） ----------
    z = dem.astype(np.float64)
    a = shift_to(z, 1, 0, -1000.0)      # 南邻
    b = shift_to(z, -1, 0, -1000.0)     # 北邻
    c = shift_to(z, 0, -1, -1000.0)     # 西邻
    d = shift_to(z, 0, 1, -1000.0)      # 东邻
    dzdx = (d - c) / (2 * res)
    dzdy = (b - a) / (2 * res)          # 向北为正
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy))).astype(np.float32)
    aspect = (np.degrees(np.arctan2(-dzdx, dzdy)) % 360).astype(np.float32)  # 坡向，从北顺时针（朝向坡上方向）
    print(f"坡度 {slope.min():.1f}~{slope.max():.1f}° 均值 {slope.mean():.2f}°")

    # ---------- 2) 36 方位地平线角 ----------
    hor = np.empty((N_AZ, dem.shape[0], dem.shape[1]), dtype=np.float32)
    t0 = time.time()
    for i in range(N_AZ):
        az = i * 360.0 / N_AZ
        dx_u, dy_u = np.sin(np.radians(az)), -np.cos(np.radians(az))
        best_tan = np.full(dem.shape, -1e6, dtype=np.float32)
        for k in range(1, MAX_STEPS + 1):
            dyr, dxr = int(round(k * dy_u)), int(round(k * dx_u))
            if dyr == 0 and dxr == 0:
                continue
            zk = shift_to(dem, dyr, dxr, -1000.0)
            dist = k * res
            t = (zk - dem) / dist
            np.maximum(best_tan, t, out=best_tan)
        # 只保留仰角（度）；-1e6 表示无更远地形
        hor[i] = np.degrees(np.arctan(np.clip(best_tan, -1e5, 1e5)))
        if i % 6 == 0:
            print(f"  方位 {az:5.0f}° 完成  已用 {time.time()-t0:.1f}s")
    print(f"地平线角完成 {time.time()-t0:.1f}s")

    # ---------- 3) 12 个代表日逐时日照 ----------
    days = [datetime(2026, m, 15) for m in range(1, 13)]
    month_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    annual = np.zeros(dem.shape, dtype=np.float32)
    per_month = np.zeros((12,) + dem.shape, dtype=np.float32)
    per_day_hours = []
    flat_hours = []      # 平坦地形（无遮挡）日照，用于算损失率

    for mi, day in enumerate(days):
        sr, ss = sunrise_sunset(day)
        if sr is None:
            continue
        acc = np.zeros(dem.shape, dtype=np.float32)
        t = sr + timedelta(minutes=STEP_MIN / 2)
        n_step = 0
        while t < ss:
            p = sun_position(t)
            if p["alt"] > 0:
                ai = (p["az"] % 360.0) / (360.0 / N_AZ)
                i0 = int(np.floor(ai)) % N_AZ
                i1 = (i0 + 1) % N_AZ
                f = ai - np.floor(ai)
                hz = hor[i0] * (1 - f) + hor[i1] * f
                lit = (p["alt"] > hz) & (~mask_nod)
                acc[lit] += STEP_MIN / 60.0
                n_step += 1
            t += timedelta(minutes=STEP_MIN)
        per_month[mi] = acc
        annual += acc * month_days[mi]
        per_day_hours.append(float(acc.max()) if acc.max() > 0 else 0.0)
        # 平坦理论值 = 昼长
        flat_hours.append((ss - sr).total_seconds() / 3600.0)
        print(f"  {mi+1:2d}月 {day:%m-%d} 昼长{flat_hours[-1]:.2f}h  "
              f"最大实际 {acc.max():.2f}h  步数 {n_step}  已用 {time.time()-t_all:.0f}s")

    np.savez_compressed(
        OUT,
        hor=hor, slope=slope, aspect=aspect, annual=annual, per_month=per_month,
        dem=dem_raw, mask_nod=mask_nod, res=res, transform=transform,
        month_days=np.array(month_days, dtype=np.float32),
        flat_hours=np.array(flat_hours, dtype=np.float32),
    )
    print(f"\n保存 {OUT}  总耗时 {time.time()-t_all:.0f}s")
    print(f"年日照时数 {annual.min():.0f}~{annual.max():.0f} h  均值 {annual[~mask_nod].mean():.0f} h")
    print(f"理论年日照（无遮挡）{sum(flat_hours[i]*month_days[i] for i in range(12)):.0f} h")


if __name__ == "__main__":
    main()
