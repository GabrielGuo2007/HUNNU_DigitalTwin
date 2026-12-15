using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Threading.Tasks;
using ArcGIS.Core.CIM;
using ArcGIS.Core.Data;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;

namespace SkyDome.ProAddin
{
    internal sealed class ApplyResult
    {
        public int Total { get; set; }
        public int Shown { get; set; }
        public bool LightOk { get; set; }
        public string Detail { get; set; } = "";

        public string ToStatus(WeatherPreset p)
        {
            var sb = new StringBuilder();
            sb.Append("已应用：").Append(p.Name);

            if (Total == 0)
            {
                sb.Append("　（场景里没有 Sky_* 天球图层，只改了光照和特效）");
            }
            else
            {
                sb.Append("　天球 ").Append(Shown).Append('/').Append(Total);
            }

            sb.Append("　阴影 ").Append(p.Shadows ? "开" : "关");
            sb.Append("　特效 ").Append(p.Effect == SceneEffect.None ? "无" : p.Effect.ToString());
            if (!string.IsNullOrEmpty(Detail)) sb.Append("　").Append(Detail);
            return sb.ToString();
        }
    }

    internal sealed class SceneSnapshot
    {
        /// <summary>当前可见天球图层对应的天气 Key，没找到为空串。</summary>
        public string Key { get; set; } = "";
        public int Total { get; set; }
        public int Visible { get; set; }
    }

    /// <summary>
    /// 把一种天气写进当前局部场景：天球图层可见性 + 太阳光照 + 原生天气特效。
    /// 光照和特效是「地图级」的，只能改 CIMMap，不能靠图层勾选。
    /// </summary>
    internal static class WeatherApplier
    {
        public const string SkyPrefix = "Sky_";

        /// <summary>
        /// 是否「天空球类」图层。
        /// 注意不能只认 "Sky_" —— 早期手工导入的天球叫 SkyDome_2500，
        /// 名字是 "SkyD"，不以 "Sky_" 开头。漏掉它照样会把阳光全挡住。
        /// </summary>
        private static bool IsSkyLike(string name) =>
            !string.IsNullOrEmpty(name) &&
            name.StartsWith("Sky", StringComparison.OrdinalIgnoreCase);

        /// <summary>该图层名是否对应某一种天气预设。</summary>
        private static bool IsPresetLayer(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            foreach (var k in WeatherPresets.Keys)
                if (name.EndsWith(k, StringComparison.Ordinal)) return true;
            return false;
        }

        /// <summary>天球要素类所在目录。p3 下可能有多个带时间戳的 gdb，取含 Sky_ 的最新一个。</summary>
        public const string SkyRoot = @"C:\3d\大作业\天球\p3";

        public static Task<ApplyResult> ApplyAsync(Map map, WeatherPreset p)
        {
            return QueuedTask.Run(() => ApplyCore(map, p));
        }

        /// <summary>
        /// 把天球要素类加进当前场景（当前场景还没有 Sky_* 图层时用）。
        /// 返回加进来的图层数；0 = 本来就有；-1 = 没找到数据。
        /// 这样用户在自己的工程里也能直接切天气，不必切到 P5。
        /// </summary>
        public static Task<int> ImportSkyLayersAsync(Map map)
        {
            return QueuedTask.Run(() =>
            {
                foreach (var l in map.GetLayersAsFlattenedList())
                {
                    if (l.Name != null &&
                        l.Name.StartsWith(SkyPrefix, StringComparison.OrdinalIgnoreCase))
                        return 0;                      // 已经有了
                }

                if (!Directory.Exists(SkyRoot)) return -1;

                string gdb = null;
                List<string> fcs = null;

                var dirs = Directory.GetDirectories(SkyRoot, "*.gdb");
                Array.Sort(dirs, (a, b) =>
                    Directory.GetLastWriteTime(b).CompareTo(Directory.GetLastWriteTime(a)));

                foreach (var d in dirs)
                {
                    try
                    {
                        using (var db = new Geodatabase(new FileGeodatabaseConnectionPath(new Uri(d))))
                        {
                            var list = new List<string>();
                            foreach (var def in db.GetDefinitions<FeatureClassDefinition>())
                            {
                                var n = def.GetName();
                                if (n != null && n.StartsWith(SkyPrefix, StringComparison.OrdinalIgnoreCase))
                                    list.Add(n);
                            }
                            if (list.Count > 0)
                            {
                                gdb = d;
                                fcs = list;
                                break;
                            }
                        }
                    }
                    catch
                    {
                        // 这个 gdb 打不开或没有天球要素类，换下一个
                    }
                }

                if (gdb == null || fcs == null) return -1;

                fcs.Sort(StringComparer.Ordinal);

                // 倒序逐个插到最上层，最终 01_晴 在最上
                for (int i = fcs.Count - 1; i >= 0; i--)
                {
                    try
                    {
                        var created = LayerFactory.Instance.CreateLayer(
                            new Uri(Path.Combine(gdb, fcs[i])), map, 0, fcs[i]);
                        if (created != null)
                            FixSkyLayer3D(created);     // 别让它把阳光全挡了
                    }
                    catch
                    {
                        // 单个图层加不进去不影响其它
                    }
                }
                return fcs.Count;
            });
        }

