using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.ComponentModel;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Threading.Tasks;
using System.Windows.Input;
using System.Windows.Threading;
using ArcGIS.Desktop.Mapping;
using ArcGIS.Desktop.Mapping.Events;

namespace SkyDome.ProAddin
{
    internal sealed class DelegateCommand : ICommand
    {
        private readonly Action<object> _exec;
        private readonly Func<object, bool> _can;

        public DelegateCommand(Action<object> exec, Func<object, bool> can = null)
        {
            _exec = exec;
            _can = can;
        }

        public bool CanExecute(object parameter) => _can?.Invoke(parameter) ?? true;
        public void Execute(object parameter) => _exec(parameter);

        public event EventHandler CanExecuteChanged
        {
            add { CommandManager.RequerySuggested += value; }
            remove { CommandManager.RequerySuggested -= value; }
        }
    }

    /// <summary>
    /// 天气面板的状态与命令。视图通过 DataContext 绑定到这里。
    /// 全部地图读写都进 QueuedTask（Pro 要求 MCT），UI 更新回到界面线程。
    /// </summary>
    internal sealed class WeatherViewModel : INotifyPropertyChanged
    {
        public static WeatherViewModel Instance { get; } = new WeatherViewModel();

        private bool _busy;
        private bool _subscribed;
        private bool _suppress;             // 由预设批量改属性时，屏蔽重复应用
        private WeatherPreset _current;

        private string _sceneTitle = "未打开场景";
        private string _status = "点下面任一卡片即可切换天气";
        private bool _shadows = true;
        private bool _atmos;
        private double _ambient = 70;
        private SceneEffect _effect = SceneEffect.None;
        private DispatcherTimer _ambTimer;

        // ---- 太阳动画 ----
        // 太阳轨迹：方位 90°(正东) → 180°(正南) → 270°(正西)，
        // 高度按正弦拱形，峰值取 34.65° —— 这个数是为了让轨迹正好穿过
        // 天球贴图里烘焙的太阳位置（229.73° / 22.29°），动画经过那一刻时
        // 真实光照方向和贴图上的太阳能对上。验证：sin(π·0.776)=0.643，34.65×0.643=22.29。
        private const double SunArcStartAz = 90.0;
        private const double SunArcEndAz = 270.0;
        private const double SunArcMaxAlt = 34.65;
        private const double SunArcMinAlt = 4.0;
        private const double SunArcTMin = 0.07;
        private const double SunArcTMax = 0.93;

        /// <summary>
        /// 天球贴图烘焙太阳（229.73°）在轨迹上的位置：(229.73-90)/180 = 0.7762。
        /// 动画从这里起步，避免勾选瞬间太阳从 229° 突跳回东边的闪光。
        /// </summary>
        private const double SunBakedT = (WeatherPresets.SunAzimuth - 90.0) / 180.0;

        private DispatcherTimer _sunCommit;   // 兜底：滑块松手 900 ms 内没触发 DragCompleted 时自己提交
        private double _sunTime = TToSlider(SunBakedT);
        private bool _sunInFlight;
        private double _sunAz = WeatherPresets.SunAzimuth;
        private double _sunAlt = WeatherPresets.SunAltitude;

        // 复用地图定义缓存，避免每次改太阳都 GetDefinition 一次。
        private ArcGIS.Core.CIM.CIMMap _sunCim;

        public ObservableCollection<WeatherPreset> Presets { get; }
        public List<EffectOption> EffectOptions { get; }

        public ICommand ApplyPresetCommand { get; }
        public ICommand RefreshCommand { get; }
        public ICommand ImportCommand { get; }

        /// <summary>
        /// 阴影深度三档（CommandParameter：light / mid / deep）。
        /// 本质都是写 AmbientLight —— Pro 没有独立的阴影浓度参数，
        /// 阴影区亮度只等于环境光，受光区还要再加阳光，所以环境光就是唯一的旋钮。
        /// </summary>
        public ICommand ShadowDepthCommand { get; }

