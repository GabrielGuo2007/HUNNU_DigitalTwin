using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Framework.Contracts;

namespace SkyDome.ProAddin
{
    /// <summary>
    /// Add-in 模块入口。autoLoad 设为 true，保证「天球」选项卡一启动就可用。
    /// </summary>
    internal class Module1 : Module
    {
        private static Module1 _this = null;

        public static Module1 Current
            => _this ??= (Module1)FrameworkApplication.FindModule("SkyDome_ProAddin_Module");

        protected override bool CanUnload() => true;

        protected override bool Initialize() => base.Initialize();
    }
}