        private static ApplyResult ApplyCore(Map map, WeatherPreset p)
        {
            var res = new ApplyResult();

            // ---- 1. 天球图层可见性 ----
            // 把所有「天空球类」图层都收进来：只留当前天气那一个可见，
            // 多余的（比如早期留下的 SkyDome_2500）一并隐藏，避免两个球面打架。
            var sky = new List<Layer>();
            foreach (var lyr in map.GetLayersAsFlattenedList())
            {
                if (IsSkyLike(lyr.Name)) sky.Add(lyr);
            }

            res.Total = 0;
            foreach (var lyr in sky)
            {
                if (IsPresetLayer(lyr.Name)) res.Total++;

                bool on = lyr.Name.EndsWith(p.Key, StringComparison.Ordinal);
                if (on) res.Shown++;
                lyr.SetVisibility(on);
                FixSkyLayer3D(lyr);
            }

            // ---- 2. 光照 ----
            CIMMap cim = map.GetDefinition();
            if (cim == null) return res;

            CIMIlluminationProperties ill = cim.Illumination;
            if (ill == null)
            {
                ill = new CIMIlluminationProperties();
                cim.Illumination = ill;
            }

            ill.IlluminationSource = IlluminationSource.AbsoluteSunPosition;
            ill.SunAzimuth = WeatherPresets.SunAzimuth;
            ill.SunAltitude = WeatherPresets.SunAltitude;
            SetSunVector(ill);
            ill.ShowShadows3D = p.Shadows;
            ill.AmbientLight = p.Ambient;
            ill.ShowAtmosphericEffects = p.Atmos;

            // 这两个一定要关：AO 会把影像的薄壁/植被缝隙压黑，
            // EyeDomeLighting 本来是给点云做深度增强的，在影像地形上只会再加一层暗边。
            ill.EnableAmbientOcclusion = false;
            ill.EnableEyeDomeLighting = false;
            ill.ShowStars = false;

            // ---- 3. 原生天气特效 ----
            cim.WeatherEffect = BuildEffect(p);
            res.LightOk = true;

            map.SetDefinition(cim);
            return res;
        }

        /// <summary>
        /// 云底上限（米）。天球半径 2500 m，云底一旦高过这个数，
        /// 体渲染云一定会从球壳里钻出去 —— 这就是「云太高、没在天球里面」的成因。
        /// </summary>
        private const int MaxCloudBase = 700;

        /// <summary>
        /// 降水类特效（雨/雪）允许的云量上限。
        /// 体渲染云是真实尺度（横铺几公里），而天球只有 2500 m 半径，
        /// 云量一大就从球壳里漫出来。所以雨雪只留极淡的一层云来驱动降水，
        /// 云本身交给天球贴图。
        /// </summary>
        private const double MaxParticleCloudCover = 0.10;

