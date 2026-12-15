using System;
using System.Threading.Tasks;
using ArcGIS.Desktop.Framework.Contracts;
using ArcGIS.Desktop.Framework.Dialogs;
using Campus3D.Core;

namespace Campus3D.ProAddin
{
    /// <summary>
    /// 校验清单：读取 manifest.json 做离线质检，弹窗显示报告。
    /// 只依赖 Campus3D.Core，不需要 3D Analyst 许可。
    /// </summary>
    internal class ValidateManifestButton : Button
    {
        protected override void OnClick()
        {
            string path = ManifestSession.Current.ManifestPath;
            if (string.IsNullOrWhiteSpace(path) || !System.IO.File.Exists(path))
            {
                MessageBox.Show("请先用「选择清单」按钮指定 manifest.json。", "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Information);
                return;
            }

            var manifest = ManifestValidator.TryLoad(path, out string error);
            if (manifest == null)
            {
                MessageBox.Show("读取清单失败：" + error, "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Error);
                return;
            }

            var report = ManifestValidator.Validate(manifest, path);
            ManifestSession.Current.LastManifest = manifest;
            ManifestSession.Current.LastReport = report;

            string text = report.BuildSummary();
            if (text.Length > 3000)
                text = text.Substring(0, 3000) + "\n…（报告过长，完整内容请用 Campus3D.Cli 查看）";

            MessageBox.Show(text, "校园三维 · 质检报告",
                System.Windows.MessageBoxButton.OK,
                report.HasFatalErrors
                    ? System.Windows.MessageBoxImage.Warning
                    : System.Windows.MessageBoxImage.Information);
        }
    }
}
