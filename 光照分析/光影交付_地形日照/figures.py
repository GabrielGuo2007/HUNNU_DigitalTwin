# -*- coding: utf-8 -*-
"""figures.py — 光影报告图表"""
import sys, json, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LightSource, LinearSegmentedColormap
from matplotlib.patches import Patch
import rasterio
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.facecolor"] = "white"

BASE = r"C:\3d\大作业\光影交付"
FIG = os.path.join(BASE, "figs")
os.makedirs(FIG, exist_ok=True)
DEM_PATH = r"C:\3d\大作业\DEM_4547_feather_v2.tif"

from solar_core import sun_position, sunrise_sunset, solar_noon, declination_and_eot, julian_day, LAT, LON

d = np.load(os.path.join(BASE, "illum.npz"))
hor, dem_arr, slope, aspect = d["hor"], d["dem"], d["slope"], d["aspect"]
annual, per_month, mask_nod = d["annual"], d["per_month"], d["mask_nod"]
month_days = d["month_days"]
with rasterio.open(DEM_PATH) as s:
    tr, crs = s.transform, s.crs
res = 4.777314267823385

# 校园基准点：教务办建筑群（来自 3d对象.gdb 打包要素）
CAMPUS_X, CAMPUS_Y = 395819.0, 3120248.0
CR = int((tr.f - CAMPUS_Y) / (-tr.e)); CC = int((CAMPUS_X - tr.c) / tr.a)


def horizon_curve(row=CR, col=CC, n=360):
    az_s = np.arange(36) * 10.0
    vals = hor[:, row, col].astype(float)
    tgt = np.arange(n)
    return np.interp(tgt, az_s, vals, period=360)


# ============ F1 太阳路径 + 地形遮挡 ============
BLOCK_STATS = {}


def f1():
    fig = plt.figure(figsize=(9.6, 9.6), dpi=200)
    ax = fig.add_subplot(111, projection="polar")
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)
    ax.set_rlim(0, 90)
    ax.set_rgrids([0, 30, 60, 90], labels=["", "60°", "30°", "0°"], angle=137, fontsize=8.5)
    ax.set_thetagrids(range(0, 360, 45), labels=["北 0°", "东北 45°", "东 90°", "东南 135°",
                                                "南 180°", "西南 225°", "西 270°", "西北 315°"], fontsize=9)

    azs = np.arange(360)
    hzc = horizon_curve()
    ax.fill_between(np.radians(azs), 90, 90 - hzc, color="#6b7280", alpha=0.5, zorder=1,
                    label="地形遮挡区")
    ax.plot(np.radians(azs), 90 - hzc, color="#374151", lw=2.0, zorder=2)

    days = [("春分 = 秋分", datetime(2026, 3, 20), "#15803d", "-", 2.4),
            ("夏至 06-21", datetime(2026, 6, 21), "#dc2626", "-", 2.6),
            ("冬至 12-22", datetime(2026, 12, 22), "#1d4ed8", "-", 2.6)]
    for label, day, c, ls, lw in days:
        sr, ss = sunrise_sunset(day)
        pts, blocked = [], 0
        t = sr
        while t <= ss:
            p = sun_position(t)
            if p["alt"] > -0.9:
                hz = np.interp(p["az"] % 360, azs, hzc)
                is_b = p["alt"] <= hz
                pts.append((p["az"], p["alt"], is_b))
                if is_b:
                    blocked += 4
            t += timedelta(minutes=4)
        a = np.array(pts)
        BLOCK_STATS[label] = blocked
        ax.plot(np.radians(a[:, 0]), 90 - a[:, 1], color=c, lw=lw, ls=ls,
                label=f"{label}  遮挡 {blocked} min", zorder=4)
        # 被遮挡段：用 NaN 断开，避免跨段连线
        m = a[:, 2].astype(bool)
        if m.any():
            y = np.where(m, 90 - a[:, 1], np.nan)
            ax.plot(np.radians(a[:, 0]), y, color="white", lw=lw + 6.5,
                    solid_capstyle="butt", zorder=3, alpha=0.95)
            ax.plot(np.radians(a[:, 0]), y, color="#111827", lw=lw + 3.0,
                    solid_capstyle="butt", zorder=3.5)
        nt, na, nd = solar_noon(day)
        p = sun_position(nt)
        ax.plot(np.radians(p["az"]), 90 - p["alt"], "o", color=c, ms=8, zorder=5,
                mec="white", mew=1.0)
        ax.annotate(f"{p['alt']:.1f}°", (np.radians(p["az"]), 90 - p["alt"]),
                    textcoords="offset points", xytext=(10, 6), fontsize=9, color=c, weight="bold",
                    zorder=6)

    # 标注：模型烘焙太阳位落在山影内
    ax.annotate("模型烘焙太阳位\n229.7° / 22.3°\n实际位于山影内",
                (np.radians(229.73), 90 - 22.29), xytext=(np.radians(258), 45),
                fontsize=8.5, color="white", weight="bold", ha="center",
                bbox=dict(boxstyle="round,pad=0.4", fc="#b91c1c", ec="white", lw=1.0),
                arrowprops=dict(arrowstyle="->", color="#b91c1c", lw=1.8, shrinkA=2, shrinkB=4),
                zorder=9)
    ax.plot(np.radians(229.73), 90 - 22.29, "X", color="#b91c1c", ms=11,
            mec="white", mew=1.2, zorder=8)

    ax.legend(loc="lower left", bbox_to_anchor=(-0.19, -0.09), fontsize=9, frameon=True,
              title="圆心=天顶  外圈=地平线", title_fontsize=8.5)
    ax.set_title("图1  太阳路径与地形遮挡 · 校园基准点（28.188°N, 112.950°E, 78 m）\n"
                 "灰色为山体遮挡区；黑粗线为当日被遮挡时段；数字为太阳正午高度角",
                 fontsize=11.5, pad=24)
    fig.savefig(os.path.join(FIG, "F1_太阳路径与地形遮挡.png"), bbox_inches="tight")
    plt.close(fig)


