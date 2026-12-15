using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Campus3D.Core
{
    /// <summary>
    /// manifest.json 的读取、写入与校验。
    /// 该类不引用任何 ArcGIS 程序集，可脱离 ArcGIS Pro 单独运行与测试。
    /// </summary>
    public static class ManifestValidator
    {
        /// <summary>ArcGIS Pro / 3D Analyst 可导入的三维模型扩展名。</summary>
        public static readonly HashSet<string> SupportedExtensions =
            new HashSet<string>(StringComparer.OrdinalIgnoreCase)
            {
                ".dae", ".fbx", ".obj", ".gltf", ".glb",
                ".dwg", ".ifc", ".usdc", ".usdz", ".3ds", ".flt"
            };

        private static readonly JsonSerializerOptions ReadOptions = new JsonSerializerOptions
        {
            PropertyNameCaseInsensitive = true,
            ReadCommentHandling = JsonCommentHandling.Skip,
            AllowTrailingCommas = true
        };

        private static readonly JsonSerializerOptions WriteOptions = new JsonSerializerOptions
        {
            WriteIndented = true,
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        };

        /// <summary>从文件读取清单。</summary>
        /// <exception cref="FileNotFoundException">文件不存在。</exception>
        /// <exception cref="JsonException">JSON 格式错误。</exception>
        public static ModelManifest Load(string manifestPath)
        {
            if (string.IsNullOrWhiteSpace(manifestPath))
                throw new ArgumentException("清单路径不能为空。", nameof(manifestPath));
            if (!File.Exists(manifestPath))
                throw new FileNotFoundException("找不到清单文件：" + manifestPath, manifestPath);

            string json = File.ReadAllText(manifestPath);
            var manifest = JsonSerializer.Deserialize<ModelManifest>(json, ReadOptions);
            if (manifest == null)
                throw new JsonException("清单内容为空或格式不正确。");
            if (manifest.Models == null)
                manifest.Models = new List<ModelEntry>();
            return manifest;
        }

        /// <summary>尝试读取清单，失败时返回 null 并输出错误原因。</summary>
        public static ModelManifest TryLoad(string manifestPath, out string error)
        {
            error = null;
            try
            {
                return Load(manifestPath);
            }
            catch (Exception ex)
            {
                error = ex.Message;
                return null;
            }
        }

        /// <summary>写出清单（导出脚本的可选环节）。</summary>
        public static void Save(ModelManifest manifest, string manifestPath)
        {
            string dir = Path.GetDirectoryName(Path.GetFullPath(manifestPath));
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);

            string json = JsonSerializer.Serialize(manifest, WriteOptions);
            File.WriteAllText(manifestPath, json);
        }

        /// <summary>
        /// 校验清单。manifestPath 用于解析条目中的相对路径。
        /// </summary>
        public static ValidationReport Validate(ModelManifest manifest, string manifestPath)
        {
            var report = new ValidationReport();
            if (manifest == null)
            {
                report.Issues.Add(NewIssue(IssueSeverity.Error, "", "", "MANIFEST_NULL", "清单为空。"));
                return report;
            }

            report.TotalModels = manifest.Models.Count;

            if (report.TotalModels == 0)
            {
                report.Issues.Add(NewIssue(IssueSeverity.Error, "", "", "MANIFEST_EMPTY", "清单中没有任何模型条目。"));
                return report;
            }

            if (manifest.SchemaVersion != 1)
            {
                report.Issues.Add(NewIssue(IssueSeverity.Warning, "", "", "SCHEMA_VERSION",
                    $"清单格式版本为 {manifest.SchemaVersion}，当前程序支持版本 1，可能存在不兼容字段。"));
            }

            if (manifest.SpatialReferenceWkid <= 0)
            {
                report.Issues.Add(NewIssue(IssueSeverity.Warning, "", "", "NO_SR",
                    "清单未指定坐标系 WKID，导入时将依赖当前地图的坐标系，可能造成偏移。"));
            }

            string baseDir = string.IsNullOrEmpty(manifestPath)
                ? Directory.GetCurrentDirectory()
                : Path.GetDirectoryName(Path.GetFullPath(manifestPath));

            // 重名与重编号检测
            var seenIds = new Dictionary<string, ModelEntry>(StringComparer.OrdinalIgnoreCase);
            var seenCodes = new Dictionary<string, ModelEntry>(StringComparer.OrdinalIgnoreCase);

            foreach (var entry in manifest.Models)
            {
                if (entry == null) continue;

                string label = string.IsNullOrWhiteSpace(entry.Name) ? entry.Id : entry.Name;
                bool fatal = false;

                // ---- Id ----
                if (string.IsNullOrWhiteSpace(entry.Id))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Error, "", label, "ID_MISSING", "缺少 Id 字段。"));
                    fatal = true;
                }
                else if (seenIds.TryGetValue(entry.Id, out var dupId))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "ID_DUPLICATE",
                        $"Id「{entry.Id}」与条目「{dupId.DisplayText}」重复。"));
                    fatal = true;
                }
                else
                {
                    seenIds[entry.Id] = entry;
                }

                // ---- BuildingCode ----
                if (!string.IsNullOrWhiteSpace(entry.BuildingCode))
                {
                    if (seenCodes.TryGetValue(entry.BuildingCode, out var dupCode))
                    {
                        report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "CODE_DUPLICATE",
                            $"建筑编号「{entry.BuildingCode}」与「{dupCode.DisplayText}」重复。"));
                    }
                    else
                    {
                        seenCodes[entry.BuildingCode] = entry;
                    }
                }

                // ---- File ----
                string resolved = "";
                bool fileOk = false;
                if (string.IsNullOrWhiteSpace(entry.File))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "FILE_MISSING_FIELD", "缺少 File 字段。"));
                    fatal = true;
                }
                else
                {
                    resolved = ResolvePath(baseDir, entry.File);
                    string ext = Path.GetExtension(resolved);
                    if (!SupportedExtensions.Contains(ext))
                    {
                        report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "FILE_UNSUPPORTED",
                            $"扩展名「{ext}」不受支持。可用：{string.Join(" ", SupportedExtensions)}。"));
                        fatal = true;
                    }
                    else if (!File.Exists(resolved))
                    {
                        report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "FILE_NOT_FOUND",
                            $"找不到模型文件：{resolved}"));
                        fatal = true;
                    }
                    else
                    {
                        fileOk = true;
                        long len = new FileInfo(resolved).Length;
                        if (len == 0)
                        {
                            report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "FILE_EMPTY", "模型文件是空的（0 字节）。"));
                            fatal = true;
                            fileOk = false;
                        }
                        else
                        {
                            report.TotalBytes += len;
                            if (entry.FileSizeBytes > 0 && entry.FileSizeBytes != len)
                            {
                                report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "FILE_SIZE_MISMATCH",
                                    $"清单记录 {ValidationReport.FormatBytes(entry.FileSizeBytes)}，实际 {ValidationReport.FormatBytes(len)}，文件可能已被替换。"));
                            }
                        }
                    }
                }

                // ---- 坐标 ----
                if (!IsFinite(entry.X) || !IsFinite(entry.Y))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "COORD_INVALID",
                        $"插入点坐标非法：X={entry.X}, Y={entry.Y}。"));
                    fatal = true;
                }
                else if (Math.Abs(entry.X) < 1e-9 && Math.Abs(entry.Y) < 1e-9)
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "COORD_ZERO",
                        "插入点位于 (0,0)，很可能是尚未定位的模型。"));
                }

                if (!IsFinite(entry.Z))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "Z_INVALID",
                        "底部高程非法，将按 0 处理。"));
                }

                // ---- 缩放与旋转 ----
                if (!IsFinite(entry.Scale) || entry.Scale <= 0)
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Error, entry.Id, label, "SCALE_INVALID",
                        $"缩放系数必须为正数，当前为 {entry.Scale}。"));
                    fatal = true;
                }
                else if (entry.Scale != 1.0 && (entry.Scale < 0.01 || entry.Scale > 100))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "SCALE_EXTREME",
                        $"缩放系数 {entry.Scale} 偏离常规范围，请确认单位一致（Blender 默认米）。"));
                }

                if (!IsFinite(entry.Rotation))
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Info, entry.Id, label, "ROTATION_INVALID",
                        "旋转角度非法，将按 0 处理。"));
                }

                // ---- 三角面 ----
                if (entry.TriangleCount > manifest.TriangleWarningThreshold)
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "TRIANGLES_HIGH",
                        $"三角面 {entry.TriangleCount:N0} 超过阈值 {manifest.TriangleWarningThreshold:N0}，建议减面。"));
                }
                else if (entry.TriangleCount == 0 && fileOk)
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Info, entry.Id, label, "TRIANGLES_UNKNOWN",
                        "三角面数量未记录，建议用 Blender 导出脚本回填以便性能评估。"));
                }

                // ---- 楼层与高度一致性 ----
                if (entry.Floors > 0 && entry.Height > 0)
                {
                    double perFloor = entry.Height / entry.Floors;
                    if (perFloor < 2.0 || perFloor > 8.0)
                    {
                        report.Issues.Add(NewIssue(IssueSeverity.Warning, entry.Id, label, "FLOOR_HEIGHT",
                            $"层高推算为 {perFloor:F2} 米（{entry.Height:F1}m / {entry.Floors} 层），超出常规 2–8 米。"));
                    }
                }

                // ---- 命名规范 ----
                if (!string.IsNullOrWhiteSpace(entry.Id) && entry.Id != entry.Id.Trim())
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Info, entry.Id, label, "ID_WHITESPACE",
                        "Id 首尾包含空白字符。"));
                }
                if (!string.IsNullOrWhiteSpace(entry.Name) && entry.Name.Length > 40)
                {
                    report.Issues.Add(NewIssue(IssueSeverity.Info, entry.Id, label, "NAME_TOO_LONG",
                        "名称过长，建议控制在 40 字以内以便在场景图层面板中显示。"));
                }

                if (!fatal) report.ValidModels++;
            }

            report.TotalTriangles = 0;
            foreach (var e in manifest.Models)
            {
                if (e != null && e.TriangleCount > 0) report.TotalTriangles += e.TriangleCount;
            }

            return report;
        }

        /// <summary>把清单里的相对路径解析为绝对路径。</summary>
        public static string ResolvePath(string baseDir, string file)
        {
            if (Path.IsPathRooted(file)) return file;
            if (string.IsNullOrEmpty(baseDir)) return Path.GetFullPath(file);
            return Path.GetFullPath(Path.Combine(baseDir, file.Replace('/', '\\')));
        }

        private static bool IsFinite(double v) => !double.IsNaN(v) && !double.IsInfinity(v);

        private static ValidationIssue NewIssue(IssueSeverity sev, string id, string name, string code, string msg)
            => new ValidationIssue { Severity = sev, EntryId = id, EntryName = name, Code = code, Message = msg };
    }
}
