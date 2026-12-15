# -*- coding: utf-8 -*-
"""Pro 光影参数可视化：全部数值来自插件源码硬编码值与 Pro 内实测截图反算。"""
import os, sys, json, math
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

sys.stdout.reconfigure(encoding="utf-8")
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.facecolor"] = "white"

HERE = os.path.dirname(os.path.abspath(__file__))
FIG = os.path.join(HERE, "figs")
os.makedirs(FIG, exist_ok=True)
D = json.load(open(os.path.join(HERE, "pro_light_data.json"), encoding="utf-8"))

INK = "#1f2937"
MUTED = "#6b7280"
SUN = "#e8a33d"
SKY = "#3f6f9f"
WARM = "#c2622d"


def clean(ax, grid="y"):
    for k in ("top", "right"):
        ax.spines[k].set_visible(False)
    for k in ("left", "bottom"):
        ax.spines[k].set_color("#cbd5e1")
    ax.tick_params(colors=MUTED, labelsize=9)
    if grid:
        ax.grid(axis=grid, ls=":", color="#d8dee6", lw=0.9)
        ax.set_axisbelow(True)


# ================= G1 六预设参数 =================
def g1():
    ps = D["presets"]
    names = [p["name"] for p in ps]
    amb = [p["ambient"] for p in ps]
    cc = [p["cloudCover"] for p in ps]
    sh = [p["shadows"] for p in ps]
    x = np.arange(len(ps))

    fig, ax = plt.subplots(figsize=(10.2, 5.0), dpi=210)
    bars = ax.bar(x, amb, width=0.52, color=SUN, alpha=0.88,
                  edgecolor="white", linewidth=1.2, zorder=3, label="环境光 AmbientLight")
    for b, v in zip(bars, amb):
        ax.text(b.get_x() + b.get_width() / 2, v + 1.6, str(v), ha="center",
                fontsize=10.5, weight="bold", color=WARM, zorder=5)
    ax.set_ylim(0, 88)
    ax.set_ylabel("环境光 AmbientLight（0–100）", fontsize=10.5, color=WARM)
    ax.set_xticks(x)
    # 把「阴影 / 特效」并进刻度标签，避免与轴标签抢位置
    labels = []
    for p in ps:
        s_flag = "阴影开" if p["shadows"] else "阴影关"
        e_flag = "降雨特效" if p["effect"] != "None" else "无特效"
        labels.append(f"{p['name']}\n{s_flag} · {e_flag}")
    ax.set_xticklabels(labels, fontsize=10, linespacing=1.7)
    ax.tick_params(axis="x", colors=INK, pad=8)
    clean(ax)

    ax2 = ax.twinx()
    ax2.plot(x, cc, "-o", color=SKY, lw=2.4, ms=8, mfc="white", mew=2,
             zorder=6, label="天球云量 CloudCover")
    for i, v in enumerate(cc):
        # 与柱顶数字同一高度就下移，避免叠字
        right_y = v / 1.02 * 88.0
        clash = abs(right_y - (amb[i] + 1.6)) < 9
        ax2.annotate(f"{v:.2f}", (x[i], v), textcoords="offset points",
                     xytext=(0, -20 if clash else 13),
                     ha="center", fontsize=9.2, color=SKY, weight="bold",
                     bbox=dict(boxstyle="round,pad=0.15", fc="white",
                               ec="none", alpha=0.85) if clash else None)
    ax2.set_ylim(0, 1.02)
    ax2.set_ylabel("云量 CloudCover（0–1）", fontsize=10.5, color=SKY)
    ax2.tick_params(colors=MUTED, labelsize=9)
    for k in ("top", "left"):
        ax2.spines[k].set_visible(False)
    ax2.spines["right"].set_color("#cbd5e1")

    # 阴影/特效已并入刻度标签（见上），此处不再单列
    ax.set_title("图1  六套天气预设的 Pro 光照参数（源码硬编码，逐项写入 CIM.Illumination）",
                 fontsize=12.5, pad=14, color=INK)
    fig.text(0.5, 0.008, "太阳方位/高度固定为 229.73° / 22.29°（与天球贴图烘焙位置一致），不随预设变化",
             ha="center", fontsize=9, color=MUTED)
    fig.subplots_adjust(bottom=0.20, top=0.88, left=0.09, right=0.90)
    fig.savefig(os.path.join(FIG, "G1_六预设光照参数.png"))
    plt.close(fig)


