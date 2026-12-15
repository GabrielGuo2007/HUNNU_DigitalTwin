using System;
using System.Collections.Generic;
using System.Text.Json.Serialization;

namespace Campus3D.Core
{
    /// <summary>
    /// 建筑类型。用于决定符号化配色与分组。
    /// </summary>
    public enum BuildingCategory
    {
        /// <summary>教学楼</summary>
        Teaching,
        /// <summary>实验楼</summary>
        Laboratory,
        /// <summary>宿舍</summary>
        Dormitory,
        /// <summary>行政办公</summary>
        Administration,
        /// <summary>图书馆</summary>
        Library,
        /// <summary>食堂</summary>
        Canteen,
        /// <summary>体育场馆</summary>
        Sports,
        /// <summary>道路</summary>
        Road,
        /// <summary>绿化水体</summary>
        Landscape,
        /// <summary>其他</summary>
        Other
    }

    /// <summary>
    /// 清单中的单个三维模型条目。
    /// </summary>
    public sealed class ModelEntry
    {
        /// <summary>唯一标识，建议用英文小写与下划线，例如 lib_main。</summary>
        public string Id { get; set; } = "";

        /// <summary>显示名称，例如 图书馆主楼。</summary>
        public string Name { get; set; } = "";

        /// <summary>模型文件名（相对 ManifestDirectory 或绝对路径）。</summary>
        public string File { get; set; } = "";

        /// <summary>建筑类型。</summary>
        [JsonConverter(typeof(JsonStringEnumConverter))]
        public BuildingCategory Category { get; set; } = BuildingCategory.Other;

        /// <summary>插入点 X（地图单位，通常为米；CGCS2000 3 Degree GK Zone 或 WGS84 UTM）。</summary>
        public double X { get; set; }

        /// <summary>插入点 Y。</summary>
        public double Y { get; set; }

        /// <summary>底部高程（米）。为 0 表示贴地。</summary>
        public double Z { get; set; }

        /// <summary>绕 Z 轴旋转角度（度，逆时针为正）。</summary>
        public double Rotation { get; set; }

        /// <summary>统一缩放系数，1.0 表示原始尺寸。</summary>
        public double Scale { get; set; } = 1.0;

        /// <summary>楼层数，用于质检与校核高度。</summary>
        public int Floors { get; set; }

        /// <summary>模型实际高度（米），由 Blender 导出脚本回填。</summary>
        public double Height { get; set; }

        /// <summary>三角面数量，由 Blender 导出脚本回填，用于性能质检。</summary>
        public int TriangleCount { get; set; }

        /// <summary>文件字节数，由导出脚本回填。</summary>
        public long FileSizeBytes { get; set; }

        /// <summary>建筑编号，例如 01、02，用于与教务处台账对齐。</summary>
        public string BuildingCode { get; set; } = "";

        /// <summary>备注。</summary>
        public string Note { get; set; } = "";

        [JsonIgnore]
        public string DisplayText => string.IsNullOrWhiteSpace(Name) ? Id : Name;
    }

    /// <summary>
    /// 模型清单根对象，对应 manifest.json。
    /// </summary>
    public sealed class ModelManifest
    {
        /// <summary>清单格式版本，当前为 1。</summary>
        public int SchemaVersion { get; set; } = 1;

        /// <summary>校园名称。</summary>
        public string CampusName { get; set; } = "";

        /// <summary>坐标系 WKID，例如 4547 表示 CGCS2000 3 Degree GK CM 117E。</summary>
        public int SpatialReferenceWkid { get; set; }

        /// <summary>生成时间（ISO 8601）。</summary>
        public string GeneratedAt { get; set; } = "";

        /// <summary>导出人。</summary>
        public string GeneratedBy { get; set; } = "";

        /// <summary>模型条目列表。</summary>
        public List<ModelEntry> Models { get; set; } = new List<ModelEntry>();

        /// <summary>
        /// 单个模型的三角面阈值，超过时质检标记为警告。校园场景建议 50000。
        /// </summary>
        public int TriangleWarningThreshold { get; set; } = 50000;
    }
}
