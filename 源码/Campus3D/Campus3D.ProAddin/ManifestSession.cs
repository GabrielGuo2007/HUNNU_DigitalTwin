using System;
using Campus3D.Core;

namespace Campus3D.ProAddin
{
    /// <summary>
    /// 模块级会话状态。Pro Add-in 内各按钮共享。
    /// </summary>
    internal sealed class ManifestSession
    {
        private static readonly Lazy<ManifestSession> _instance =
            new Lazy<ManifestSession>(() => new ManifestSession());

        public static ManifestSession Current => _instance.Value;

        private ManifestSession() { }

        /// <summary>当前选中的清单路径。</summary>
        public string ManifestPath { get; set; } = "";

        /// <summary>最近一次加载的清单。</summary>
        public ModelManifest LastManifest { get; set; }

        /// <summary>最近一次质检报告。</summary>
        public ValidationReport LastReport { get; set; }

        /// <summary>上一次导入使用的地图（用于重复导入时定位图层）。</summary>
        public string LastImportMapName { get; set; } = "";

        /// <summary>导入生成的要素类路径，供后续定位/更新使用。</summary>
        public string LastFeatureClassPath { get; set; } = "";
    }
}