# ============ F2 日出日落与昼长 ============
def f2():
    days = [datetime(2026, 1, 1) + timedelta(days=i) for i in range(365)]
    sr_h, ss_h, dl = [], [], []
    for day in days:
        sr, ss = sunrise_sunset(day)
        sr_h.append(sr.hour + sr.minute / 60)
        ss_h.append(ss.hour + ss.minute / 60)
        dl.append((ss - sr).total_seconds() / 3600)
    x = np.arange(365)
    fig, ax = plt.subplots(figsize=(11, 4.6), dpi=200)
    ax.fill_between(x, sr_h, ss_h, color="#fde68a", alpha=0.85, label="白昼时段")
    ax.plot(x, ss_h, color="#b45309", lw=1.8, label="日落")
    ax.plot(x, sr_h, color="#b45309", lw=1.8, label="日出")
    ax2 = ax.twinx()
    ax2.plot(x, dl, color="#1d4ed8", lw=1.4, ls="--", alpha=0.8, label="昼长")
    ax2.set_ylabel("昼长 (h)", color="#1d4ed8", fontsize=10)
    ax2.tick_params(axis="y", colors="#1d4ed8", labelsize=9)
    ax2.set_ylim(9.5, 14.5)

    ticks = [datetime(2026, m, 1) for m in range(1, 13)]
    ax.set_xticks([(t - days[0]).days for t in ticks])
    ax.set_xticklabels([f"{t.month}月" for t in ticks], fontsize=9)
    ax.set_ylim(4.5, 20.5)
    ax.set_ylabel("北京时间", fontsize=10)
    ax.set_xlim(0, 364)
    ax.grid(axis="y", ls=":", alpha=0.5)
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper center", ncol=4, fontsize=9, frameon=True)
    ax.set_title("图2  全年日出日落时刻与昼长（含大气折射 −0.833°）", fontsize=11.5, pad=10)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "F2_日出日落与昼长.png"))
    plt.close(fig)


