using System;
using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Framework.Contracts;

namespace SkyDome.ProAddin
{
    /// <summary>
    /// 功能区「天球 · 退出漫游」按钮。
    ///
    /// 漫游工具是 MapTool，激活后一直吃键盘；除了按 Esc（Pro 自己会把工具切回
    /// 「浏览」），再给一个显眼的按钮：先停掉漫游的定时器，再把当前工具切回
    /// esri_mapping_exploreTool，否则工具还挂着、WASD 仍被它吃掉。
    /// </summary>
    internal class ExitWalkButton : Button
    {
        protected override async void OnClick()
        {
            // 先停表，避免切工具过程中还在推相机
            FirstPersonTool.StopCurrent();

            try
            {
                await FrameworkApplication.SetCurrentToolAsync("esri_mapping_exploreTool");
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine("ExitWalkButton: " + ex.Message);
            }
        }
    }
}
