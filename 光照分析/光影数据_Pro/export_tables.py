# -*- coding: utf-8 -*-
"""导出 Pro 光影数据表（CSV）+ 整理 Pro 原始渲染证据图。"""
import os, sys, json, csv, math, shutil
import numpy as np
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
EVID = os.path.join(HERE, "evidence")
os.makedirs(DATA, exist_ok=True)
os.makedirs(EVID, exist_ok=True)
D = json.load(open(os.path.join(HERE, "pro_light_data.json"), encoding="utf-8"))
ROOT = r"C:\3d\大作业\天球"


def w(name, header, rows):
    p = os.path.join(DATA, name)
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        cw = csv.writer(f)
        cw.writerow(header)
        cw.writerows(rows)
    print("  %-34s %d 行" % (name, len(rows)))


# 1 六预设
h = ["序号", "预设Key", "名称", "环境光AmbientLight", "阴影ShowShadows3D",
     "大气ShowAtmosphericEffects", "云量CloudCover", "原生特效", "降雨强度",
     "风速km/h", "风向°", "云底高m", "面板说明"]
rows = []
for i, p in enumerate(D["presets"], 1):
    rows.append([i, p["key"], p["name"], p["ambient"],
                 "开" if p["shadows"] else "关",
                 "开" if p["atmos"] else "关",
                 p["cloudCover"], p["effect"],
                 p.get("precipitation", ""), p.get("windSpeed", ""),
                 p.get("windDirection", ""), p.get("cloudBaseElevation", ""), p["note"]])
w("01_六预设光照参数.csv", h, rows)

# 2 影子深度实测
h = ["环境光", "环境光遮蔽AO", "视线轮廓EDL", "受光态亮度", "阴影态亮度",
     "影子深度%", "检出阴影像元", "阴影像元占比%", "整幅平均亮度"]
rows = []
for r in sorted(D["shadow_depth"], key=lambda r: (r["ambient"], r["ao"])):
    rows.append([r["ambient"], "开" if r["ao"] else "关", "开" if r["edl"] else "关",
                 round(r["lit"], 2), round(r["shadow"], 2),
                 round(r["contrast"] * 100, 2), r["px"],
                 round(r["ratio"] * 100, 2), round(r["mean"], 2)])
w("02_环境光与影子深度实测.csv", h, rows)

# 3 太阳轨迹采样
S = D["sun"]
h = ["滑块t", "方位角°", "高度角°", "Pro相机heading", "影长比L/H", "备注"]
rows = []
for t in [round(x * 0.05, 2) for x in range(21)]:
    az = S["arc_start_az"] + 180.0 * t
    alt = max(S["arc_min_alt"], S["arc_max_alt"] * math.sin(math.pi * t))
    heading = (360 - az) % 360          # Pro: heading 0=北、顺时针? 见报告说明
    ratio = "" if alt <= 0 else round(1 / math.tan(math.radians(alt)), 3)
    note = ""
    if abs(t - 0.776) < 0.03:
        note = "天球贴图烘焙位置"
    if abs(az - 180) < 5:
        note = "正南·轨迹峰值"
    if t < S["t_min"] or t > S["t_max"]:
        note = "超出滑块范围"
    rows.append([t, round(az, 2), round(alt, 2), round(heading, 2), ratio, note])
w("03_太阳轨迹采样.csv", h, rows)

# 4 太阳扫描 18 帧
h = ["帧", "滑块t", "太阳方位角°", "太阳高度角°", "画面暗区占比%", "整帧平均亮度"]
rows = [[s["frame"], s["t"], s["az"], s["alt"],
         round(s["dark"] * 100, 2), s["mean"]] for s in D["sweep"]]
w("04_太阳扫描18帧.csv", h, rows)

# ---- 证据图：直接取 Pro 渲染原图 + 缩小关键帧拼图 ----
print("\n证据图：")


def fill_blank(im, box, color=(255, 255, 255)):
    """把拼图里空出来的黑格填白（M_bright_vs_shadow 最后一格是空的）"""
    from PIL import ImageDraw
    im = im.convert("RGB")
    ImageDraw.Draw(im).rectangle(box, fill=color)
    return im


pairs = [
    (os.path.join(ROOT, "p11", "M_shadow_tune.png"),
     "E1_Pro内实测_六档环境光影子对照.png", None, None),
    (os.path.join(ROOT, "p11", "M_bright_vs_shadow.png"),
     "E2_Pro内实测_亮度与影子权衡.png", 1200, (600, 638, 1240, 1320)),
    (os.path.join(ROOT, "p12", "太阳扫过_关键帧.png"),
     "E3_Pro内渲染_太阳扫过关键帧.png", 1100, None),
    (os.path.join(ROOT, "p12", "影子位移_前后对比.png"),
     "E4_Pro内渲染_影子位移前后对比.png", 1300, None),
    (os.path.join(ROOT, "p12", "太阳扫过_影子动画.gif"),
     "E5_Pro内渲染_影子动画.gif", None, None),
]
for src, dst, maxw, blank in pairs:
    if not os.path.exists(src):
        print("  缺:", os.path.basename(src))
        continue
    out = os.path.join(EVID, dst)
    if src.lower().endswith(".gif"):
        shutil.copy2(src, out)
    else:
        im = Image.open(src)
        if blank:
            im = fill_blank(im, blank)
        if maxw and im.width > maxw:
            r = maxw / im.width
            im = im.resize((maxw, int(im.height * r)), Image.LANCZOS)
        im.convert("RGB").save(out, quality=90, optimize=True)
    print("  %-40s %.1f KB" % (dst, os.path.getsize(out) / 1024))

print("\n完成")
