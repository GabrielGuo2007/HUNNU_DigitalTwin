# -*- coding: utf-8 -*-
"""md2html.py — 将光影报告转为自包含 HTML（图片 base64 内嵌）"""
import sys, os, re, base64, html

sys.stdout.reconfigure(encoding="utf-8")
BASE = r"C:\3d\大作业\光影数据"
SRC = os.path.join(BASE, "Pro光影数据报告.md")
DST = os.path.join(BASE, "Pro光影数据报告.html")

md = open(SRC, encoding="utf-8").read()


WEB = os.path.join(BASE, "_web")
os.makedirs(WEB, exist_ok=True)
LIMIT = 350 * 1024          # 超过这个体积就压一份内嵌版，原图保留


def shrink(p):
    """把大图压成适合内嵌的版本，返回新路径"""
    from PIL import Image
    key = re.sub(r"[^0-9A-Za-z\u4e00-\u9fa5]+", "_", os.path.relpath(p, BASE))
    if p.lower().endswith(".gif"):
        out = os.path.join(WEB, key + "_s.gif")
        if os.path.exists(out):
            return out
        im = Image.open(p)
        frames, durs, k = [], [], 0
        try:
            while True:
                if k % 2 == 0:                      # 隔帧取样，帧数减半
                    f = im.copy().convert("RGB")
                    w = 400
                    frames.append(f.resize((w, int(f.height * w / f.width)), Image.LANCZOS))
                    durs.append(im.info.get("duration", 120) * 2)
                k += 1
                im.seek(im.tell() + 1)
        except EOFError:
            pass
        frames[0].save(out, save_all=True, append_images=frames[1:],
                       duration=durs, loop=0, optimize=True)
        return out
    out = os.path.join(WEB, key + ".jpg")
    im = Image.open(p).convert("RGB")
    if im.width > 1200:
        im = im.resize((1200, int(im.height * 1200 / im.width)), Image.LANCZOS)
    im.save(out, quality=82, optimize=True)
    return out


def img_b64(rel):
    p = os.path.join(BASE, rel)
    if not os.path.exists(p):
        return None
    if os.path.getsize(p) > LIMIT:
        p = shrink(p)
    ext = os.path.splitext(p)[1].lstrip(".").lower()
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    return f"data:{mime};base64," + base64.b64encode(open(p, "rb").read()).decode()


GREEK = {
    "varphi": "φ", "delta": "δ", "varepsilon": "ε", "epsilon": "ε", "lambda": "λ",
    "theta": "θ", "omega": "ω", "pi": "π", "sigma": "σ", "mu": "μ", "alpha": "α",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "cos": "cos", "sin": "sin", "tan": "tan", "log": "log",
    "quad": "\u2003", "cdot": "·", "times": "×", "pm": "±", "approx": "≈",
    "le": "≤", "ge": "≥", "neq": "≠", "infty": "∞", "degree": "°",
}


def latex_to_html(t):
    t = t.replace("%", "%")
    # 反斜杠命令
    def repl(m):
        k = m.group(1)
        return GREEK.get(k, k)
    t = re.sub(r"\\([A-Za-z]+)", repl, t)
    t = t.replace("\\,", "").replace("\\;", " ").replace("\\!", "")
    t = t.replace("\\left", "").replace("\\right", "")
    # 上下标
    t = re.sub(r"_\{([^{}]*)\}", r"<sub>\1</sub>", t)
    t = re.sub(r"\^\{([^{}]*)\}", r"<sup>\1</sup>", t)
    t = re.sub(r"_([A-Za-z0-9])", r"<sub>\1</sub>", t)
    t = re.sub(r"\^([A-Za-z0-9])", r"<sup>\1</sup>", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def fmt_inline(t):
    t = html.escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"`(.+?)`", r"<code>\1</code>", t)
    # 先块级公式，再行内
    t = re.sub(r"\$\$(.+?)\$\$", lambda m: "<div class='mathblock'>" + latex_to_html(m.group(1)) + "</div>", t)
    t = re.sub(r"\$([^$]+?)\$", lambda m: "<span class='math'>" + latex_to_html(m.group(1)) + "</span>", t)
    return t