        private WeatherViewModel()
        {
            Presets = new ObservableCollection<WeatherPreset>(WeatherPresets.Build());
            EffectOptions = WeatherPresets.EffectOptions();

            ApplyPresetCommand = new DelegateCommand(o =>
            {
                if (o is WeatherPreset p) _ = ApplyPresetAsync(p);
            });
            RefreshCommand = new DelegateCommand(_ => _ = RefreshAsync());
            ImportCommand = new DelegateCommand(_ => _ = ImportSkyAsync());
            ShadowDepthCommand = new DelegateCommand(o =>
            {
                var k = (o as string ?? string.Empty).Trim().ToLowerInvariant();
                Ambient = k == "light" ? ShadowLightAmbient
                        : k == "deep" ? ShadowDeepAmbient
                        : ShadowMidAmbient;
                if (!ShadowsOn) ShadowsOn = true;
            });
            ResetSunCommand = new DelegateCommand(_ => ResetSunToBaked());
        }

        /// <summary>
        /// 订阅活动视图变化。故意不放在构造函数里 ——
        /// 构造期依赖 Mapping 事件系统，一旦时机不对就会抛异常，
        /// 而异常发生在 DataContext 赋值之前，面板会变成一片空白。
        /// </summary>
        public void EnsureSubscribed()
        {
            if (_subscribed) return;
            try
            {
                ActiveMapViewChangedEvent.Subscribe(args => { _ = RefreshAsync(); });
                _subscribed = true;
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine("Subscribe 失败: " + ex);
            }
        }

        // ---------- 绑定属性 ----------

        public string SceneTitle
        {
            get => _sceneTitle;
            private set { if (_sceneTitle == value) return; _sceneTitle = value; Raise(); }
        }

        public string Status
        {
            get => _status;
            private set { if (_status == value) return; _status = value; Raise(); }
        }

        public string SunText =>
            $"太阳 {_sunAlt:0.#}° / 方位 {_sunAz:0.#}°　（天球贴图里烘焙的太阳在 {WeatherPresets.SunAzimuth:0.##}° / {WeatherPresets.SunAltitude:0.##}°，拖动滑块时会不一致）";

        /// <summary>
        /// 环境光（Illumination.AmbientLight，Pro 界面 0~100）。
        /// 拖动时防抖 180ms 再写 CIM，不然每一帧都会重建场景定义。
        /// </summary>
        // 三档实测（俯视建筑，影子深度 = (受光区-阴影区)/受光区）：
        //   58 → 影子几乎看不出    44 → 约 12%    32 → 约 30%
        public const double ShadowLightAmbient = 58;
        public const double ShadowMidAmbient = 44;
        public const double ShadowDeepAmbient = 32;

        public double Ambient
        {
            get => _ambient;
            set
            {
                if (Math.Abs(_ambient - value) < 0.01) return;
                _ambient = value;
                Raise();

                if (_suppress)
                {
                    _ambTimer?.Stop();
                    return;
                }

                if (_ambTimer == null)
                {
                    _ambTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(180) };
                    _ambTimer.Tick += (s, e) =>
                    {
                        _ambTimer.Stop();
                        _ = ApplyCurrentAsync();
                    };
                }
                _ambTimer.Stop();
                _ambTimer.Start();
            }
        }

        public bool ShadowsOn
        {
            get => _shadows;
            set
            {
                if (_shadows == value) return;
                _shadows = value;
                Raise();
                if (!_suppress) _ = ApplyCurrentAsync();
            }
        }

        public bool AtmosOn
        {
            get => _atmos;
            set
            {
                if (_atmos == value) return;
                _atmos = value;
                Raise();
                if (!_suppress) _ = ApplyCurrentAsync();
            }
        }

        // ================= 太阳时刻 =================
        //
        // 结论（实测 + 用户实测反馈）：Pro 没有「只改光照」的轻量 API，Map.SetDefinition
        // 会让引擎重建整个场景。这份场景重建一次要 1 秒以上，所以**任何**逐帧刷 CIM 的
        // 自动播放都必然一黑一白地闪 —— 1000 ms 一步也不行。
        // 因此这里只保留「单次设置」：拖滑块松手才写一次 CIM，绝不连发。
        // 要流畅播放，请用 Pro 自带的 视图 → 照明 分割按钮（时间滑块 + 播放），
        // 那条路走引擎渲染循环，不经过 SetDefinition。

        /// <summary>太阳时刻滑块，0 = 清晨，100 = 黄昏，50 = 正午最高。</summary>
        public double SunTime
        {
            get => _sunTime;
            set
            {
                if (Math.Abs(_sunTime - value) < 0.01) return;
                _sunTime = value;
                Raise();
                RefreshSunAngles();

                if (_suppress) return;

                // 不立刻写 CIM：只挂一个兜底定时器。真正写盘由松手（DragCompleted）
                // 或这个定时器触发，保证一次拖动最多只写一次。
                EnsureSunCommit();
                _sunCommit.Stop();
                _sunCommit.Start();
            }
        }