# ================= G2 环境光 → 影子深度 =================
def g2():
    sd = [r for r in D["shadow_depth"] if r["ao"] is False and r["edl"] is False
          and r["ambient"] <= 56]
    sd.sort(key=lambda r: r["ambient"])
    a = [r["ambient"] for r in sd]
    c = [r["contrast"] * 100 for r in sd]

    fig, ax = plt.subplots(figsize=(9.4, 5.2), dpi=210)
    # 三档预置背景
    for v, nm, col in [(32, "深", "#fee2e2"), (44, "中", "#fef3c7"), (58, "浅", "#dcfce7")]:
        ax.axvline(v, color="#cbd5e1", ls="--", lw=1.2, zorder=1)
        ax.text(v, 53.5, f"{nm}档 {v}", ha="center", fontsize=9,
                color=MUTED, bbox=dict(boxstyle="round,pad=0.22", fc="white",
                                       ec="#e2e8f0", lw=0.8))

    ax.plot(a, c, "-o", color=WARM, lw=2.8, ms=10, mfc="white", mew=2.4, zorder=5)
    for i, v in enumerate(c):
        ax.annotate(f"{v:.1f}%", (a[i], v), textcoords="offset points",
                    xytext=(0, -20 if i in (0, 1) else 14), ha="center",
                    fontsize=10, weight="bold", color=WARM)

    # 线性拟合趋势
    k, b = np.polyfit(a, c, 1)
    xx = np.linspace(min(a) - 2, max(a) + 4, 20)
    ax.plot(xx, k * xx + b, ":", color=WARM, lw=1.6, alpha=0.7, zorder=4,
            label=f"线性趋势  {k:.2f} pp / 单位环境光")
    ax.legend(loc="upper right", fontsize=9.5, frameon=False)

    ax.set_xlim(min(a) - 3, max(a) + 5)
    ax.set_ylim(25, 57)
    ax.set_xlabel("环境光 AmbientLight", fontsize=10.5)
    ax.set_ylabel("影子深度（阴影区光损失率 %）", fontsize=10.5)
    clean(ax)
    ax.set_title("图2  环境光是 Pro 里唯一的阴影浓度旋钮（实测，同一机位逐像元配对）",
                 fontsize=12, pad=13, color=INK)
    fig.text(0.5, 0.008,
             "口径：同一批像元「关阴影亮度 − 开阴影亮度」÷ 关阴影亮度。"
             "环境光每 +1，影子浅约 0.7 个百分点",
             ha="center", fontsize=8.8, color=MUTED)
    fig.subplots_adjust(bottom=0.17)
    fig.savefig(os.path.join(FIG, "G2_环境光与影子深度.png"))
    plt.close(fig)


