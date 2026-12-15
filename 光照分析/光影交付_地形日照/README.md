# 源码说明

本目录为光影数据报告的全部计算源码，可在无 ArcGIS 环境下独立复算。

## 运行顺序

```bash
py terrain_shade.py    # 约 80 s，生成 illum.npz（36 方位地平线角 + 年日照矩阵）
py figures.py          # 生成 figs/ 下 7 张成果图
py export_data.py      # 导出 data/ 下 CSV 与 GeoTIFF
py md2html.py          # 把 Markdown 报告转为自包含 HTML
```

`destripe.py` 仅用于诊断 DEM 条带噪声（输出统计量），不参与主流程。

## 依赖

- Python 3.14
- numpy、scipy、rasterio、matplotlib、pyproj
- 输入数据：`C:\3d\大作业\DEM_4547_feather_v2.tif`（EPSG:4547，912×907，4.777 m）

## 关键参数

| 参数 | 值 | 位置 |
|---|---|---|
| 站点纬度 | 28.188231° | `solar_core.py: LAT` |
| 站点经度 | 112.950458° | `solar_core.py: LON` |
| 时区 | UTC+8 | `solar_core.py: TZ_OFFSET` |
| 方位采样数 | 36（10°） | `terrain_shade.py: N_AZ` |
| 射线步数 | 300（1 433 m） | `terrain_shade.py: MAX_STEPS` |
| 累计步长 | 10 min | `terrain_shade.py: STEP_MIN` |
| 校园基准点 | X 395819 / Y 3120248 | `figures.py: CAMPUS_X/Y` |

## 换点计算

修改 `CAMPUS_X / CAMPUS_Y` 即可把基准点移到任意位置；若要换校区，同时改 `solar_core.py` 的 `LAT / LON` 与 `DEM_PATH`。

## 角度约定

- `solar_core.sun_position()` 返回的 `az` 为**自正北顺时针**，与 ArcGIS `CIMIlluminationProperties.SunAzimuth` 及 `WeatherApplier.SetSunVector` 的 `x=cos·sin, y=cos·cos` 约定一致
- `pro_heading` = `360° − az`，对应 Pro 相机 `Camera.Heading`（自正北逆时针）
- 两者不可混用，写入前请确认目标属性采用哪一套
