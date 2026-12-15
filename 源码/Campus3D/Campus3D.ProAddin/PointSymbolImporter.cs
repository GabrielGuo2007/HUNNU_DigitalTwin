using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using ArcGIS.Core.CIM;
using ArcGIS.Core.Data;
using ArcGIS.Core.Geometry;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;
using Campus3D.Core;

namespace Campus3D.ProAddin
{
    /// <summary>点符号导入结果。</summary>
    internal sealed class PointImportResult
    {
        public bool Success { get; set; }
        public string Message { get; set; } = "";
        public string MapName { get; set; } = "";
        public string OutputPath { get; set; } = "";
        public string ModelFile { get; set; } = "";
        public int PointCount { get; set; }
        public int SpatialReferenceWkid { get; set; }
        public List<string> Warnings { get; } = new List<string>();

        public string BuildText()
        {
            var sb = new StringBuilder();
            sb.AppendLine(Message);
            if (!string.IsNullOrEmpty(MapName))
                sb.AppendLine($"场景：{MapName}");
            if (!string.IsNullOrEmpty(ModelFile))
                sb.AppendLine($"模型：{Path.GetFileName(ModelFile)}");
            if (!string.IsNullOrEmpty(OutputPath))
                sb.AppendLine($"输出：{OutputPath}");
            if (SpatialReferenceWkid > 0)
                sb.AppendLine($"坐标系：WKID {SpatialReferenceWkid}");
            if (PointCount > 0)
                sb.AppendLine($"点要素：{PointCount} 个");
            if (Warnings.Count > 0)
            {
                sb.AppendLine();
                foreach (var w in Warnings) sb.AppendLine("· " + w);
            }
            return sb.ToString();
        }
    }

    /// <summary>
    /// 用「点要素 + 3D 模型标记符号」的方式导入外部模型。
    ///
    /// 与 ModelImporter（3D 对象要素类）的区别：
    ///   · 这条路按任务要求走「点符号」，模型作为符号显示，点是普通点要素
    ///   · 符号载体是 CIMglTFMarker3D，只吃 glTF（.glb/.gltf），不吃 DAE
    ///   · GLB 单文件内嵌贴图，不会出现贴图目录丢失的问题
    ///
    /// 已实测确认的 CIM 结构（Pro 3.5）：
    ///   CIMSymbolReference → CIMPointSymbol → SymbolLayers[0] = CIMglTFMarker3D
    ///   CIMglTFMarker3D 关键属性：
    ///     ModelURI          模型文件路径
    ///     Width / Depth     显示尺寸
    ///     BillboardMode     默认 FaceNearPlane 会让模型像广告牌一样追着相机转，
    ///                       建筑必须设 None
    ///     DominantSizeAxis3D 建筑用 Z（按高度定尺度）
    /// </summary>
    internal static class PointSymbolImporter
    {
        private const string ToolCreateFc = "management.CreateFeatureclass";
        private const string ToolAddField = "management.AddField";
        private const string ToolDelete = "management.Delete";
        private const string ToolExists = "management.Exists";

