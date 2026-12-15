using System;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Input;
using System.Windows.Threading;
using ArcGIS.Core.Geometry;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;

namespace SkyDome.ProAddin
{
    /// <summary>
    /// 第一人称漫游工具（v2.4）。
    ///
    /// v2.3 在用户机器上「完全没反应」，根因是**线程**：
    /// MapView.Camera 是 CIMCamera 的包装，读写它以及 ZoomTo 都要求在 MCT
    /// （主 CIM 线程）上执行；v2.3 直接在 UI 线程（DispatcherTimer）里
    /// `cam.X = x; ... await mv.ZoomToAsync(...)`，第一行就抛异常，又被
    /// catch 吞掉，于是相机一动不动、也不报错。
    ///
    /// v2.4 改成：所有相机操作都放进 QueuedTask.Run（MCT），并使用文档明确
    /// 要求 MCT 的同步版 MapView.ZoomTo(camera, TimeSpan.Zero)。
    /// 另加：按住鼠标左键 = 前进（不依赖键盘焦点）；日志写到 %TEMP%\SkyDome_walk.log。
    ///
    /// 按键（需地图视图有焦点）：
    ///   W / S      前后
    ///   A / D      左右平移
    ///   ← / →      转头
    ///   ↑ / ↓      抬头 / 低头
    ///   Shift      奔跑
    ///   Q / E      抬高 / 降低视点
    /// </summary>
    internal sealed class FirstPersonTool : MapTool
    {
        public FirstPersonTool()
        {
            IsSketchTool = false;
            SketchOutputMode = SketchOutputMode.Screen;

            _timer = new DispatcherTimer(DispatcherPriority.Render)
            {
                Interval = TimeSpan.FromMilliseconds(50)   // 20 帧/秒，每帧占 MCT 很短
            };
            _timer.Tick += (s, e) => Step();
        }

        // ---------- 参数 ----------
        private const double WalkMps = 7.0;        // 步行米/秒
        private const double RunFactor = 3.0;      // 按住 Shift 的倍率
        private const double YawDps = 95.0;        // 转头速度（度/秒）
        private const double PitchDps = 70.0;      // 抬低头速度（度/秒）
        private const double LiftMps = 4.0;        // Q/E 升降速度（米/秒）
        private const double DefaultEyeZ = 72.9;   // 地面约 71.2 m + 眼高 1.7 m

        private readonly DispatcherTimer _timer;
        private readonly System.Diagnostics.Stopwatch _clock = new System.Diagnostics.Stopwatch();
        private readonly System.Diagnostics.Stopwatch _busyWatch = new System.Diagnostics.Stopwatch();

        private bool _up, _down, _left, _right;      // WASD
        private bool _yawL, _yawR, _pitchU, _pitchD; // 方向键
        private bool _liftU, _liftD;                 // Q/E
        private bool _busy;                          // 上一次跳转还没回来
        private bool _walkHeld;                      // 鼠标左键按着 = 前进

        private double _eyeZ = DefaultEyeZ;
        private double _heading;   // Pro 约定：0=正北，90=正西（逆时针为正）
        private double _pitch;

        private int _frames;       // 成功跳转次数，用于日志
        private bool _loggedError;

        private static readonly string LogPath =
            Path.Combine(Path.GetTempPath(), "SkyDome_walk.log");

        /// <summary>当前激活的漫游工具实例（功能区「退出漫游」按钮用）。</summary>
        internal static FirstPersonTool Current { get; private set; }

        /// <summary>停掉漫游的定时器与按键状态，可重复调用。</summary>
        internal void StopWalking()
        {
            try { _timer.Stop(); } catch { }
            try { _clock.Stop(); } catch { }
            ClearKeys();
            Log("StopWalking, frames=" + _frames);
        }

        /// <summary>功能区按钮调用：停掉漫游（工具本身的切走由按钮负责）。</summary>
        internal static void StopCurrent()
        {
            var cur = Current;
            if (cur != null) cur.StopWalking();
        }

        // ---------- 生命周期 ----------

