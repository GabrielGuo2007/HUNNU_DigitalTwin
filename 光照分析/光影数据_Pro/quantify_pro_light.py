# -*- coding: utf-8 -*-
"""
从 Pro 内实测截图反算光影参数（不重跑 Pro，arcpy 已不可用）。
数据来源：
  p11/*.png        Pro 场景 exportToPNG，同一机位，成对（阴影开/关）
  p12/f00..f17.png Pro 场景 18 帧太阳扫描
输出：pro_light_data.json + 控制台表格
"""
import os, sys, json, math
import numpy as np
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
ROOT = r"C:\3d\大作业\天球"
P11 = os.path.join(ROOT, "p11")
P12 = os.path.join(ROOT, "p12")


def load(p):
    return np.asarray(Image.open(p).convert("RGB")).astype(np.int16)


def shadow_depth(on_path, off_path):
    """影子深度 = 同一批像元「关阴影亮度 − 开阴影亮度」/ 关阴影亮度

    早期写法（p11 原脚本）用 mask 区均值 vs 非 mask 区均值，有严重的
    选择偏差：能被检出「变暗 > 20」的只有本来就亮的像素（天空、白墙、
    正对阳光的墙面），于是环境光一高就得出阴影区比受光区还亮的怪值。
    这里改为逐像元配对，度量的是「阴影砍掉了多少光」，物理上单调且无偏。
    """
    a, b = load(on_path), load(off_path)
    if a.shape != b.shape:
        return None
    lum_on = a.mean(axis=2)
    lum_off = b.mean(axis=2)
    mask = (lum_off - lum_on) > 20
    if mask.sum() < 500:
        return None
    off_m = float(lum_off[mask].mean())
    on_m = float(lum_on[mask].mean())
    return dict(
        lit=off_m,                       # 受光态（关阴影）
        shadow=on_m,                     # 阴影态（开阴影）
        contrast=(off_m - on_m) / max(off_m, 1e-6),
        px=int(mask.sum()), ratio=float(mask.sum()) / mask.size,
        mean=float(lum_on.mean()))


# ---- p11 组合表（tag, ambient, AO, EDL）----
COMBOS = [
    ("A_amb48_aooFF", 48, False, False),
    ("B_amb48_aOON", 48, True, False),
    ("C_amb48_edlON", 48, False, True),
    ("D_amb40_aoOFF", 40, False, False),
    ("E_amb32_aoOFF", 32, False, False),
    ("F_amb56_aoOFF", 56, False, False),
    ("D_amb75", 75, False, False),
]

print("=" * 78)
print("一、环境光 → 影子深度（Pro 场景实测，机位固定：东北侧俯视 22°）")
print("=" * 78)
print("%-18s %5s %4s %4s %8s %8s %8s %9s" %
      ("组合", "环境光", "AO", "EDL", "整幅均值", "受光区", "阴影区", "影子深度"))

rows = []
for tag, amb, ao, edl in COMBOS:
    on = os.path.join(P11, tag + ".png")
    off = os.path.join(P11, tag + "_noShadow.png")
    if not (os.path.exists(on) and os.path.exists(off)):
        print("  %-18s 缺图" % tag)
        continue
    r = shadow_depth(on, off)
    if r is None:
        print("  %-18s 阴影过少" % tag)
        continue
    r.update(tag=tag, ambient=amb, ao=ao, edl=edl)
    rows.append(r)
    print("%-18s %5d %4s %4s %8.1f %8.1f %8.1f %8.1f%%" %
          (tag, amb, "开" if ao else "关", "开" if edl else "关",
           r["mean"], r["lit"], r["shadow"], r["contrast"] * 100))

# ---- 纯环境光序列（AO/EDL 全关），按 ambient 排序 ----
base = sorted([r for r in rows if not r["ao"] and not r["edl"]],
              key=lambda r: r["ambient"])
print("\n纯环境光序列（AO/EDL 关）：")
for r in base:
    print("  环境光 %2d  →  影子深度 %5.1f%%   阴影占比 %5.1f%%" %
          (r["ambient"], r["contrast"] * 100, r["ratio"] * 100))

