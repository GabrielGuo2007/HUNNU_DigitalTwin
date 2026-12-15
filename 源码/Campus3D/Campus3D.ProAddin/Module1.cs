using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Framework.Contracts;

namespace Campus3D.ProAddin
{
    /// <summary>
    /// Add-in 模块入口。autoLoad 设为 true，保证「校园三维」选项卡一启动就可用。
    /// </summary>
    internal class Module1 : Module
    {
        private static Module1 _this = null;

        public static Module1 Current => _this ??= (Module1)FrameworkApplication.FindModule("Campus3D_ProAddin_Module");

        protected override bool CanUnload()
        {
            return true;
        }

        protected override bool Initialize()
        {
            return base.Initialize();
        }
    }
}
