import os
import subprocess
import sys

# 用法：python build_release.py [项目相对路径]
#   默认构建 Campus3D.ProAddin（产物 .esriAddinX 并自动注册到本机 Pro）
#   也可构建 Campus3D.Cli 等纯 .NET 项目
WD = os.path.dirname(os.path.abspath(__file__))
MSBUILD = r"C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\amd64\MSBuild.exe"
PROJ = sys.argv[1] if len(sys.argv) > 1 else r"Campus3D.ProAddin\Campus3D.ProAddin.csproj"
IS_ADDIN = "ProAddin" in PROJ

# bash 会话缺 Windows 路径变量会让 NuGet 抛 path1；在这里补齐
env = dict(os.environ)
env.update({
    "APPDATA": r"C:\Users\asus\AppData\Roaming",
    "ProgramData": r"C:\ProgramData",
    "PROGRAMDATA": r"C:\ProgramData",
    "ProgramFiles": r"C:\Program Files",
    "PROGRAMFILES": r"C:\Program Files",
    "ProgramFiles(x86)": r"C:\Program Files (x86)",
    "SystemRoot": r"C:\WINDOWS",
    "windir": r"C:\WINDOWS",
    "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
    "DOTNET_NOLOGO": "1",
})

r0 = subprocess.run(["dotnet", "restore", PROJ], cwd=WD, env=env,
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
print("RESTORE_RC=", r0.returncode)
if r0.returncode != 0:
    print(r0.stdout[-2000:])

# Add-in 必须用 VS 的 MSBuild（Pro SDK 打包任务依赖 CodeTaskFactory，dotnet build 不支持）
if IS_ADDIN:
    cmd = [MSBUILD, PROJ, "-p:Configuration=Release", "-v:m", "-nologo"]
else:
    cmd = ["dotnet", "build", PROJ, "-c", "Release", "-v:m", "--nologo", "--no-restore"]

r = subprocess.run(cmd, cwd=WD, env=env, capture_output=True, text=True,
                   encoding="utf-8", errors="replace")
print("BUILD_RC=", r.returncode)
print(r.stdout[-5000:])
if r.stderr.strip():
    print("STDERR:", r.stderr[-2000:])
sys.exit(r.returncode)
