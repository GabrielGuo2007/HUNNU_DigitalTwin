using System;
using System.IO;
using ArcGIS.Desktop.Framework.Contracts;
using ArcGIS.Desktop.Framework.Dialogs;
using Campus3D.Core;

namespace Campus3D.ProAddin
{
    /// <summary>
    /// 批量导入：读取已选清单，逐模型导入当前局部场景。
    /// </summary>
    internal class ImportModelsButton : Button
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

            // 先体检：有致命错误就不往下走，避免导入到一半失败
            var report = ManifestValidator.Validate(manifest, manifestPath);
            ManifestSession.Current.LastReport = report;
            if (report.HasFatalErrors)
            {
                MessageBox.Show(
                    $"清单存在 {report.ErrorCount} 个致命错误，无法导入。\n请先点「校验清单」查看详情并修正。",
                    "校园三维", System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Warning);
                return;
            }

            // 输出默认放在清单同级目录下的 Campus3D_Output
            string manifestDir = Path.GetDirectoryName(Path.GetFullPath(manifestPath)) ?? ".";
            string outDir = Path.Combine(manifestDir, "Campus3D_Output");

            try
            {
                var result = await ModelImporter.ImportAsync(
                    manifest, manifestPath, outDir, "Campus3D_Models", null);

                ManifestSession.Current.LastImportMapName = result.MapName;
                ManifestSession.Current.LastFeatureClassPath = result.OutputPath;

                MessageBox.Show(result.BuildText(), "校园三维 · 导入结果",
                    System.Windows.MessageBoxButton.OK,
                    result.Success
                        ? System.Windows.MessageBoxImage.Information
                        : System.Windows.MessageBoxImage.Warning);
            }
            catch (Exception ex)
            {
                MessageBox.Show("导入失败：" + ex.Message, "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Error);
            }
        }
    }
}
