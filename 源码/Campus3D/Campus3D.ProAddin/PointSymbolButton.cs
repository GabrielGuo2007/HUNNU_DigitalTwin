using System;
using System.IO;
using ArcGIS.Desktop.Framework.Contracts;
using ArcGIS.Desktop.Framework.Dialogs;
using Campus3D.Core;

namespace Campus3D.ProAddin
{
    /// <summary>
    /// 点符号导入：用点要素 + 3D 模型标记符号显示外部模型（glTF）。
    /// </summary>
    internal class PointSymbolButton : Button
    {
        protected override async void OnClick()
        {
            string manifestPath = ManifestSession.Current.ManifestPath;
            if (string.IsNullOrWhiteSpace(manifestPath) || !File.Exists(manifestPath))
            {
                MessageBox.Show("请先用「选择清单」按钮指定 manifest.json。", "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Information);
                return;
            }

            var manifest = ManifestSession.Current.LastManifest
                           ?? ManifestValidator.TryLoad(manifestPath, out _);
            if (manifest == null)
            {
                MessageBox.Show("清单读取失败，请重新选择。", "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Error);
                return;
            }

            var report = ManifestValidator.Validate(manifest, manifestPath);
            ManifestSession.Current.LastReport = report;
            if (report.HasFatalErrors)
            {
                MessageBox.Show(
                    $"清单存在 {report.ErrorCount} 个致命错误，无法导入。\n请先点「校验清单」查看详情并修正。",
                    "校园三维", System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Warning);
                return;
            }

            string manifestDir = Path.GetDirectoryName(Path.GetFullPath(manifestPath)) ?? ".";
            string outDir = Path.Combine(manifestDir, "Campus3D_Output");

            try
            {
                var result = await PointSymbolImporter.ImportAsync(
                    manifest, manifestPath, outDir, "Campus3D_Points");

                ManifestSession.Current.LastImportMapName = result.MapName;
                ManifestSession.Current.LastFeatureClassPath = result.OutputPath;

                MessageBox.Show(result.BuildText(), "校园三维 · 点符号导入",
                    System.Windows.MessageBoxButton.OK,
                    result.Success
                        ? System.Windows.MessageBoxImage.Information
                        : System.Windows.MessageBoxImage.Warning);
            }
            catch (Exception ex)
            {
                MessageBox.Show("点符号导入失败：" + ex.Message, "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Error);
            }
        }
    }
}
