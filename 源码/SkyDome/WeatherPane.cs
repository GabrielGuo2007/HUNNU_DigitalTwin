using System;
using System.Threading.Tasks;
using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Framework.Contracts;
using ArcGIS.Desktop.Framework.Dialogs;

namespace SkyDome.ProAddin
{
    /// <summary>
    /// 「天球天气」常驻面板。UI 全在 WeatherPaneView.xaml + WeatherViewModel 里。
    ///
    /// 这里的每个入口都包了 try/catch：面板类在构造/初始化时抛异常，
    /// Pro 会把整个 dockpane 判为创建失败，表现就是「点按钮没反应」。
    /// 宁可把异常吞掉写进调试输出，也不能让面板开不出来。
    /// </summary>
    internal class WeatherPane : DockPane
    {
        internal const string PaneId = "SkyDome_DockPane_Weather";

        public WeatherPane()
        {
        }

        protected override Task InitializeAsync()
        {
            try
            {
                _ = WeatherViewModel.Instance.RefreshAsync();
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine("WeatherPane.InitializeAsync: " + ex);
            }
            return base.InitializeAsync();
        }

        internal static void Show()
        {
            try
            {
                var pane = FrameworkApplication.DockPaneManager.Find(PaneId);
                if (pane == null)
                {
                    MessageBox.Show(
                        "找不到名为 SkyDome_DockPane_Weather 的面板定义。\n\n"
                        + "通常是因为 Pro 还在用旧版插件缓存。请完全退出 ArcGIS Pro 再重新启动。",
                        "天球天气", System.Windows.MessageBoxButton.OK,
                        System.Windows.MessageBoxImage.Warning);
                    return;
                }
                pane.Activate();
            }
            catch (Exception ex)
            {
                MessageBox.Show("打开天气面板失败：" + ex.Message,
                    "天球天气", System.Windows.MessageBoxButton.OK,
                    System.Windows.MessageBoxImage.Error);
            }
        }
    }
}