# ---- 对照：AO / EDL 对影子深度的增益（同 ambient=48）----
a48 = next((r for r in rows if r["tag"] == "A_amb48_aooFF"), None)
print("\n48 环境光下的三个对照：")
for tg, nm in [("A_amb48_aooFF", "AO关 EDL关（基线）"),
               ("B_amb48_aOON", "AO开 EDL关"),
               ("C_amb48_edlON", "AO关 EDL开")]:
    r = next((x for x in rows if x["tag"] == tg), None)
    if r:
        gain = "" if a48 is None or tg == "A_amb48_aooFF" else \
               "   Δ%+.1f pp" % ((r["contrast"] - a48["contrast"]) * 100)
        print("  %-18s %8.1f%%%s" % (nm, r["contrast"] * 100, gain))

# ---- p12 太阳扫描：18 帧的已知角度 + 阴影像元占比 ----
print("\n" + "=" * 78)
print("二、太阳扫描 18 帧（Pro 内逐帧渲染，ambient=47，阴影开）")
print("=" * 78)
N, T0, T1 = 18, 0.12, 0.88
sweep = []
# 用 f00 关阴影做基线不可得（p12 没存），改用帧间差分估计阴影活动区
imgs = []
for i in range(N):
    p = os.path.join(P12, "f%02d.png" % i)
    if not os.path.exists(p):
        continue
    imgs.append(load(p))
if imgs:
    # 以全帧中位数为"无影底图"近似，量化每帧相对中位图的暗区面积
    stack = np.stack([im.mean(axis=2) for im in imgs])
    med = np.median(stack, axis=0)
    print("%3s %6s %8s %8s %9s %9s" % ("帧", "t", "方位角", "高度角", "暗区占比", "均亮度"))
    for i in range(len(imgs)):
        t = T0 + (T1 - T0) * i / (N - 1.0)
        az = 90.0 + 180.0 * t
        alt = max(4.0, 34.65 * math.sin(math.pi * t))
        dark = float((stack[i] < med - 12).mean())
        sweep.append(dict(frame=i, t=round(t, 4), az=round(az, 2),
                          alt=round(alt, 2), dark=round(dark, 4),
                          mean=round(float(stack[i].mean()), 2)))
        print("%3d %6.3f %8.2f %8.2f %8.1f%% %9.1f" %
              (i, t, az, alt, dark * 100, stack[i].mean()))

# ---- 落盘 ----
out = dict(
    presets=[
        dict(key="01_晴", name="晴", ambient=44, shadows=True, atmos=False,
             cloudCover=0.15, effect="None", note="阴影开 · 太阳光柱"),
        dict(key="02_少云", name="少云", ambient=47, shadows=True, atmos=False,
             cloudCover=0.30, effect="None", note="阴影开 · 淡光柱"),
        dict(key="03_多云", name="多云", ambient=52, shadows=True, atmos=False,
             cloudCover=0.55, effect="None", note="阴影开 · 云隙光"),
        dict(key="04_阴天", name="阴天", ambient=62, shadows=True, atmos=False,
             cloudCover=0.80, effect="None", note="阴影弱 · 漫射光"),
        dict(key="05_雾", name="雾", ambient=74, shadows=False, atmos=False,
             cloudCover=0.60, effect="None", note="阴影关 · 浓雾"),
        dict(key="06_雨", name="雨", ambient=70, shadows=False, atmos=False,
             cloudCover=0.06, effect="Rainy", precipitation=0.60,
             windSpeed=18, windDirection=60, cloudBaseElevation=500,
             note="阴影关 · 原生降雨"),
    ],
    sun=dict(baked_azimuth=229.73, baked_altitude=22.29,
             arc_start_az=90.0, arc_end_az=270.0, arc_max_alt=34.65,
             arc_min_alt=4.0, t_min=0.07, t_max=0.93,
             formula="az=90+180t ; alt=max(4, 34.65*sin(pi*t))"),
    shadow_depth=[dict(ambient=r["ambient"], ao=r["ao"], edl=r["edl"],
                       contrast=round(r["contrast"], 4),
                       lit=round(r["lit"], 2), shadow=round(r["shadow"], 2),
                       ratio=round(r["ratio"], 4), px=r["px"],
                       mean=round(r["mean"], 2)) for r in rows],
    sweep=sweep,
)
with open(os.path.join(os.path.dirname(__file__), "pro_light_data.json"), "w",
          encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)

# 控制台收尾：给出可直接写进报告的结论
if base:
    lo, hi = base[0], base[-1]
    print("\n结论：环境光 %d → %d，影子深度 %.1f%% → %.1f%%"
          % (lo["ambient"], hi["ambient"], lo["contrast"] * 100, hi["contrast"] * 100))
print("\nJSON -> pro_light_data.json")