        /// <summary>由视图在滑块松手时调用：立刻把当前太阳角度写进场景。</summary>
        public void CommitSunTime()
        {
            _sunCommit?.Stop();
            _ = PushSunAsync();
        }

        /// <summary>把太阳复位到天球贴图烘焙的角度（229.73° / 22.29°）。</summary>
        public ICommand ResetSunCommand { get; }

        public string SunAnimHint =>
            "拖动滑块松手后才生效一次（Pro 改光照必须重建场景，一次约 1 秒）。"
            + "想要流畅播放，请用 Pro 自带的「视图 → 照明」分割按钮里的时间滑块和播放键 —— "
            + "那条路在引擎渲染循环里，不会闪。";

        private void EnsureSunCommit()
        {
            if (_sunCommit != null) return;
            _sunCommit = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(900) };
            _sunCommit.Tick += (s, e) =>
            {
                _sunCommit.Stop();
                _ = PushSunAsync();
            };
        }

        /// <summary>把 0~100 的滑块位置换算成方位角/高度角（只算数，不碰 CIM）。</summary>
        private void RefreshSunAngles()
        {
            double s = Math.Max(0, Math.Min(100, _sunTime)) / 100.0;
            double t = SunArcTMin + s * (SunArcTMax - SunArcTMin);
            _sunAz = SunArcStartAz + (SunArcEndAz - SunArcStartAz) * t;
            _sunAlt = Math.Max(SunArcMinAlt, SunArcMaxAlt * Math.Sin(Math.PI * t));
            Raise(nameof(SunText));
        }

        private void ResetSunToBaked()
        {
            _sunCommit?.Stop();
            _sunTime = TToSlider(SunBakedT);
            Raise(nameof(SunTime));
            _sunAz = WeatherPresets.SunAzimuth;
            _sunAlt = WeatherPresets.SunAltitude;
            Raise(nameof(SunText));

            var map = MapView.Active?.Map;
            if (map != null)
            {
                _ = WeatherApplier.ApplySunAsync(map, _sunAz, _sunAlt);
                Status = "太阳已复位到天球贴图的角度";
            }
        }

        private static double TToSlider(double t)
        {
            double s = (t - SunArcTMin) / (SunArcTMax - SunArcTMin);
            return Math.Max(0, Math.Min(1, s)) * 100.0;
        }

        /// <summary>面板关闭时调用，保证定时器不会在后台空转。</summary>
        public void StopSunAnimIfRunning()
        {
            _sunCommit?.Stop();
            _sunInFlight = false;
            _sunCim = null;
        }

        private async Task PushSunAsync()
        {
            var map = MapView.Active?.Map;
            if (map == null) return;
            if (_sunInFlight) return;          // 上一次重建还没回来，直接丢弃，绝不排队

            _sunInFlight = true;
            try
            {
                if (_sunCim == null)
                    _sunCim = await WeatherApplier.GetDefinitionAsync(map);

                await WeatherApplier.ApplySunCachedAsync(map, _sunCim, _sunAz, _sunAlt);
            }
            catch
            {
                _sunCim = null;
            }
            finally
            {
                _sunInFlight = false;
            }
        }

        public SceneEffect SelectedEffect
        {
            get => _effect;
            set
            {
                if (_effect == value) return;
                _effect = value;
                Raise();
                if (!_suppress) _ = ApplyCurrentAsync();
            }
        }

        // ---------- 逻辑 ----------

        /// <summary>把当前覆盖值合并到预设，得到真正要写入的配置。</summary>
        private WeatherPreset Effective(WeatherPreset p)
        {
            var e = new WeatherPreset
            {
                Key = p.Key,
                Name = p.Name,
                Note = p.Note,
                Thumb = p.Thumb,
                Ambient = (int)Math.Round(_ambient),
                Shadows = _shadows,
                Atmos = _atmos,
                Effect = _effect,
                CloudCover = p.CloudCover,
                Precipitation = p.Precipitation,
                SnowCover = p.SnowCover,
                FogStrength = p.FogStrength,
                WindSpeed = p.WindSpeed,
                WindDirection = p.WindDirection,
                CloudBaseElevation = p.CloudBaseElevation
            };
            return e;
        }

        private async Task ApplyPresetAsync(WeatherPreset p)
        {
            _current = p;
            _suppress = true;
            ShadowsOn = p.Shadows;
            AtmosOn = p.Atmos;
            Ambient = p.Ambient;
            SelectedEffect = p.Effect;
            _suppress = false;
            foreach (var q in Presets) q.IsActive = ReferenceEquals(q, p);
            await ApplyCurrentAsync();
        }

        private async Task ApplyCurrentAsync()
        {
            if (_busy) return;

            // 光照/特效即将被整体重写，缓存的地图定义已经过期 —— 必须丢弃，
            // 否则太阳动画的下一帧会把刚设好的环境光又盖回旧值。
            _sunCim = null;

            var map = MapView.Active?.Map;
            if (map == null)
            {
                Status = "没有打开的场景，请先打开天球工程。";
                return;
            }
            if (_current == null)
            {
                Status = "先点一张天气卡片。";
                return;
            }

            _busy = true;
            try
            {
                var eff = Effective(_current);
                var res = await WeatherApplier.ApplyAsync(map, eff);
                Status = res.ToStatus(eff);
            }
            catch (Exception ex)
            {
                Status = "应用失败：" + ex.Message;
            }
            finally
            {
                _busy = false;
            }
        }

        /// <summary>
        /// 当前场景没有天球图层时，从 p3 下的 gdb 把六个天球要素类加进来。
        /// 这样用户在自己的工程里也能直接切天气，不用切到 P5。
        /// </summary>
        private async Task ImportSkyAsync()
        {
            var map = MapView.Active?.Map;
            if (map == null)
            {
                Status = "没有打开的场景。";
                return;
            }

            try
            {
                Status = "正在载入天球图层…";
                int n = await WeatherApplier.ImportSkyLayersAsync(map);

                if (n < 0)
                {
                    Status = "没找到天球数据。请确认 " + WeatherApplier.SkyRoot
                           + " 下面有含 Sky_* 要素类的 weather_*.gdb。";
                }
                else if (n == 0)
                {
                    Status = "当前场景已经有天球图层了。";
                }
                else
                {
                    Status = $"已载入 {n} 个天球图层。记得保存工程。";
                }
                await RefreshAsync();
            }
            catch (Exception ex)
            {
                Status = "载入失败：" + ex.Message;
            }
        }

        public async Task RefreshAsync()
        {
            var map = MapView.Active?.Map;
            if (map == null)
            {
                SceneTitle = "未打开场景";
                Status = "请先打开一个局部场景。";
                return;
            }

            try
            {
                // 先把所有天球图层的阴影投射关掉 —— 球壳包住整个场景，
                // 它一挡光，任何地物都投不出影子。开面板顺手修，不用先点卡片。
                await WeatherApplier.FixDomesAsync(map);

                var snap = await WeatherApplier.SnapshotAsync(map);
                string proj = System.IO.Path.GetFileName(
                    ArcGIS.Desktop.Core.Project.Current?.Path ?? "");

                SceneTitle = snap.Total > 0
                    ? $"{proj} · {map.Name}　天球 {snap.Total} 个"
                    : $"{proj} · {map.Name}　未找到天球图层";

                if (snap.Total == 0)
                {
                    Status = "这个场景里没有 Sky_* 图层。点下面「载入天球图层」，"
                           + "把 6 个天球要素类加进来就能用了。";
                    foreach (var q in Presets) q.IsActive = false;
                    return;
                }

                if (snap.Key.Length == 0)
                {
                    Status = "当前没有显示任何天球图层。";
                    foreach (var q in Presets) q.IsActive = false;
                    return;
                }

                var p = Presets.FirstOrDefault(q => q.Key == snap.Key);
                if (p != null)
                {
                    _current = p;
                    _suppress = true;
                    ShadowsOn = p.Shadows;
                    AtmosOn = p.Atmos;
                    Ambient = p.Ambient;
                    SelectedEffect = p.Effect;
                    _suppress = false;
                }
                foreach (var q in Presets) q.IsActive = q.Key == snap.Key;
                Status = $"当前：{p?.Name ?? snap.Key}　点卡片即可切换";
            }
            catch (Exception ex)
            {
                Status = "读取场景失败：" + ex.Message;
            }
        }

        public event PropertyChangedEventHandler PropertyChanged;

        private void Raise([CallerMemberName] string name = null)
            => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
    }
}