def convert(src):
    lines = src.split("\n")
    out, i = [], 0
    toc = []
    while i < len(lines):
        ln = lines[i]
        s = ln.strip()

        # 代码块
        if s.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(html.escape(lines[i]))
                i += 1
            i += 1
            out.append("<pre><code>" + "\n".join(buf) + "</code></pre>")
            continue

        # 图片
        m = re.match(r"!\[(.*?)\]\((.*?)\)", s)
        if m:
            alt, rel = m.group(1), m.group(2)
            b = img_b64(rel)
            if b:
                out.append(f"<figure><img src='{b}' alt='{html.escape(alt)}'>"
                           f"<figcaption>{html.escape(alt)}</figcaption></figure>")
            i += 1
            continue

        # 标题
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            lv = len(m.group(1))
            txt = m.group(2)
            anchor = f"h{i}"
            if lv == 2:
                toc.append((anchor, txt))
            out.append(f"<h{lv} id='{anchor}'>{fmt_inline(txt)}</h{lv}>")
            i += 1
            continue

        # 表格
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            header = [c.strip() for c in s.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            t = ["<div class='tw'><table><thead><tr>"]
            t += [f"<th>{fmt_inline(c)}</th>" for c in header]
            t.append("</tr></thead><tbody>")
            for r in rows:
                t.append("<tr>" + "".join(f"<td>{fmt_inline(c)}</td>" for c in r) + "</tr>")
            t.append("</tbody></table></div>")
            out.append("".join(t))
            continue

        # 引用
        if s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append("<blockquote>" + fmt_inline(" ".join(buf)) + "</blockquote>")
            continue

        # 无序列表
        if re.match(r"^[-*]\s+", s):
            buf = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                buf.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            out.append("<ul>" + "".join(f"<li>{fmt_inline(x)}</li>" for x in buf) + "</ul>")
            continue

        # 有序列表
        if re.match(r"^\d+\.\s+", s):
            buf = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                buf.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            out.append("<ol>" + "".join(f"<li>{fmt_inline(x)}</li>" for x in buf) + "</ol>")
            continue

        # 分割线
        if s in ("---", "***"):
            out.append("<hr>")
            i += 1
            continue

        if not s:
            i += 1
            continue

        # 段落（合并连续行）
        buf = [s]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(
                r"^(#{1,4}\s|\||>|```|!\[|[-*]\s|\d+\.\s|---$)", lines[i].strip()):
            buf.append(lines[i].strip())
            i += 1
        out.append(f"<p>{fmt_inline(' '.join(buf))}</p>")
    return "\n".join(out), toc


body, toc = convert(md)

nav = "".join(f"<a href='#{a}'>{html.escape(t)}</a>" for a, t in toc)

HTML = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pro 光影数据报告 · SkyDome 天气光影系统</title>
<style>
:root{{
  --ink:#1f2328; --sub:#57606a; --line:#e3e6ea; --bg:#ffffff;
  --accent:#b45309; --accent2:#0f4c81; --soft:#fdf9f3;
}}
*{{box-sizing:border-box}}
body{{margin:0;background:#f4f5f7;color:var(--ink);
  font-family:"Microsoft YaHei","PingFang SC","Segoe UI",system-ui,sans-serif;
  font-size:15.5px;line-height:1.85;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:1180px;margin:0 auto;padding:0 0 80px;display:flex;gap:0;align-items:flex-start}}
nav{{position:sticky;top:0;width:250px;flex:0 0 250px;max-height:100vh;overflow:auto;
  padding:26px 16px 40px;font-size:13px;color:var(--sub);background:#f4f5f7}}
nav b{{display:block;color:var(--ink);font-size:12px;letter-spacing:.14em;
  text-transform:uppercase;margin:0 0 12px 10px}}
nav a{{display:block;padding:5px 10px;color:var(--sub);text-decoration:none;
  border-left:2px solid transparent;border-radius:0 4px 4px 0}}
nav a:hover{{color:var(--accent);background:#fff;border-left-color:var(--accent)}}
main{{flex:1;background:var(--bg);padding:52px 62px 90px;min-width:0;
  box-shadow:0 0 0 1px var(--line)}}
h1{{font-size:31px;line-height:1.35;margin:0 0 6px;letter-spacing:-.01em}}
h1+hr{{margin:22px 0 30px;border:0;border-top:3px solid var(--accent);width:74px}}
h2{{font-size:22px;margin:52px 0 16px;padding-bottom:9px;border-bottom:1px solid var(--line);
  letter-spacing:-.005em}}
h3{{font-size:17px;margin:32px 0 12px;color:var(--accent2)}}
p{{margin:12px 0}}
strong{{color:#0b0d0f;font-weight:700}}
code{{background:#f3f4f6;padding:1.5px 6px;border-radius:4px;
  font-family:"Cascadia Code",Consolas,monospace;font-size:.9em;color:#b91c1c}}
.math{{font-family:"Cambria Math","Times New Roman",Georgia,serif;color:#1d4ed8;
  background:#f5f8ff;padding:1px 5px;border-radius:3px;white-space:nowrap}}
.mathblock{{font-family:"Cambria Math","Times New Roman",Georgia,serif;color:#1d4ed8;
  background:#f5f8ff;padding:12px 16px;border-radius:6px;margin:14px 0;
  text-align:center;font-size:16px;border-left:3px solid #93b4e0}}
.math sub,.math sup,.mathblock sub,.mathblock sup{{font-size:.72em}}
pre{{background:#1f2328;color:#e6edf3;padding:16px 20px;border-radius:8px;
  overflow:auto;font-size:13px;line-height:1.65;margin:16px 0}}
pre code{{background:none;color:inherit;padding:0;font-size:inherit}}
.tw{{overflow-x:auto;margin:18px 0;border:1px solid var(--line);border-radius:8px}}
table{{border-collapse:collapse;width:100%;font-size:13.8px}}
th{{background:#f7f8fa;font-weight:700;text-align:left;padding:10px 13px;
  border-bottom:2px solid var(--line);white-space:nowrap}}
td{{padding:9px 13px;border-bottom:1px solid #eef0f3;vertical-align:top}}
tbody tr:last-child td{{border-bottom:0}}
tbody tr:hover{{background:var(--soft)}}
blockquote{{margin:18px 0;padding:12px 18px;background:var(--soft);
  border-left:4px solid var(--accent);color:#4b5563;border-radius:0 6px 6px 0}}
blockquote p{{margin:4px 0}}
figure{{margin:26px 0;text-align:center}}
figure img{{max-width:100%;border:1px solid var(--line);border-radius:8px;
  box-shadow:0 2px 14px rgba(0,0,0,.06)}}
figcaption{{margin-top:9px;font-size:12.5px;color:var(--sub)}}
ul,ol{{margin:12px 0;padding-left:26px}}
li{{margin:5px 0}}
hr{{border:0;border-top:1px solid var(--line);margin:34px 0}}
em{{color:var(--sub)}}
@media(max-width:900px){{nav{{display:none}} main{{padding:30px 22px}}}}
</style>
</head>
<body>
<div class="wrap">
<nav><b>目录</b>{nav}</nav>
<main>
{body}
</main>
</div>
</body>
</html>"""

open(DST, "w", encoding="utf-8").write(HTML)
print("写出", DST, f"{os.path.getsize(DST)/1048576:.2f} MB")