# ================= G3 太阳轨迹 =================
def g3():
    S = D["sun"]
    t = np.linspace(S["t_min"], S["t_max"], 400)
    az = S["arc_start_az"] + (S["arc_end_az"] - S["arc_start_az"]) * t
    alt = np.maximum(S["arc_min_alt"], S["arc_max_alt"] * np.sin(np.pi * t))

    fig, ax = plt.subplots(figsize=(9.6, 5.4), dpi=210)
    ax.plot(az, alt, color=SUN, lw=3.0, zorder=4)
    ax.fill_between(az, 0, alt, color=SUN, alpha=0.13, zorder=2)

    # 烘焙点
    ba, bl = S["baked_azimuth"], S["baked_altitude"]
    ax.plot([ba], [bl], "o", ms=13, color="#b91c1c", mec="white", mew=2, zorder=7)
    ax.annotate(f"天球贴图烘焙的太阳\n{ba}° / {bl}°   (t = {(ba-90)/180:.4f})",
                (ba, bl), textcoords="offset points", xytext=(-58, 52),
                ha="right", fontsize=9.8, color="#b91c1c", weight="bold",
                bbox=dict(boxstyle="round,pad=0.4", fc="#fef2f2", ec="#fca5a5", lw=1.0),
                arrowprops=dict(arrowstyle="-", color="#b91c1c", lw=1.2,
                                connectionstyle="arc3,rad=-0.18"))

    # 正南最高点
    ax.plot([180], [S["arc_max_alt"]], "o", ms=8, color=SKY, mec="white", mew=1.6, zorder=6)
    ax.annotate(f"正南 180°\n高度 {S['arc_max_alt']}°（轨迹峰值）",
                (180, S["arc_max_alt"]), textcoords="offset points", xytext=(0, 16),
                ha="center", fontsize=9.2, color=SKY)

    # 端点
    for tt, lb in [(S["t_min"], "起点"), (S["t_max"], "终点")]:
        a_ = S["arc_start_az"] + 180 * tt
        h_ = max(S["arc_min_alt"], S["arc_max_alt"] * math.sin(math.pi * tt))
        ax.plot([a_], [h_], "s", ms=7, color=MUTED, mec="white", mew=1.2, zorder=6)
        ax.annotate(f"{lb} t={tt}　{a_:.1f}° / {h_:.1f}°", (a_, h_),
                    textcoords="offset points", xytext=(10 if tt < 0.5 else -10, -18),
                    ha="left" if tt < 0.5 else "right", fontsize=8.8, color=MUTED)

    ax.set_xlim(84, 276)
    ax.set_ylim(0, 42)
    ax.set_xticks(range(90, 271, 30))
    ax.set_xlabel("太阳方位角（自北起顺时针）", fontsize=10.5)
    ax.set_ylabel("太阳高度角（°）", fontsize=10.5)
    clean(ax, grid="both")
    ax.set_title("图3  太阳时刻滑块的轨迹映射：az = 90 + 180t，alt = 34.65·sin(πt)",
                 fontsize=12, pad=13, color=INK)
    fig.text(0.5, 0.008,
             "峰值 34.65° 是被反解出来的：sin(π×0.776)=0.643，34.65×0.643=22.29，"
             "使轨迹恰好穿过贴图上的烘焙太阳",
             ha="center", fontsize=8.8, color=MUTED)
    fig.subplots_adjust(bottom=0.17)
    fig.savefig(os.path.join(FIG, "G3_太阳轨迹映射.png"))
    plt.close(fig)


# ================= G4 太阳扫描：暗区面积 =================
def g4():
    sw = D["sweep"]
    if not sw:
        print("G4 跳过：无 sweep 数据")
        return
    az = [s["az"] for s in sw]
    dark = [s["dark"] * 100 for s in sw]
    alt = [s["alt"] for s in sw]

    fig, ax = plt.subplots(figsize=(10.2, 5.0), dpi=210)
    ax.bar(az, dark, width=4.2, color="#8fa8bd", alpha=0.85,
           edgecolor="white", linewidth=0.8, zorder=3, label="画面暗区占比")
    ax.set_ylim(0, 80)
    ax.set_xlabel("太阳方位角（°）", fontsize=10.5)
    ax.set_ylabel("画面暗区占比（%）", fontsize=10.5, color="#41586e")
    clean(ax)
    ax.set_xticks(range(120, 251, 30))

    ax2 = ax.twinx()
    ax2.plot(az, alt, "-o", color=SUN, lw=2.4, ms=5.5, zorder=6, label="太阳高度角")
    ax2.set_ylim(0, 42)
    ax2.set_ylabel("太阳高度角（°）", fontsize=10.5, color=WARM)
    ax2.tick_params(colors=MUTED, labelsize=9)
    for k in ("top", "left"):
        ax2.spines[k].set_visible(False)
    ax2.spines["right"].set_color("#cbd5e1")

    hs, ls = ax.get_legend_handles_labels()
    hs2, ls2 = ax2.get_legend_handles_labels()
    ax.legend(hs + hs2, ls + ls2, loc="upper center", fontsize=9.5, frameon=False, ncol=2)

    ax.set_title("图4  太阳扫过 18 帧：太阳越低，画面被阴影覆盖越多（Pro 内逐帧渲染）",
                 fontsize=12, pad=13, color=INK)
    fig.text(0.5, 0.008,
             "暗区 = 该帧比 18 帧中位图暗 12 灰度以上的像元；画面固定机位俯视建筑群",
             ha="center", fontsize=8.8, color=MUTED)
    fig.subplots_adjust(bottom=0.17, right=0.90)
    fig.savefig(os.path.join(FIG, "G4_太阳扫描暗区面积.png"))
    plt.close(fig)


if __name__ == "__main__":
    for fn in (g1, g2, g3, g4):
        fn()
        print("OK", fn.__name__)
