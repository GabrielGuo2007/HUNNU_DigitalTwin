# -*- coding: utf-8 -*-
"""
destripe.py — DEM 条带噪声检测与校正
条带模型：z(r,c) = s(r,c) + b(c)，b(c) 为列方向的系统偏移
估计：对每行取水平高频残差，沿行取中位数作为该列偏移
"""
import sys
import numpy as np
import rasterio
from scipy.ndimage import uniform_filter1d, median_filter

sys.stdout.reconfigure(encoding="utf-8")
SRC = r"C:\3d\大作业\DEM_4547_feather_v2.tif"
DST = r"C:\3d\大作业\光影交付\DEM_4547_destriped.tif"

with rasterio.open(SRC) as s:
    z = s.read(1).astype(np.float64)
    nod = s.nodata
    prof = s.profile.copy()
    nod_fill = 0.0
    valid = (z > -9990) if nod is None else (z != nod)

zf = z.copy()
zf[~valid] = np.nan

# ---- 条带检测 ----
W = 15
smooth = uniform_filter1d(np.nan_to_num(zf, nan=0.0), size=W, axis=1)
resid = np.where(valid, zf - smooth, np.nan)
b = np.nanmedian(resid, axis=0)

# 条带应只在短周期上，去除低频趋势
b_low = uniform_filter1d(b, size=61)
b_hi = b - b_low

print(f"列偏移 b(c)：均值 {b.mean():+.3f} m  std {b.std():.3f} m")
print(f"高频条带分量：std {b_hi.std():.3f} m  P1 {np.percentile(b_hi,1):+.3f}  "
      f"P99 {np.percentile(b_hi,99):+.3f}  max|·| {np.abs(b_hi).max():.3f} m")

# 只校正显著条带（|b_hi| > 0.15 m），避免过度处理
thr = 0.15
corr = np.where(np.abs(b_hi) > thr, b_hi, 0.0)
print(f"触发校正的列数 {(np.abs(b_hi)>thr).sum()} / {len(b_hi)}，校正量 max {np.abs(corr).max():.3f} m")

z_out = z.copy()
for c in range(z.shape[1]):
    if corr[c] != 0:
        z_out[valid[:, c], c] -= corr[c]

prof.update(dtype="float32", nodata=nod if nod is not None else -9999.0,
            compress="deflate", tiled=True, blockxsize=256, blockysize=256)
with rasterio.open(DST, "w", **prof) as d:
    d.write(z_out.astype(np.float32), 1)

# 效果评估：列间高频差异
def col_roughness(a):
    a = np.where(valid, a, np.nan)
    return np.nanmedian(np.abs(np.diff(a, axis=1)))

print(f"列间差分中位数：校正前 {col_roughness(z):.4f} m → 校正后 {col_roughness(z_out):.4f} m")
print(f"已写出 {DST}")