        /// <summary>
        /// 天球是半径 2500 m 的封闭球壳，把整个场景包在里面。
        /// 它一旦参与阴影投射（Layer3DProperties.CastShadows 默认是 true），
        /// 就等于在头顶盖了一个巨大遮挡物，把阳光全挡住 ——
        /// 整幅场景永远处于阴影里，任何地物都投不出影子。
        /// 这是「只有点选地物才像是看到影子」的真正原因（那其实是选中高亮）。
        ///
        /// 天球是自发光贴图，本来也不该接受场景光照，所以 IsLayerLit 一并关掉。
        /// </summary>
        private static bool FixSkyLayer3D(Layer lyr)
        {
            try
            {
                var fl = lyr.GetDefinition() as CIMFeatureLayer;
                if (fl == null) return false;

                var p3 = fl.Layer3DProperties;
                if (p3 == null) return false;

                bool changed = false;
                if (p3.CastShadows) { p3.CastShadows = false; changed = true; }
                if (p3.IsLayerLit) { p3.IsLayerLit = false; changed = true; }

                if (changed)
                {
                    lyr.SetDefinition(fl);
                    return true;
                }
                return false;
            }
            catch
            {
                // 图层定义取不到就算了，不影响天气切换本身
                return false;
            }
        }

        /// <summary>
        /// 只修天球的 3D 属性，不动天气预设图层的可见性。
        /// 打开面板时调用一次，避免用户必须先点一张卡片才能看到影子。
        /// 顺带隐藏「不匹配任何天气预设」的多余天球（比如早期留下的 SkyDome_2500）——
        /// 两个同半径球面叠在一起会 z-fighting，而且多一个就多挡一层光。
        /// </summary>
        public static Task<int> FixDomesAsync(Map map)
        {
            return QueuedTask.Run(() =>
            {
                int n = 0;
                foreach (var lyr in map.GetLayersAsFlattenedList())
                {
                    if (!IsSkyLike(lyr.Name)) continue;

                    if (!IsPresetLayer(lyr.Name) && lyr.IsVisible)
                        lyr.SetVisibility(false);      // 多余的天球，藏起来

                    if (FixSkyLayer3D(lyr)) n++;
                }
                return n;
            });
        }

        /// <summary>
        /// 太阳方向向量必须和方位角/高度角一致。
        /// 只写 SunAzimuth/SunAltitude 的话，SunPositionX/Y/Z 会停在上一次的旧值
        /// （默认是 NW 315° / 30°），渲染用的光照方向和天球里画的太阳对不上。
        /// 约定：x = cos(alt)·sin(az)，y = cos(alt)·cos(az)，z = sin(alt)，指向太阳。
        /// </summary>
        private static void SetSunVector(CIMIlluminationProperties ill)
        {
            SetSunVector(ill, WeatherPresets.SunAzimuth, WeatherPresets.SunAltitude);
        }

        private static void SetSunVector(CIMIlluminationProperties ill, double azimuth, double altitude)
        {
            double alt = altitude * Math.PI / 180.0;
            double az = azimuth * Math.PI / 180.0;

            ill.SunPositionX = Math.Cos(alt) * Math.Sin(az);
            ill.SunPositionY = Math.Cos(alt) * Math.Cos(az);
            ill.SunPositionZ = Math.Sin(alt);
        }

        /// <summary>
        /// 读一次地图定义。太阳动画只在开头调一次，之后全程复用。
        /// </summary>
        public static Task<CIMMap> GetDefinitionAsync(Map map)
        {
            return QueuedTask.Run(() => map.GetDefinition());
        }

        /// <summary>
        /// 太阳动画专用：复用调用方缓存的 CIMMap，只改太阳三项后 SetDefinition。
        /// 返回本次写入耗时的毫秒数，供上层做自适应节流。
        /// </summary>
        public static Task<double> ApplySunCachedAsync(Map map, CIMMap cached, double azimuth, double altitude)
        {
            return QueuedTask.Run(() =>
            {
                var sw = System.Diagnostics.Stopwatch.StartNew();

                CIMIlluminationProperties ill = cached.Illumination;
                if (ill == null)
                {
                    ill = new CIMIlluminationProperties();
                    cached.Illumination = ill;
                }

                ill.IlluminationSource = IlluminationSource.AbsoluteSunPosition;
                ill.SunAzimuth = azimuth;
                ill.SunAltitude = altitude;
                SetSunVector(ill, azimuth, altitude);

                map.SetDefinition(cached);

                sw.Stop();
                return sw.Elapsed.TotalMilliseconds;
            });
        }

