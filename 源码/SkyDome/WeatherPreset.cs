using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.CompilerServices;

namespace SkyDome.ProAddin
{
    /// <summary>Pro 内置（原生）天气特效类型。作用于整个场景，不是贴图。</summary>
    internal enum SceneEffect
    {
        None = 0,
        Sunny = 1,
        Cloudy = 2,
        Foggy = 3,
        Rainy = 4,
        Snowy = 5
    }

    /// <summary>一种天气的完整配置：天球图层 + 光照 + 原生特效。</summary>
    internal sealed class WeatherPreset : INotifyPropertyChanged
    {
        /// <summary>与天球图层名后缀一致，例如 "01_晴" 对应图层 Sky_01_晴。</summary>
        public string Key { get; set; } = "";

        public string Name { get; set; } = "";

        /// <summary>面板上的一行说明。</summary>
        public string Note { get; set; } = "";

        /// <summary>缩略图 pack URI。</summary>
        public string Thumb { get; set; } = "";

        // ---- 光照 ----
        public int Ambient { get; set; } = 45;
        public bool Shadows { get; set; } = true;
        public bool Atmos { get; set; }

        // ---- 原生天气特效 ----
        // 量纲实测（p5_probe_scale.py）：cloudCover / precipitation / fogStrength
        // 是 0~1 的 float；cloudBaseElevation(m)、windSpeed(km/h)、windDirection(°)
        // 是 int；snowCover 是 bool。
        //
        // ambientLight 没有硬上限（实测 150 也接受），但 Pro 界面是 0~100。
        // 早期给 35~75 太暗：太阳只有 22.29°，地面照度天然只有 sin(22°)≈38%，
        // 再叠 AO + EyeDomeLighting 就是一片发黑。现在整体抬高。
        public SceneEffect Effect { get; set; } = SceneEffect.None;
        public double CloudCover { get; set; } = 0.30;
        public double Precipitation { get; set; } = 0.50;
        public bool SnowCover { get; set; } = true;
        public double FogStrength { get; set; } = 0.50;
        public int WindSpeed { get; set; } = 10;
        public int WindDirection { get; set; } = 0;
        public int CloudBaseElevation { get; set; } = 2000;

        private bool _isActive;
        /// <summary>是否为当前生效的天气（面板高亮用）。</summary>
        public bool IsActive
        {
            get => _isActive;
            set
            {
                if (_isActive == value) return;
                _isActive = value;
                Raise();
            }
        }

        public event PropertyChangedEventHandler PropertyChanged;

        private void Raise([CallerMemberName] string name = null)
            => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
    }

    internal sealed class EffectOption
    {
        public SceneEffect Value { get; set; }
        public string Label { get; set; } = "";
        public override string ToString() => Label;
    }

    /// <summary>
    /// 六种天气的配置表。
    /// 光照参数来自 P4 实测（D:\...\p4_apply_scene.py 的 SETUP），
    /// 太阳位置固定为天球里烘焙的 22.29° / 229.73°——天球太阳是画在纹理上的，
    /// 场景光必须跟着它走，否则影子方向和看到的太阳不一致。
    /// </summary>
    internal static class WeatherPresets
    {
        public const double SunAzimuth = 229.73;
        public const double SunAltitude = 22.29;

        private static readonly List<WeatherPreset> _all = Build();

        /// <summary>六种天气的 Key（01_晴 … 06_雨），用于图层名匹配。</summary>
        public static readonly string[] Keys =
            _all.ConvertAll(p => p.Key).ToArray();

        public static List<WeatherPreset> Build()
        {
            return new List<WeatherPreset>
            {
                new WeatherPreset
                {
                    Key = "01_晴", Name = "晴", Note = "阴影开 · 太阳光柱",
                    Thumb = "pack://application:,,,/SkyDome.ProAddin;component/Images/w01.png",
                    // P11 实测（俯视建筑，影子深度=(受光-阴影)/受光）：环境光 56→影子基本消失，
                    // 48→5%，40→18%，32→30%，非线性且很陡。
                    // 另：天球图层已 IsLayerLit=false 不吃环境光，压下来只暗地面，天空依旧亮。
                    Ambient = 44, Shadows = true, Atmos = false,
                    Effect = SceneEffect.None, CloudCover = 0.15
                },
                new WeatherPreset
                {
                    Key = "02_少云", Name = "少云", Note = "阴影开 · 淡光柱",
                    Thumb = "pack://application:,,,/SkyDome.ProAddin;component/Images/w02.png",
                    Ambient = 47, Shadows = true, Atmos = false,
                    Effect = SceneEffect.None, CloudCover = 0.30
                },
                new WeatherPreset
                {
                    Key = "03_多云", Name = "多云", Note = "阴影开 · 云隙光",
                    Thumb = "pack://application:,,,/SkyDome.ProAddin;component/Images/w03.png",
                    Ambient = 52, Shadows = true, Atmos = false,
                    Effect = SceneEffect.None, CloudCover = 0.55
                },
                new WeatherPreset
                {
                    Key = "04_阴天", Name = "阴天", Note = "阴影弱 · 漫射光",
                    Thumb = "pack://application:,,,/SkyDome.ProAddin;component/Images/w04.png",
                    Ambient = 62, Shadows = true, Atmos = false,
                    Effect = SceneEffect.None, CloudCover = 0.80
                },
                new WeatherPreset
                {
                    Key = "05_雾", Name = "雾", Note = "阴影关 · 浓雾",
                    Thumb = "pack://application:,,,/SkyDome.ProAddin;component/Images/w05.png",
                    Ambient = 74, Shadows = false, Atmos = false,
                    Effect = SceneEffect.None, CloudCover = 0.60
                },
                new WeatherPreset
                {
                    Key = "06_雨", Name = "雨", Note = "阴影关 · 原生降雨",
                    Thumb = "pack://application:,,,/SkyDome.ProAddin;component/Images/w06.png",
                    Ambient = 70, Shadows = false, Atmos = false,
                    Effect = SceneEffect.Rainy,
                    // 云量必须压得很低。天球半径 2500 m 是把真实 20 km 天空压缩了约 8 倍，
                    // 而 Pro 体渲染云按真实米数铺开几公里，云量一大就从球壳里钻出去。
                    // 云交给天球贴图，这里只要雨和地面积雪。
                    Precipitation = 0.60, CloudCover = 0.06,
                    WindSpeed = 18, WindDirection = 60, CloudBaseElevation = 500
                }
            };
        }

        public static List<EffectOption> EffectOptions() => new List<EffectOption>
        {
            new EffectOption { Value = SceneEffect.None,   Label = "无（云全部由天球贴图提供）" },
            new EffectOption { Value = SceneEffect.Foggy,  Label = "雾 · 贴地雾墙" },
            new EffectOption { Value = SceneEffect.Rainy,  Label = "雨 · 降雨 + 湿地" },
            new EffectOption { Value = SceneEffect.Snowy,  Label = "雪 · 降雪 + 积雪" },
            // 下面两项仅作对比用：它们的唯一作用就是画云，而体渲染云是真实尺度，
            // 在天球（2500 m）方案里一定会超出球壳。
            new EffectOption { Value = SceneEffect.Cloudy, Label = "体渲染云（会超出天球，仅作对比）" },
            new EffectOption { Value = SceneEffect.Sunny,  Label = "淡云（会超出天球，仅作对比）" },
        };
    }
}
