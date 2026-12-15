using System;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;

namespace SkyDome.ProAddin
{
    /// <summary>
    /// 天气面板视图。
    /// DataContext 在 Loaded 里显式指定（此时框架的隐式赋值已完成），
    /// 并且整体包 try/catch —— 视图构造/加载抛异常同样会让 dockpane 创建失败。
    /// </summary>
    public partial class WeatherPaneView : UserControl
    {
        public WeatherPaneView()
        {
            InitializeComponent();

            // 太阳滑块：松手才提交一次。绝不在拖动过程中连发 SetDefinition，
            // 那样 Pro 会不停重建场景，画面必然闪。
            try
            {
                SunSlider.AddHandler(Thumb.DragCompletedEvent,
                    new DragCompletedEventHandler((s, e) => WeatherViewModel.Instance.CommitSunTime()),
                    true);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine("SunSlider.DragCompleted hook: " + ex);
            }

            Loaded += (s, e) =>
            {
                try
                {
                    DataContext = WeatherViewModel.Instance;
                    WeatherViewModel.Instance.EnsureSubscribed();
                    _ = WeatherViewModel.Instance.RefreshAsync();
                }
                catch (Exception ex)
                {
                    System.Diagnostics.Debug.WriteLine("WeatherPaneView.Loaded: " + ex);
                }
            };

            // 面板被关掉/切走时停掉太阳动画，避免定时器在后台一直对场景 SetDefinition。
            Unloaded += (s, e) =>
            {
                try
                {
                    WeatherViewModel.Instance.StopSunAnimIfRunning();
                }
                catch (Exception ex)
                {
                    System.Diagnostics.Debug.WriteLine("WeatherPaneView.Unloaded: " + ex);
                }
            };
        }
    }
}