# ============ F3 影长比 ============
def f3():
    days = [datetime(2026, 1, 1) + timedelta(days=i) for i in range(365)]
    noon_ratio, noon_alt = [], []
    for day in days:
        nt, na, nd = solar_noon(day)
        noon_alt.append(na)
        noon_ratio.append(1 / np.tan(np.radians(na)))
    x = np.arange(365)
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.4), dpi=200)

    ax = axes[0]
    ax.plot(x, noon_ratio, color="#b91c1c", lw=2.2)
    ax.fill_between(x, 0, noon_ratio, color="#fca5a5", alpha=0.35)
    idx = [79, 171, 265, 355]
    for i in idx:
        ax.plot(i, noon_ratio[i], "o", color="#7f1d1d", ms=6)
        ax.annotate(f"{days[i]:%m-%d}\n{noon_ratio[i]:.2f}", (i, noon_ratio[i]),
                    textcoords="offset points", xytext=(6, 8), fontsize=8.5)
    ticks = [datetime(2026, m, 1) for m in range(1, 13)]
    ax.set_xticks([(t - days[0]).days for t in ticks])
    ax.set_xticklabels([f"{t.month}月" for t in ticks], fontsize=9)
    ax.set_ylabel("正午影长比  L/H", fontsize=10)
    ax.set_title("正午影长比（影长 ÷ 物高）", fontsize=10.5)
    ax.grid(ls=":", alpha=0.5)

    ax = axes[1]
    labels = ["冬至", "春分", "夏至", "秋分"]
    hh = [1 / np.tan(np.radians(a)) for a in [38.37, 61.64, 85.25, 61.75]]
    bars = ax.bar(labels, hh, color=["#2563eb", "#16a34a", "#dc2626", "#ca8a04"], width=0.55, alpha=0.85)
    for b, v in zip(bars, hh):
        ax.text(b.get_x() + b.get_width() / 2, v + 0.03, f"{v:.2f}", ha="center", fontsize=10, weight="bold")
    ax.set_ylabel("正午影长比  L/H", fontsize=10)
    ax.set_title("四季正午影长比", fontsize=10.5)
    ax.set_ylim(0, max(hh) * 1.25)
    ax.grid(axis="y", ls=":", alpha=0.5)
    fig.suptitle(f"图3  影长比：10 m 高建筑冬至正午投影 {hh[0]*10:.2f} m，夏至仅 {hh[2]*10:.2f} m",
                 fontsize=11.5, y=1.02)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "F3_影长比.png"), bbox_inches="tight")
    plt.close(fig)


# ============ 专题图底图 ============
def hillshade():
    from scipy.ndimage import gaussian_filter
    ls = LightSource(azdeg=315, altdeg=45)
    z = np.where(mask_nod, np.nanmin(dem_arr[mask_nod == False]), dem_arr)
    z = gaussian_filter(z, 3.5)          # 抑制 DEM 条带噪声（实测列偏移 std 3.9 m）
    return ls.hillshade(z, vert_exag=0.9, dx=res, dy=res)


def smooth_for_display(a, sigma=1.2):
    """仅用于出图的轻微平滑；CSV/栅格中保留原始值"""
    from scipy.ndimage import gaussian_filter
    v = np.where(mask_nod, 0.0, a)
    out = gaussian_filter(v, sigma)
    w = gaussian_filter((~mask_nod).astype(float), sigma)
    return np.where(mask_nod, np.nan, out / np.maximum(w, 1e-6))


CMAP_LIGHT = LinearSegmentedColormap.from_list(
    "light", ["#2b2d42", "#4a5568", "#e6c86e", "#f6b93b", "#e55039"])

# 年日照分级（分级统计图，规避 DEM 条带造成的渐变噪声）
ANN_EDGES = [3300, 3600, 3800, 3950, 4100, 4250, 4350, 4450]
ANN_COLORS = ["#3d3b45", "#6b6373", "#a68a5e", "#d9b06a", "#f0cf87", "#f2a65a", "#e2683c"]
CMAP_ANN = matplotlib.colors.ListedColormap(ANN_COLORS)
NORM_ANN = matplotlib.colors.BoundaryNorm(ANN_EDGES, CMAP_ANN.N)

DAY_EDGES = [0, 3, 5, 7, 8.5, 10, 11, 12, 13.5, 15]
CMAP_DAY = matplotlib.colors.ListedColormap(
    ["#1f2937", "#374151", "#5b6472", "#8a8f76", "#c0b077", "#e2cc86", "#f2b95e", "#ee9448", "#dc6b3c"])
NORM_DAY = matplotlib.colors.BoundaryNorm(DAY_EDGES, CMAP_DAY.N)


def style_map(ax, title, sub=""):
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_color("#94a3b8")
    ax.set_title(title, fontsize=11, pad=8)
    if sub:
        ax.text(0.5, -0.055, sub, transform=ax.transAxes, ha="center", fontsize=8.5, color="#475569")


