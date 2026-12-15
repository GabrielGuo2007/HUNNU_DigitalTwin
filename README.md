# Campus3D × SkyDome — 湖南师范大学校园三维建模与光影系统

基于 ArcGIS Pro SDK 的校园三维建模插件（Campus3D）与天球/天气光影插件（SkyDome），
配套 Blender 导出脚本、Python 工具箱与光照数据分析脚本。

## 目录结构

```
源码/
  Campus3D/                ArcGIS Pro 插件 + Blender 导出工具（C# / Python）
    Campus3D.ProAddin/     插件界面与导入逻辑（Config.daml + 按钮/工具）
    Campus3D.Core/         清单校验与数据模型
    Campus3D.Cli/          命令行校验
    BlenderTools/          campus3d_export.py（Blender 批量导出 GLB + manifest）
  SkyDome/                 SkyDome 插件（天球 + 天气预设 + 第一人称漫游）
  校园三维交互.pyt          ArcGIS Pro Python 工具箱（4 个工具）
光照分析/
  光影交付_地形日照/        DEM 地形遮挡与年日照计算、制图、导出
  光影数据_Pro/            Pro 内光影参数导出与截图反算
  *.md                     对应的数据报告
文档/                      全项目完成情况、答辩问答与核心代码、插件解析报告
示例数据/                  manifest 清单示例（json）
安装说明.md / 快速开始.txt
```

## 功能概览

**Campus3D 插件**
- 模型清单（manifest）选择与校验
- 按清单批量导入三维模型（GLB / DAE / OBJ），自动落位到地图坐标
- 点符号批量导入（点要素 + 图标）
- Blender 导出脚本：批量导出 GLB 并自动生成 manifest（坐标、高度、三角面数、类别）

**SkyDome 插件**
- 六套天气预设：晴 / 少云 / 多云 / 阴天 / 雾 / 雨，一键写入场景光照（CIM.Illumination）与天球贴图
- 天球模型：内法线球壳 + 自发光贴图（emissiveTexture），不受场景光照影响
- 太阳轨迹滑块（方位角/高度角）与投影方向联动
- 第一人称漫游：WASD 移动、鼠标转向、按住左键前进，支持「退出漫游」按钮切回浏览工具

**校园三维交互工具箱（.pyt）**
- 日照时刻：按天文公式计算并写入指定时刻的太阳方位/高度与光照
- 图层方案 / 环绕巡览 / 建筑信息

**光照分析**
- 地形日照：36 方位地平线角 × 全年逐时累计，输出年日照时数与专题图
- Pro 光影参数导出：六预设参数表、影子深度实测、太阳轨迹采样

## 环境要求

- ArcGIS Pro 3.x（含 .NET 6 / Pro SDK，用于编译插件）
- Python 3.11+（Pro 自带环境，或独立环境）
- 光照分析脚本依赖：`numpy scipy rasterio pyproj shapely matplotlib`

## 构建与安装

1. 用 Visual Studio 打开 `源码/Campus3D/Campus3D.sln`，还原 NuGet 后编译；
   或直接用 `build_release.py` / `pack_share.py` 生成安装包。
2. 安装：双击 `.esriAddinX`，或参考根目录 `安装说明.md`。
3. SkyDome 插件在 `源码/SkyDome/`，同样方式编译安装。
4. `校园三维交互.pyt` 放入 Pro 默认工具箱目录，或通过「添加工具箱」加载。

## 大文件的处理

模型（GLB）、场景（.aprx / .gdb）、影像（.tif）、视频与演示文稿体积大，**不纳入本仓库**
（见 `.gitignore`）。完整交付包请在 Release 或发布页下载。

## 文档

- [全项目完成情况](文档/全项目完成情况.md)
- [答辩问答与核心代码](文档/答辩问答与核心代码.md)
- [天球项目完成情况](文档/天球项目完成情况.md)
- [插件解析与安装报告](文档/插件解析与安装报告.md)
- [Pro 光影数据报告](光照分析/Pro光影数据报告.md)
- [地形日照数据报告](光照分析/光影数据报告_地形日照.md)