        public static async Task<PointImportResult> ImportAsync(
            ModelManifest manifest,
            string manifestPath,
            string outputDir,
            string featureClassName)
        {
            var result = new PointImportResult();

            if (manifest?.Models == null || manifest.Models.Count == 0)
            {
                result.Message = "清单中没有可导入的模型。";
                return result;
            }

            var mapView = MapView.Active;
            if (mapView == null)
            {
                result.Message = "请先激活一个三维场景视图。";
                return result;
            }

            var map = mapView.Map;
            if (!map.IsScene)
            {
                result.Message = "当前地图不是三维场景。请新建一个「局部场景」后重试。";
                return result;
            }

            result.MapName = map.Name;

            // 点符号模式只支持一个模型：3D 模型标记符号一次只能挂一个 glb。
            // 多模型需要唯一值渲染器，暂不展开。
            var baseDir = string.IsNullOrEmpty(manifestPath)
                ? Directory.GetCurrentDirectory()
                : Path.GetDirectoryName(Path.GetFullPath(manifestPath));

            var model = manifest.Models.FirstOrDefault(m => m != null);
            if (model == null)
            {
                result.Message = "清单中没有有效模型。";
                return result;
            }

            string modelPath = ManifestValidator.ResolvePath(baseDir, model.File);
            if (!File.Exists(modelPath))
            {
                result.Message = $"模型文件不存在：{modelPath}";
                return result;
            }

            string ext = Path.GetExtension(modelPath).ToLowerInvariant();
            if (ext != ".glb" && ext != ".gltf")
            {
                result.Message =
                    $"点符号需要 glTF 格式（.glb / .gltf），当前是 {ext}。\n" +
                    "请回到 Blender 把「导出格式」改成 GLB 后重新导出。";
                return result;
            }

            if (manifest.Models.Count > 1)
            {
                result.Warnings.Add(
                    $"清单有 {manifest.Models.Count} 个模型，点符号模式只使用第一个（{model.DisplayText}）。" +
                    "多模型请用「批量导入」。");
            }

            result.ModelFile = modelPath;

            if (string.IsNullOrWhiteSpace(featureClassName))
                featureClassName = "Campus3D_Points";

            await QueuedTask.Run(() =>
            {
                try
                {
                    RunImport(manifest, modelPath, model, outputDir, featureClassName, result);
                }
                catch (Exception ex)
                {
                    result.Message = "点符号导入异常：" + ex.Message;
                }
            });

            if (string.IsNullOrEmpty(result.Message))
            {
                result.Success = result.PointCount > 0;
                result.Message = result.Success
                    ? $"点符号导入完成：{result.PointCount} 个点要素。"
                    : "未能写入任何点要素。";
            }

            return result;
        }

        private static void RunImport(
            ModelManifest manifest,
            string modelPath,
            ModelEntry model,
            string outputDir,
            string fcName,
            PointImportResult result)
        {
            string gdb = ModelImporter.EnsureFileGeodatabase(outputDir);
            if (gdb == null)
            {
                result.Message = "无法创建输出文件地理数据库：" + outputDir;
                return;
            }

            string fcPath = Path.Combine(gdb, fcName);
            if (ExistsItem(fcPath)) RunTool(ToolDelete, fcPath);

            int wkid = manifest.SpatialReferenceWkid > 0 ? manifest.SpatialReferenceWkid : 4547;
            result.SpatialReferenceWkid = wkid;

            // 建带 Z 的点要素类
            if (!RunTool(ToolCreateFc, gdb, fcName, "POINT", null,
                         "DISABLED", "ENABLED", wkid.ToString(CultureInfo.InvariantCulture)))
            {
                result.Message = "创建点要素类失败：" + fcPath;
                return;
            }

            AddFields(fcPath);

            // 写点
            var sr = SpatialReferenceBuilder.CreateSpatialReference(wkid);
            int written = 0;

            using (var geodatabase = new Geodatabase(new FileGeodatabaseConnectionPath(new Uri(gdb))))
            using (var table = geodatabase.OpenDataset<Table>(fcName))
            {
                string shapeField = ((FeatureClassDefinition)table.GetDefinition()).GetShapeField();
                using (var insert = table.CreateInsertCursor())
                {
                    foreach (var entry in manifest.Models.Where(m => m != null))
                    {
                        using (var buffer = table.CreateRowBuffer())
                        {
                            buffer[shapeField] = MapPointBuilderEx.CreateMapPoint(
                                entry.X, entry.Y, entry.Z, sr);
                            TrySet(buffer, "C3D_ID", entry.Id);
                            TrySet(buffer, "C3D_NAME", entry.Name);
                            TrySet(buffer, "C3D_CAT", entry.Category.ToString());
                            TrySet(buffer, "C3D_CODE", entry.BuildingCode);
                            TrySet(buffer, "C3D_FLOORS", entry.Floors);
                            TrySet(buffer, "C3D_HEIGHT", entry.Height);
                            TrySet(buffer, "C3D_FILE", Path.GetFileName(entry.File));
                            insert.Insert(buffer);
                        }
                        written++;
                    }
                    insert.Flush();
                }
            }

            result.PointCount = written;
            result.OutputPath = fcPath;

            // 加图层并设 3D 模型标记符号
            ApplyModelSymbols(fcPath, fcName, modelPath, model.Height, result);
        }