# ============ F4 年日照专题图 ============
def f4():
    hs = hillshade()
    fig, ax = plt.subplots(figsize=(10.5, 9), dpi=200)
    ax.imshow(hs, cmap="gray", alpha=0.38, interpolation="nearest")
    ann = np.ma.masked_where(mask_nod, annual)
    im = ax.imshow(ann, cmap=CMAP_ANN, norm=NORM_ANN, alpha=0.88, interpolation="nearest")
    # 校园标记
    ax.plot(CC, CR, marker="*", ms=22, color="#dc2626", mec="white", mew=1.4, zorder=6)
    ax.annotate("校园基准点\n年日照 3672 h\n（理论 4390 h 的 83.6%）", (CC, CR), xytext=(CC + 95, CR - 128),
                fontsize=9, color="white", ha="left",
                bbox=dict(boxstyle="round,pad=0.4", fc="#b45309", ec="white", lw=1.0, alpha=0.95),
                arrowprops=dict(arrowstyle="-", color="#b45309", lw=1.6),
                zorder=7)
    cb = fig.colorbar(im, ax=ax, shrink=0.78, pad=0.02, spacing="proportional", ticks=ANN_EDGES)
    cb.set_label("年日照时数 (h)", fontsize=10)
    cb.ax.tick_params(labelsize=8.5)
    cb.ax.set_yticklabels([f"{e}" for e in ANN_EDGES])
    style_map(ax, "图4  年累计日照时数（地形遮挡，含 12 代表日加权）",
              "DEM 4.78 m 分辨率 · EPSG:4547 · 36 方位地平线角 · 300 步射线（1.43 km）")
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "F4_年日照专题图.png"))
    plt.close(fig)


# ============ F5 四季日照对比 ============
def f5():
    hs = hillshade()
    sel = [3, 6, 8, 11]   # 4月(春) 7月(夏) 9月(秋) 12月(冬) —— 代表日
    names = ["春 4月15日", "夏 7月15日", "秋 9月15日", "冬 12月15日"]
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 10.2), dpi=200)
    for ax, mi, nm in zip(axes.ravel(), sel, names):
        ax.imshow(hs, cmap="gray", alpha=0.5, interpolation="nearest")
        v = np.ma.masked_where(mask_nod, per_month[mi])
        im = ax.imshow(v, cmap=CMAP_DAY, norm=NORM_DAY, alpha=0.88, interpolation="nearest")
        ax.plot(CC, CR, marker="*", ms=14, color="#dc2626", mec="white", mew=1.0)
        style_map(ax, nm, f"峰值 {per_month[mi].max():.1f} h")
    cb = fig.colorbar(im, ax=axes, shrink=0.6, pad=0.02, ticks=DAY_EDGES)
    cb.set_label("当日日照时数 (h)", fontsize=10)
    cb.ax.tick_params(labelsize=8.5)
    fig.suptitle("图5  四季代表日日照时数分布", fontsize=12.5, y=0.94)
    fig.savefig(os.path.join(FIG, "F5_四季日照对比.png"), bbox_inches="tight")
    plt.close(fig)


# ============ F6 关键时刻阴影落点 ============
def f6():
    from scipy.ndimage import gaussian_filter
    ls = LightSource(azdeg=315, altdeg=45)
    zz = np.where(mask_nod, 20.0, dem_arr)
    ls = LightSource()
    zz = np.where(mask_nod, 20.0, dem_arr)
    R0, R1 = CR - 165, CR + 165
    C0, C1 = CC - 165, CC + 165
    C0, C1 = CC - 165, CC + 165
    rows = [("冬至", datetime(2026, 12, 22), [10, 13, 15.5]),
            ("夏至", datetime(2026, 6, 21), [9, 13, 17])]
    fig, axes = plt.subplots(2, 3, figsize=(13.2, 8.8), dpi=200)
    azs = np.arange(36) * 10.0
    for i, (nm, day, hours) in enumerate(rows):
        for j, hh in enumerate(hours):
            ax = axes[i][j]
            h_int = int(hh)
            mi = int(round((hh - h_int) * 60))
            t = datetime(day.year, day.month, day.day, h_int, mi)
            p = sun_position(t)
            # 逐像元地平线角插值 → 真实阴影分布
            ai = (p["az"] % 360.0) / 10.0
            i0 = int(np.floor(ai)) % 36
            i1 = (i0 + 1) % 36
            f = ai - np.floor(ai)
            hz_map = hor[i0] * (1 - f) + hor[i1] * f
            shadow = (p["alt"] <= hz_map) | (p["alt"] <= 0)
            from scipy.ndimage import binary_opening, binary_closing
            shadow = binary_closing(binary_opening(shadow, np.ones((3, 3))), np.ones((7, 7)))
            # 校园点自身判定
            hz_pt = float(hz_map[CR, CC])
            pt_blocked = p["alt"] <= hz_pt

            ls.azdeg = p["az"]
            ls.altdeg = max(p["alt"], 12.0)
            hs = ls.hillshade(gaussian_filter(zz, 1.0), vert_exag=1.4, dx=res, dy=res)
            ax.imshow(hs[R0:R1, C0:C1], cmap="gray", alpha=0.65, interpolation="nearest")
            sm = np.ma.masked_where(~shadow[R0:R1, C0:C1], np.ones((R1 - R0, C1 - C0)))
            ax.imshow(sm, cmap=matplotlib.colors.ListedColormap(["#0b1220"]), alpha=0.5,
                      interpolation="nearest")
            ax.plot(165, 165, marker="*", ms=18, color="#ef4444", mec="white", mew=1.3, zorder=5)

            if p["alt"] <= 0:
                txt, col = "太阳在地平线下", "#1e293b"
            elif pt_blocked:
                txt, col = f"基准点被挡（遮挡角 {hz_pt:.1f}°）", "#b91c1c"
            else:
                txt, col = "基准点受照", "#b45309"
            ax.set_xticks([]); ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_color("#94a3b8")
            ax.set_title(f"{nm} {h_int:02d}:{mi:02d}  az {p['az']:.0f}° / alt {p['alt']:.1f}°",
                         fontsize=9.5, pad=5)
            ax.text(0.5, 0.04, txt, transform=ax.transAxes, ha="center", fontsize=9,
                    color="white", weight="bold",
                    bbox=dict(boxstyle="round,pad=0.3", fc=col, ec="none", alpha=0.92))
    fig.suptitle("图6  关键时刻阴影落点 · 校园周边 1.58 km 范围（深色 = 山影）", fontsize=12.5, y=0.965)
    fig.text(0.5, 0.015, "阴影判定：太阳高度角 ≤ 该像元方位上的地形地平线角（逐像元计算）。星号为校园基准点",
             ha="center", fontsize=9, color="#475569")
    fig.tight_layout(rect=[0, 0.035, 1, 0.945])
    fig.savefig(os.path.join(FIG, "F6_关键时刻阴影落点.png"))
    plt.close(fig)


