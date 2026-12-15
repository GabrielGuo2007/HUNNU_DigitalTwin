# -*- coding: utf-8 -*-
"""组装 Campus3D 分享包：把插件产物、示例数据、Blender 脚本、源码收进一个目录。"""
import shutil
from pathlib import Path

ROOT = Path(r"C:\Users\asus\WorkBuddy\2026-10-26-14-58-25\Campus3D")
OUT = ROOT / "_share" / "Campus3D_校园三维_v0.1"

SKIP_DIRS = {"bin", "obj", ".vs", "node_modules"}


def copy_tree(src: Path, dst: Path):
    """复制目录，跳过 bin/obj。"""
    for p in src.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(src).parts):
            continue
        target = dst / p.relative_to(src)
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)


# 1-插件
plug = OUT / "1-插件"
plug.mkdir(parents=True, exist_ok=True)
shutil.copy2(
    ROOT / "Campus3D.ProAddin" / "bin" / "Release" / "net8.0-windows" / "Campus3D.ProAddin.esriAddinX",
    plug / "Campus3D.ProAddin.esriAddinX",
)

# 2-示例数据
data = OUT / "2-示例数据"
data.mkdir(parents=True, exist_ok=True)
for name in ("manifest.point.json", "manifest.sample.json"):
    shutil.copy2(ROOT / "TestData" / name, data / name)
shutil.copytree(ROOT / "TestData" / "models", data / "models", dirs_exist_ok=True)

# 3-Blender 脚本
bl = OUT / "3-Blender导出脚本"
bl.mkdir(parents=True, exist_ok=True)
shutil.copy2(ROOT / "BlenderTools" / "campus3d_export.py", bl / "campus3d_export.py")
shutil.copy2(ROOT / "BlenderTools" / "EXPORT_NOTES.txt", bl / "实测记录.txt")

# 4-源码
src = OUT / "4-源码"
src.mkdir(parents=True, exist_ok=True)
shutil.copy2(ROOT / "Campus3D.sln", src / "Campus3D.sln")
shutil.copy2(ROOT / "build_release.py", src / "build_release.py")
for proj in ("Campus3D.Core", "Campus3D.ProAddin", "Campus3D.Cli"):
    copy_tree(ROOT / proj, src / proj)

# 统计
total = 0
print("=== 分享包内容 ===")
for p in sorted(OUT.rglob("*")):
    if p.is_file():
        total += p.stat().st_size
        print(f"{p.stat().st_size:>10,}  {p.relative_to(OUT)}")
print(f"--- 合计 {total/1024:.1f} KB, {sum(1 for p in OUT.rglob('*') if p.is_file())} 个文件 ---")