        private static void TrySet(RowBuffer buffer, string field, object value)
        {
            try { buffer[field] = value; } catch { /* 字段不存在就跳过 */ }
        }

        private static void AddFields(string fcPath)
        {
            RunTool(ToolAddField, fcPath, "C3D_ID", "TEXT", null, null, 64);
            RunTool(ToolAddField, fcPath, "C3D_NAME", "TEXT", null, null, 128);
            RunTool(ToolAddField, fcPath, "C3D_CAT", "TEXT", null, null, 32);
            RunTool(ToolAddField, fcPath, "C3D_CODE", "TEXT", null, null, 32);
            RunTool(ToolAddField, fcPath, "C3D_FLOORS", "LONG");
            RunTool(ToolAddField, fcPath, "C3D_HEIGHT", "DOUBLE");
            RunTool(ToolAddField, fcPath, "C3D_FILE", "TEXT", null, null, 260);
        }

        /// <summary>
        /// 把图层符号设成「3D 模型标记符号」，模型指向 glb。
        /// </summary>
        private static void ApplyModelSymbols(
            string fcPath, string layerName, string glbPath, double height, PointImportResult result)
        {
            var map = MapView.Active?.Map;
            if (map == null) return;

            // 重导时先清掉同名旧图层，避免叠加失效图层
            try
            {
                var stale = map.GetLayersAsFlattenedList()
                    .OfType<FeatureLayer>()
                    .Where(l => string.Equals(l.Name, layerName, StringComparison.Ordinal))
                    .ToList();
                foreach (var l in stale) map.RemoveLayer(l);
            }
            catch { }

            var lcp = new LayerCreationParams(new Uri(fcPath)) { Name = layerName };
            var layer = LayerFactory.Instance.CreateLayer<FeatureLayer>(lcp, map);
            if (layer == null)
            {
                result.Warnings.Add("图层创建失败，符号未设置。");
                return;
            }

            // 模型尺寸：以建筑高度为基准，宽深取 1.2 倍，避免过扁
            double size = height > 0 ? height : 20.0;

            var marker = new CIMglTFMarker3D
            {
                ModelURI = glbPath,
                Width = size * 1.2,
                Depth = size * 1.2,
                Size = size,
                // 建筑必须固定朝向。默认 FaceNearPlane 会让模型追着相机转
                BillboardMode3D = BillboardMode.None,
                DominantSizeAxis3D = DominantSizeAxis.Z,
                AnchorPointUnits = SymbolUnits.Absolute,
                IsRestricted = false,
            };

            var pointSymbol = new CIMPointSymbol
            {
                SymbolLayers = new CIMSymbolLayer[] { marker },
                Angle = 0.0,
                ScaleX = 1.0,
            };

            var cim = layer.GetDefinition() as CIMFeatureLayer;
            if (cim == null)
            {
                result.Warnings.Add("读取图层 CIM 失败，符号未设置。");
                return;
            }

            cim.Renderer = new CIMSimpleRenderer
            {
                Symbol = new CIMSymbolReference { Symbol = pointSymbol },
            };

            layer.SetDefinition(cim);
        }

        private static bool RunTool(string tool, params object[] args)
        {
            var gp = Geoprocessing.ExecuteToolAsync(tool,
                Geoprocessing.MakeValueArray(args), null, null, null, GPExecuteToolFlags.None);
            gp.Wait();
            return gp.Result != null && !gp.Result.IsFailed;
        }

        private static bool ExistsItem(string path)
        {
            try
            {
                var gp = Geoprocessing.ExecuteToolAsync(ToolExists,
                    Geoprocessing.MakeValueArray(new object[] { path }),
                    null, null, null, GPExecuteToolFlags.None);
                gp.Wait();
                var values = gp.Result?.Values;
                if (values == null || values.Count == 0) return false;
                return string.Equals(values[0], "true", StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return false;
            }
        }
    }
}