        protected override async Task OnToolActivateAsync(bool active)
        {
            Log("activate begin");
            Current = this;
            var mv = ActiveMapView;
            if (mv != null)
            {
                double cx = 0, cy = 0, heading = 0, pitch = 0;
                bool read = false;
                try
                {
                    await QueuedTask.Run(() =>
                    {
                        var cam = mv.Camera;
                        cx = cam.X;
                        cy = cam.Y;
                        heading = cam.Heading;
                        pitch = cam.Pitch;
                        read = true;
                    });
                }
                catch (Exception ex)
                {
                    Log("read camera FAIL: " + Describe(ex));
                }

                Log(string.Format("view read={0} x={1:F2} y={2:F2} heading={3:F2} pitch={4:F2}",
                    read, cx, cy, heading, pitch));

                _heading = Normalize(heading);
                // 俯角太大（鸟瞰）时压到一个像人站着的角度
                _pitch = (pitch < -60 || pitch > 20) ? -6 : pitch;
                _eyeZ = DefaultEyeZ;

                bool ok = await JumpAsync(cx, cy, _eyeZ, _heading, _pitch);
                Log("activation jump -> " + ok);
            }
            else
            {
                Log("activate: ActiveMapView == null");
            }

            _clock.Restart();
            _timer.Start();
            await base.OnToolActivateAsync(active);
        }

        protected override Task OnToolDeactivateAsync(bool hasMapViewChanged)
        {
            _timer.Stop();
            _clock.Stop();
            ClearKeys();
            if (ReferenceEquals(Current, this)) Current = null;
            Log("deactivate, frames=" + _frames);
            return base.OnToolDeactivateAsync(hasMapViewChanged);
        }

        private void ClearKeys()
        {
            _up = _down = _left = _right = false;
            _yawL = _yawR = _pitchU = _pitchD = false;
            _liftU = _liftD = false;
            _walkHeld = false;
        }

        // ---------- 键盘 ----------

        protected override void OnToolKeyDown(MapViewKeyEventArgs args)
        {
            if (HandleKey(args.Key, true))
            {
                args.Handled = true;
                return;
            }
            base.OnToolKeyDown(args);
        }

        protected override void OnToolKeyUp(MapViewKeyEventArgs args)
        {
            if (HandleKey(args.Key, false))
            {
                args.Handled = true;
                return;
            }
            base.OnToolKeyUp(args);
        }

        /// <summary>返回 true 表示这个键由本工具消费。</summary>
        private bool HandleKey(Key k, bool down)
        {
            switch (k)
            {
                case Key.W: _up = down; return true;
                case Key.S: _down = down; return true;
                case Key.A: _left = down; return true;
                case Key.D: _right = down; return true;
                case Key.Left: _yawL = down; return true;
                case Key.Right: _yawR = down; return true;
                case Key.Up: _pitchU = down; return true;
                case Key.Down: _pitchD = down; return true;
                case Key.Q: _liftU = down; return true;
                case Key.E: _liftD = down; return true;
                default: return false;
            }
        }

        // ---------- 鼠标：按住左键前进（键盘焦点不在视图时也能用）----------

        protected override void OnToolMouseDown(MapViewMouseButtonEventArgs args)
        {
            base.OnToolMouseDown(args);
            if (!IsLeftButton(args)) return;
            _walkHeld = true;
            _up = true;
            args.Handled = true;
            Log("mouse down -> walking");
        }

        protected override void OnToolMouseUp(MapViewMouseButtonEventArgs args)
        {
            base.OnToolMouseUp(args);
            if (!_walkHeld) return;
            _walkHeld = false;
            _up = false;
            args.Handled = true;
            Log("mouse up -> stop");
        }