# ============ F7 日照统计 ============
def f7():
    v = annual[~mask_nod]
    fig, axes = plt.subplots(1, 2, figsize=(12.4, 4.5), dpi=200)

    ax = axes[0]
    ax.hist(np.clip(v, 3300, None), bins=70, range=(3300, 4480),
            color="#f59e0b", edgecolor="white", linewidth=0.4, alpha=0.9)
    ymax = ax.get_ylim()[1]
    for q, c, lab, dy, ha in [(5, "#ef4444", "P5", 0.97, "right"),
                              (50, "#0f172a", "中位", 0.99, "center"),
                              (95, "#1d4ed8", "P95", 0.97, "left")]:
        x = np.percentile(v, q)
        ax.axvline(x, color=c, ls="--", lw=1.3)
        ax.text(x + (-14 if ha == "right" else (14 if ha == "left" else 0)),
                ymax * dy, f"{lab} {x:.0f} h", ha=ha, va="top", fontsize=8.5, color=c,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
    ax.set_xlim(3300, 4480)
    ax.set_xlabel("年日照时数 (h)　（3300 h 以下另有 %d 个像元已并入首柱）" % (v < 3300).sum(), fontsize=9.5)
    ax.set_ylabel("像元数", fontsize=10)
    ax.set_title(f"年日照时数分布（{len(v):,} 有效像元）", fontsize=10.5)
    ax.grid(axis="y", ls=":", alpha=0.5)

    ax = axes[1]
    edges = [0, 3600, 3900, 4200, 9999]
    labels = ["< 3600 h\n(严重遮挡)", "3600–3900 h", "3900–4200 h", "≥ 4200 h\n(开阔)"]
    cols = ["#7f1d1d", "#dc2626", "#f59e0b", "#16a34a"]
    cnt = [(v < 3600).sum(), ((v >= 3600) & (v < 3900)).sum(),
           ((v >= 3900) & (v < 4200)).sum(), (v >= 4200).sum()]
    pct = [c / len(v) * 100 for c in cnt]
    bars = ax.barh(labels, pct, color=cols, alpha=0.88, height=0.62)
    for b, pc, c in zip(bars, pct, cnt):
        ax.text(pc + 0.6, b.get_y() + b.get_height() / 2, f"{pc:.1f}%  ({c:,} 像元)",
                va="center", fontsize=9.5)
    ax.set_xlabel("占有效面积比例 (%)", fontsize=10)
    ax.set_xlim(0, max(pct) * 1.32)
    ax.invert_yaxis()
    ax.set_title("日照等级面积占比", fontsize=10.5)
    ax.grid(axis="x", ls=":", alpha=0.5)

    fig.suptitle("图7  年日照时数统计", fontsize=12, y=1.02)
    fig.tight_layout()
    fig.savefig(os.path.join(FIG, "F7_日照统计.png"), bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    for fn in [f1, f2, f3, f4, f5, f6, f7]:
        fn()
        print("OK", fn.__name__)