        /// <summary>
        /// 太阳动画专用：只读写太阳方位/高度，其余光照设置（环境光、阴影开关、特效）一律不动。
        /// 每帧调一次 Map.SetDefinition()，Pro 会重算阴影图 —— 影子就跟着太阳走。
        /// </summary>
        public static Task ApplySunAsync(Map map, double azimuth, double altitude)
        {
            return QueuedTask.Run(() =>
            {
                CIMMap cim = map.GetDefinition();
                if (cim == null) return;

                CIMIlluminationProperties ill = cim.Illumination;
                if (ill == null)
                {
                    ill = new CIMIlluminationProperties();
                    cim.Illumination = ill;
                }

                ill.IlluminationSource = IlluminationSource.AbsoluteSunPosition;
                ill.SunAzimuth = azimuth;
                ill.SunAltitude = altitude;
                SetSunVector(ill, azimuth, altitude);
                map.SetDefinition(cim);
            });
        }

        private static CIMWeatherEffect BuildEffect(WeatherPreset p)
        {
            int baseElev = Math.Min(p.CloudBaseElevation, MaxCloudBase);

            switch (p.Effect)
            {
                case SceneEffect.Sunny:
                    return new CIMSunnyWeatherEffect
                    {
                        IsActive = true,
                        CloudCover = p.CloudCover,
                        CloudBaseElevation = baseElev,
                        WindSpeed = p.WindSpeed,
                        WindDirection = p.WindDirection
                    };

                case SceneEffect.Cloudy:
                    return new CIMCloudyWeatherEffect
                    {
                        IsActive = true,
                        CloudCover = p.CloudCover,
                        CloudBaseElevation = baseElev,
                        WindSpeed = p.WindSpeed,
                        WindDirection = p.WindDirection
                    };

                case SceneEffect.Foggy:
                    return new CIMFoggyWeatherEffect
                    {
                        IsActive = true,
                        FogStrength = p.FogStrength
                    };

                case SceneEffect.Rainy:
                    return new CIMRainyWeatherEffect
                    {
                        IsActive = true,
                        Precipitation = p.Precipitation,
                        CloudCover = Math.Min(p.CloudCover, MaxParticleCloudCover),
                        CloudBaseElevation = baseElev,
                        WindSpeed = p.WindSpeed,
                        WindDirection = p.WindDirection
                    };

                case SceneEffect.Snowy:
                    return new CIMSnowyWeatherEffect
                    {
                        IsActive = true,
                        Precipitation = p.Precipitation,
                        SnowCover = p.SnowCover,
                        CloudCover = Math.Min(p.CloudCover, MaxParticleCloudCover),
                        CloudBaseElevation = baseElev,
                        WindSpeed = p.WindSpeed,
                        WindDirection = p.WindDirection
                    };

                default:
                    return null;
            }
        }

        /// <summary>
        /// 反查场景现状：显示的是哪个天球图层、天球图层一共几个。
        /// 打开面板时用它把状态对齐到工程的真实状态。
        /// </summary>
        public static Task<SceneSnapshot> SnapshotAsync(Map map)
        {
            var keys = new List<string>();
            foreach (var p in WeatherPresets.Build()) keys.Add(p.Key);

            return QueuedTask.Run(() =>
            {
                var snap = new SceneSnapshot();
                foreach (var lyr in map.GetLayersAsFlattenedList())
                {
                    if (lyr.Name == null) continue;
                    if (!lyr.Name.StartsWith(SkyPrefix, StringComparison.OrdinalIgnoreCase)) continue;
                    snap.Total++;
                    if (!lyr.IsVisible) continue;
                    snap.Visible++;
                    foreach (var k in keys)
                    {
                        if (lyr.Name.EndsWith(k, StringComparison.Ordinal) && snap.Key.Length == 0)
                            snap.Key = k;
                    }
                }
                return snap;
            });
        }
    }
}