        /// <summary>事件参数没有公开 MouseButton 时按「任意键」处理。</summary>
        private static bool IsLeftButton(object args)
        {
            try
            {
                var p = args.GetType().GetProperty("MouseButton");
                if (p == null) return true;
                var v = p.GetValue(args);
                return v != null &&
                       string.Equals(v.ToString(), "Left", StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return true;
            }
        }

        // ---------- 每帧推进 ----------

        private void Step()
        {
            if (_busy)
            {
                if (_busyWatch.ElapsedMilliseconds < 1500) return;
                Log("busy watchdog -> force unlock");
                _busy = false;
            }

            double dt = _clock.Elapsed.TotalSeconds;
            _clock.Restart();
            if (dt <= 0) return;
            if (dt > 0.25) dt = 0.25;      // 卡顿后不要一次冲太远

            // 转头 / 抬头（Pro 的 heading 逆时针为正：向左转 = 角度增加）
            if (_yawL) _heading += YawDps * dt;
            if (_yawR) _heading -= YawDps * dt;
            if (_pitchU) _pitch += PitchDps * dt;
            if (_pitchD) _pitch -= PitchDps * dt;
            _heading = Normalize(_heading);
            if (_pitch > 80) _pitch = 80;
            if (_pitch < -85) _pitch = -85;

            // 升降
            if (_liftU) _eyeZ += LiftMps * dt;
            if (_liftD) _eyeZ -= LiftMps * dt;

            bool moving = _up || _down || _left || _right || _liftU || _liftD;
            if (!moving) return;           // 没动就不打扰渲染

            double run = (Keyboard.Modifiers & ModifierKeys.Shift) != 0 ? RunFactor : 1.0;
            double speed = WalkMps * run * dt;

            // Pro: heading 0=北、90=西（逆时针），所以朝北时前进方向是 (0, +1)
            double h = _heading * Math.PI / 180.0;
            double fx = -Math.Sin(h), fy = Math.Cos(h);   // 朝向
            double rx = Math.Cos(h), ry = Math.Sin(h);    // 右手方向

            double mx = 0, my = 0;
            if (_up) { mx += fx * speed; my += fy * speed; }
            if (_down) { mx -= fx * speed; my -= fy * speed; }
            if (_right) { mx += rx * speed; my += ry * speed; }
            if (_left) { mx -= rx * speed; my -= ry * speed; }

            // 位置从当前相机实时取，避免累计漂移
            var mv = ActiveMapView;
            if (mv == null) return;
            double cx, cy, cz;
            try
            {
                var cam = mv.Camera;
                cx = cam.X; cy = cam.Y; cz = cam.Z;
            }
            catch (Exception ex)
            {
                Log("read camera in Step FAIL: " + Describe(ex));
                return;
            }

            _ = JumpAsync(cx + mx, cy + my, _eyeZ, _heading, _pitch);
        }

        /// <summary>
        /// 把相机搬到 (x, y, z, heading, pitch)。
        /// 必须在 MCT 上做：Camera 的读写与 ZoomTo 都是 CIM 操作。
        /// </summary>
        private async Task<bool> JumpAsync(double x, double y, double z, double heading, double pitch)
        {
            var mv = ActiveMapView;
            if (mv == null) return false;

            _busy = true;
            _busyWatch.Restart();
            bool ok = false;
            try
            {
                await QueuedTask.Run(() =>
                {
                    var cur = mv.Camera;
                    SpatialReference sr = cur == null ? null : cur.SpatialReference;

                    Camera target = null;
                    if (sr != null)
                    {
                        try
                        {
                            target = new Camera(x, y, z, pitch, heading, sr, CameraViewpoint.LookFrom);
                        }
                        catch (Exception ex)
                        {
                            Log("new Camera FAIL: " + Describe(ex));
                        }
                    }
                    if (target == null)
                    {
                        target = mv.Camera;      // 兜底：修改现有相机副本
                        target.X = x;
                        target.Y = y;
                        target.Z = z;
                        target.Pitch = pitch;
                        target.Heading = heading;
                    }

                    // 同步版：文档明确「This method must be called on the MCT」，
                    // 我们已经在 MCT 上，且 Zero 时长 = 瞬时到位，不播导航动画。
                    ok = mv.ZoomTo(target, TimeSpan.Zero);
                });

                _frames++;
                if (_frames == 1 || _frames % 60 == 0)
                    Log(string.Format("jump#{0} ok={1} x={2:F2} y={3:F2} z={4:F2} h={5:F1} p={6:F1}",
                        _frames, ok, x, y, z, heading, pitch));
            }
            catch (Exception ex)
            {
                if (!_loggedError)
                {
                    _loggedError = true;
                    Log("ZoomTo FAIL: " + Describe(ex));
                }
            }
            finally
            {
                _busy = false;
            }
            return ok;
        }

        // ---------- 小工具 ----------

        /// <summary>Pro 要求 heading ∈ (-180, 180]，180 与 -180 都是正南。</summary>
        private static double Normalize(double deg)
        {
            double d = ((deg + 180.0) % 360.0 + 360.0) % 360.0 - 180.0;
            return d;
        }

        private static string Describe(Exception ex)
        {
            return ex.GetType().Name + ": " + ex.Message;
        }

        private void Log(string msg)
        {
            try
            {
                File.AppendAllText(LogPath,
                    DateTime.Now.ToString("HH:mm:ss.fff") + "  " + msg + Environment.NewLine);
            }
            catch
            {
                // 日志失败就算了，不要影响漫游
            }
        }
    }
}
