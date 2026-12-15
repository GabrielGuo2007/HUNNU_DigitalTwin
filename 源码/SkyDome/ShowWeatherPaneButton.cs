using System;
using ArcGIS.Desktop.Framework.Contracts;

namespace SkyDome.ProAddin
{
    /// <summary>功能区「天球 · 天气切换」按钮，点开常驻面板。</summary>
    internal class ShowWeatherPaneButton : Button
    {
        protected override void OnClick()
        {
            WeatherPane.Show();
        }
    }
}
