using System;
using System.IO;
using ArcGIS.Desktop.Framework.Contracts;
using ArcGIS.Desktop.Framework.Dialogs;
using Microsoft.Win32;

namespace Campus3D.ProAddin
{
    /// <summary>
    /// 选择 manifest.json。选中后立即加载并回填会话状态。
    /// </summary>
    internal class SelectManifestButton : Button
    {
        protected override void OnClick()
        {
            var dlg = new OpenFileDialog
            {
                Title = "选择校园三维模型清单",
                Filter = "模型清单 (manifest*.json)|manifest*.json|JSON 文件 (*.json)|*.json|所有文件 (*.*)|*.*",
                CheckFileExists = true,
                Multiselect = false
            };

            if (dlg.ShowDialog() != true) return;

            string path = dlg.FileName;
            var manifest = Core.ManifestValidator.TryLoad(path, out string error);
            if (manifest == null)
            {
                MessageBox.Show("读取清单失败：" + error, "校园三维",
                    System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Error);
                return;
            }

            ManifestSession.Current.ManifestPath = path;
            ManifestSession.Current.LastManifest = manifest;

            MessageBox.Show(
                $"已加载清单\n\n校园：{manifest.CampusName}\n模型数：{manifest.Models.Count}\n坐标系 WKID：{manifest.SpatialReferenceWkid}\n路径：{Path.GetFileName(path)}",
                "校园三维", System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Information);
        }
    }
}
