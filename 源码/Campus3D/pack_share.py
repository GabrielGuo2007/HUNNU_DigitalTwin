# -*- coding: utf-8 -*-
"""把分享包目录打成 zip（带顶层文件夹，解压即得完整结构）。"""
import zipfile
from pathlib import Path

SHARE = Path(r"C:\Users\asus\WorkBuddy\2026-10-26-14-58-25\Campus3D\_share")
SRC = SHARE / "Campus3D_校园三维_v0.1"
OUT = SHARE / "Campus3D_校园三维_v0.1.zip"

if OUT.exists():
    OUT.unlink()

files = sorted(p for p in SRC.rglob("*") if p.is_file())
with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for p in files:
        arc = Path(SRC.name) / p.relative_to(SRC)
        z.write(p, arcname=arc.as_posix())

with zipfile.ZipFile(OUT) as z:
    bad = z.testzip()
    print("testzip:", bad or "OK")
    print(f"条目数: {len(z.namelist())}")
    print(f"压缩包: {OUT}  {OUT.stat().st_size/1024:.1f} KB")

print("\n条目预览:")
with zipfile.ZipFile(OUT) as z:
    for n in z.namelist()[:6]:
        print("  ", n, "→", z.getinfo(n).filename)
