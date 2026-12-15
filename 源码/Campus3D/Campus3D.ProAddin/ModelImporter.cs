using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using ArcGIS.Core.CIM;
using ArcGIS.Core.Data;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;
using Campus3D.Core;

namespace Campus3D.ProAddin
{
    /// <summary>导入结果。</summary>
    internal sealed class ImportResult
    {
        public bool Success { get; set; }
        public string Message { get; set; } = "";
        public string MapName { get; set; } = "";
        public bool IsLocalScene { get; set; }
        public string OutputPath { get; set; } = "";
        public int SpatialReferenceWkid { get; set; }
        public int ImportedCount { get; set; }
        public int FailedCount { get; set; }
        public int AttributedCount { get; set; }
        public List<string> Failures { get; } = new List<string>();

        public string BuildText()
        {
            var sb = new StringBuilder();
            sb.AppendLine(Message);
            sb.AppendLine();
            if (!string.IsNullOrEmpty(MapName))
                sb.AppendLine($"场景：{MapName}（{(IsLocalScene ? "局部场景" : "全局场景")}）");
            if (!string.IsNullOrEmpty(OutputPath))
                sb.AppendLine($"输出：{OutputPath}");
            if (SpatialReferenceWkid > 0)
                sb.AppendLine($"坐标系：WKID {SpatialReferenceWkid}");
            if (AttributedCount > 0)
                sb.AppendLine($"已写入业务属性：{AttributedCount} 条");
            if (Failures.Count > 0)
            {
                sb.AppendLine();
                sb.AppendLine("失败明细：");
                foreach (var f in Failures.Take(20)) sb.AppendLine("  · " + f);
                if (Failures.Count > 20) sb.AppendLine($"  …另有 {Failures.Count - 20} 条");
            }
            return sb.ToString();
        }
    }

    /// <summary>
    /// 把 manifest 中的三维模型批量导入当前局部场景。
    ///
    /// 实现要点（均在本机 Pro 3.5.2 上实测确认）：
    ///
    /// 1. management.Import3DObjects 的签名是
    ///    (files_and_folders, updated_features, update, translate, elevation,
    ///     scale, rotate, y_is_up)，一次调用处理一个文件。
    ///    早期 SDK 文档里的 9 参数版本已经过时。
    ///
    /// 2. 输出是「3D 对象要素类」。模型以外部文件引用方式记录，
    ///    定位与变换写在 ESRI3DO_OX/OY/OZ（插入点）等字段中，
    ///    并不会把网格烘焙进 geometry —— 这正是批量定位需要的形态。
    ///
    /// 3. translate 直接写入 ESRI3DO_OX/OY，所以清单坐标只经 translate 传入，
    ///    模型文件本身必须保持原点建模，否则会二次偏移。
    ///
    /// 4. updated_features 必须给独立的 .gdb 要素类路径，
    ///    它不受 env.workspace 影响，否则会在当前目录凭空建子 GDB。
    ///
    /// 5. Import3DObjects 输出的要素类坐标系是写死的 WKID 3857，
    ///    arcpy.env.outputCoordinateSystem 对它无效（已实测）。
    ///    但插入点数值是按我们传入的 translate 原样写入的，
    ///    所以输出后用 DefineProjection 把标注改成清单的 WKID 即可 ——
    ///    这是「改标注」不是「重投影」，不改任何坐标数值，正是要的效果。
    ///    不能用 Project：3857 的坐标拿到 4547 下重投影会直接失败。
    /// </summary>
    internal static class ModelImporter
    {
        public delegate void ProgressHandler(int index, int total, string message);

        private const string ToolImport = "management.Import3DObjects";
        private const string ToolCreateGdb = "management.CreateFileGDB";
        private const string ToolDelete = "management.Delete";
        private const string ToolAddField = "management.AddField";
        private const string ToolDefineSrs = "management.DefineProjection";

        /// <summary>调试日志路径，写在输出目录下，便于定位导入失败原因。</summary>
        private static string _logPath = "";

        private static void Log(string message)
        {
            try
            {
                if (string.IsNullOrEmpty(_logPath)) return;
                File.AppendAllText(_logPath, message + Environment.NewLine, Encoding.UTF8);
            }
            catch { /* 日志失败不影响导入 */ }
        }

        private static void StartLog(string outputDir)
        {
            try
            {
                Directory.CreateDirectory(outputDir);
                _logPath = Path.Combine(outputDir, "import.log");
                File.WriteAllText(_logPath,
                    "=== Campus3D 导入日志 " +
                    DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " ===" +
                    Environment.NewLine, Encoding.UTF8);
            }
            catch { _logPath = ""; }
        }

        /// <summary>把 IGPResult 的诊断信息拼成一行，含所有级别的消息。</summary>
        private static string DescribeResult(IGPResult r)
        {
            if (r == null) return "result=null";
            var sb = new StringBuilder();
            sb.Append("IsFailed=").Append(r.IsFailed);

            if (r.ErrorMessages != null)
            {
                var errs = new List<string>();
                foreach (var m in r.ErrorMessages)
                    if (m != null && !string.IsNullOrWhiteSpace(m.Text))
                        errs.Add(m.Text.Replace("\n", " "));
                if (errs.Count > 0)
                    sb.Append(" | errors=[").Append(string.Join(" ／ ", errs)).Append("]");
            }

            // Messages 属性是否存在随版本而异，反射访问避免编译期依赖
            try
            {
                var prop = r.GetType().GetProperty("Messages");
                var list = prop?.GetValue(r) as System.Collections.IEnumerable;
                if (list != null)
                {
                    sb.Append(" | messages=[");
                    foreach (var m in list)
                    {
                        string t = m?.GetType().GetProperty("Text")?.GetValue(m)?.ToString();
                        if (!string.IsNullOrWhiteSpace(t))
                            sb.Append(t.Replace("\n", " ")).Append(" ／ ");
                    }
                    sb.Append("]");
                }
            }
            catch { }

            return sb.ToString();
        }

        public static async Task<ImportResult> ImportAsync(
            ModelManifest manifest,
            string manifestPath,
            string outputDir,
            string featureClassName,
            ProgressHandler progress)
        {
            var result = new ImportResult();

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
            result.IsLocalScene = map.DefaultViewingMode == MapViewingMode.SceneLocal;

            if (string.IsNullOrWhiteSpace(featureClassName))
                featureClassName = "Campus3D_Models";

            await QueuedTask.Run(() =>
            {
                try
                {
                    RunImport(manifest, manifestPath, outputDir, featureClassName, result, progress);
                }
                catch (Exception ex)
                {
                    result.Message = "导入过程中发生异常：" + ex.Message;
                }
            });

            if (string.IsNullOrEmpty(result.Message))
            {
                result.Success = result.ImportedCount > 0 && result.FailedCount == 0;
                if (result.ImportedCount == 0)
                    result.Message = "所有模型都导入失败。";
                else if (result.FailedCount > 0)
                    result.Message = $"导入结束：成功 {result.ImportedCount} 个，失败 {result.FailedCount} 个。";
                else
                    result.Message = $"导入完成：共 {result.ImportedCount} 个模型。";
            }

            return result;
        }

        private static void RunImport(
            ModelManifest manifest,
            string manifestPath,
            string outputDir,
            string fcName,
            ImportResult result,
            ProgressHandler progress)
        {
            StartLog(outputDir);

            string gdb = EnsureFileGeodatabase(outputDir);
            if (gdb == null)
            {
                result.Message = "无法创建输出文件地理数据库：" + outputDir;
                Log("创建 GDB 失败: " + outputDir);
                return;
            }

            string fcPath = Path.Combine(gdb, fcName);
            Log("GDB=" + gdb);
            Log("要素类=" + fcPath);
            Log("清除旧要素类: " + ExistsItem(fcPath));
            if (ExistsItem(fcPath)) RunTool(ToolDelete, fcPath);

            string baseDir = string.IsNullOrEmpty(manifestPath)
                ? Directory.GetCurrentDirectory()
                : Path.GetDirectoryName(Path.GetFullPath(manifestPath));

            var entries = manifest.Models.Where(m => m != null).ToList();
            int total = entries.Count;
            int ok = 0, fail = 0;
            var succeeded = new List<ModelEntry>();
            // 表是否已建好。不能用 ok==0 判断：ok 受校验结果影响，
            // 一旦校验误判就会重复 REPLACE_ALL，把前一个模型清掉。
            bool tableReady = false;

            for (int i = 0; i < total; i++)
            {
                var entry = entries[i];
                progress?.Invoke(i + 1, total, entry.DisplayText);

                string modelPath = ManifestValidator.ResolvePath(baseDir, entry.File);
                if (!File.Exists(modelPath))
                {
                    fail++;
                    result.Failures.Add($"{entry.DisplayText}：模型文件不存在");
                    continue;
                }

                // 已实测：REPLACE_ALL 每次都清空重建，只有首次该用它；
                // UPDATE_EXISTING_ADD_NEW 才是追加，且不需要表里有匹配要素。
                string updateMode = tableReady ? "UPDATE_EXISTING_ADD_NEW" : "REPLACE_ALL";

                // Import3DObjects 对坏文件可能「返回成功但没写进要素」，
                // 所以要靠要素数变化来判定，不能只看工具返回值。
                // -1 表示数量读不到，此时不做数量校验，只信工具返回值。
                long before = CountFeatures(fcPath);

                var args = Geoprocessing.MakeValueArray(new object[]
                {
                    modelPath,
                    fcPath,
                    updateMode,
                    string.Format(CultureInfo.InvariantCulture, "{0} {1}", entry.X, entry.Y),
                    entry.Z,
                    entry.Scale <= 0 ? 1.0 : entry.Scale,
                    entry.Rotation,
                    // 只传 7 个参数。第 8 个 y_is_up 传 null 会被序列化成空串，
                    // 导致工具解析失败却仍报成功（已踩）。省略即用工具默认值。
                });

                Log($"  参数: model={modelPath}");
                Log($"        fc={fcPath}  mode={updateMode}");
                Log($"        translate={entry.X},{entry.Y} z={entry.Z} " +
                    $"scale={(entry.Scale <= 0 ? 1.0 : entry.Scale)} rot={entry.Rotation}");
                Log($"        before={before}");

                var gp = Geoprocessing.ExecuteToolAsync(ToolImport, args, null, null, null,
                    GPExecuteToolFlags.None);
                gp.Wait();

                Log("        " + DescribeResult(gp.Result));

                if (gp.Result == null || gp.Result.IsFailed)
                {
                    fail++;
                    result.Failures.Add($"{entry.DisplayText}：{ExtractError(gp.Result)}");
                    Log("        → 判失败（工具报错）");
                    continue;
                }

                long after = CountFeatures(fcPath);
                Log("        after=" + after);
                // 只有两次数量都读得到时才比较，读不到就放行
                if (before >= 0 && after >= 0 && after <= before)
                {
                    fail++;
                    result.Failures.Add(
                        $"{entry.DisplayText}：工具未报错但要素数未增加" +
                        $"（导入前 {before}，导入后 {after}），模型文件可能已损坏");
                    Log("        → 判失败（要素数未增加）");
                    continue;
                }

                tableReady = true;
                succeeded.Add(entry);
                ok++;
                Log("        → 成功");
            }

            result.ImportedCount = ok;
            result.FailedCount = fail;

            if (ok > 0 && ExistsItem(fcPath))
            {
                result.OutputPath = fcPath;
                result.SpatialReferenceWkid = manifest.SpatialReferenceWkid;
                FixSpatialReference(fcPath, manifest.SpatialReferenceWkid);
                AddBusinessFields(fcPath);
                result.AttributedCount = WriteBusinessValues(fcPath, succeeded);
                AddLayerToScene(fcPath, fcName);
            }
        }

        /// <summary>
        /// 把要素类的坐标系标注改成清单声明的 WKID。
        ///
        /// Import3DObjects 无论怎么设置都输出 3857，而插入点数值是按清单
        /// （通常是 4547 之类的投影坐标）原样写入的。所以这里只改标注、
        /// 不动坐标，模型才会落到场景中的正确位置。
        /// </summary>
        private static void FixSpatialReference(string fcPath, int wkid)
        {
            if (wkid <= 0 || wkid == 3857) return;

            // 已经是目标坐标系就别再动，省一次写入
            try
            {
                using (var gdb = new Geodatabase(new FileGeodatabaseConnectionPath(new Uri(fcPath))))
                using (var fc = gdb.OpenDataset<FeatureClass>(Path.GetFileName(fcPath)))
                {
                    var sr = fc.GetDefinition().GetSpatialReference();
                    if (sr != null && sr.Wkid == wkid) return;
                }
            }
            catch
            {
                // 读不到就按需要修正处理
            }

            // 用 WKID 直接定义。DefineProjection 只改标注，不改坐标值。
            RunTool(ToolDefineSrs, fcPath, wkid.ToString(CultureInfo.InvariantCulture));
        }

        private static void AddBusinessFields(string fcPath)
        {
            RunTool(ToolAddField, fcPath, "C3D_ID", "TEXT", null, null, 64);
            RunTool(ToolAddField, fcPath, "C3D_NAME", "TEXT", null, null, 128);
            RunTool(ToolAddField, fcPath, "C3D_CAT", "TEXT", null, null, 32);
            RunTool(ToolAddField, fcPath, "C3D_CODE", "TEXT", null, null, 32);
            RunTool(ToolAddField, fcPath, "C3D_FLOORS", "LONG");
            RunTool(ToolAddField, fcPath, "C3D_HEIGHT", "DOUBLE");
        }

        /// <summary>
        /// 用 ESRI3DO_OX/OY 与清单坐标匹配，回填业务属性。
        /// 不靠 OBJECTID 猜顺序，因为导入失败的条目不会占 OID。
        ///
        /// 注意 1：Pro SDK 的 Field 集合是 IReadOnlyList&lt;Field&gt;，没有 FindField，
        ///         索引需要自己按名字查。
        ///
        /// 注意 2：3D 对象要素类有编辑会话限制。裸游标
        ///         （table.CreateUpdateCursor，以及 arcpy 的 UpdateCursor）
        ///         会报「不能在编辑会话之外更新此类中的对象」——已实测。
        ///         management.CalculateField 在 Pro 3.5 里也没有 where_clause
        ///         参数，无法按 OID 定位。
        ///         最终方案：用 Editing.EditOperation.Modify(table, oid, values)，
        ///         它自己开编辑会话，是 Pro 里改要素的正规方式。
        /// </summary>
        private static int WriteBusinessValues(string fcPath, List<ModelEntry> succeeded)
        {
            int count = 0;
            try
            {
                using (var geodatabase = new Geodatabase(new FileGeodatabaseConnectionPath(new Uri(fcPath))))
                using (var table = geodatabase.OpenDataset<Table>(Path.GetFileName(fcPath)))
                {
                    var fields = table.GetDefinition().GetFields();

                    int iOx = FieldIndex(fields, "ESRI3DO_OX");
                    int iOy = FieldIndex(fields, "ESRI3DO_OY");
                    int iOid = FieldIndex(fields, "OBJECTID");

                    if (iOx < 0 || iOy < 0 || iOid < 0) return 0;

                    // 按插入点坐标建立 OID → 清单条目的索引
                    var index = new Dictionary<long, ModelEntry>();
                    using (var cursor = table.Search(null, false))
                    {
                        while (cursor.MoveNext())
                        {
                            var row = cursor.Current;
                            double ox = ToDouble(row[iOx]);
                            double oy = ToDouble(row[iOy]);

                            var match = succeeded.FirstOrDefault(e =>
                                Math.Abs(e.X - ox) < 1e-3 && Math.Abs(e.Y - oy) < 1e-3);
                            if (match == null) continue;

                            index[Convert.ToInt64(row[iOid], CultureInfo.InvariantCulture)] = match;
                        }
                    }

                    if (index.Count == 0) return 0;

                    // 一批 EditOperation 写完，逐条按 OID 定位
                    var op = new ArcGIS.Desktop.Editing.EditOperation
                    {
                        Name = "回填校园三维业务属性",
                        ShowProgressor = false,
                        ShowModalMessageAfterFailure = false,
                    };

                    foreach (var kv in index)
                    {
                        var e = kv.Value;
                        var values = new Dictionary<string, object>
                        {
                            ["C3D_ID"] = e.Id ?? "",
                            ["C3D_NAME"] = e.Name ?? "",
                            ["C3D_CAT"] = e.Category.ToString(),
                            ["C3D_CODE"] = e.BuildingCode ?? "",
                            ["C3D_FLOORS"] = e.Floors,
                            ["C3D_HEIGHT"] = e.Height,
                        };
                        op.Modify(table, kv.Key, values);
                        count++;
                    }

                    if (!op.IsEmpty && !op.Execute())
                    {
                        // 整体提交失败就把计数归零，避免报告里虚报
                        count = 0;
                    }
                }
            }
            catch
            {
                // 属性回填属增强功能，失败不影响模型导入
                count = 0;
            }
            return count;
        }

        /// <summary>
        /// 取要素数。返回 -1 表示「读不到」（要素类不存在或还没建好），
        /// 调用方据此决定是否做数量校验。
        ///
        /// 不用 management.Exists + management.GetCount 是因为在 QueuedTask 里
        /// 这两个 geoprocessing 调用拿不到结果（Values 为空），会一律返回 0，
        /// 从而把导入成功误判为失败。走 Pro SDK 原生数据访问才可靠。
        /// </summary>
        private static long CountFeatures(string fcPath)
        {
            try
            {
                string gdbPath = Path.GetDirectoryName(fcPath);
                string name = Path.GetFileName(fcPath);
                if (string.IsNullOrEmpty(gdbPath) || string.IsNullOrEmpty(name)) return -1;
                if (!Directory.Exists(gdbPath)) return -1;

                using (var geodatabase = new Geodatabase(new FileGeodatabaseConnectionPath(new Uri(gdbPath))))
                {
                    try
                    {
                        using (var fc = geodatabase.OpenDataset<FeatureClass>(name))
                            return fc?.GetCount() ?? -1;
                    }
                    catch
                    {
                        // 3D 对象要素类有时只能按 Table 打开
                    }

                    try
                    {
                        using (var table = geodatabase.OpenDataset<Table>(name))
                            return table?.GetCount() ?? -1;
                    }
                    catch
                    {
                        return -1;
                    }
                }
            }
            catch
            {
                return -1;
            }
        }

        /// <summary>按字段名取下标，找不到返回 -1（不区分大小写）。</summary>
        private static int FieldIndex(IReadOnlyList<Field> fields, string name)
        {
            if (fields == null) return -1;
            for (int i = 0; i < fields.Count; i++)
            {
                if (string.Equals(fields[i].Name, name, StringComparison.OrdinalIgnoreCase))
                    return i;
            }
            return -1;
        }

        /// <summary>DBF/字段值为 DBNull 时返回 0，避免 Convert 抛异常。</summary>
        private static double ToDouble(object value)
        {
            if (value == null || value == DBNull.Value) return 0.0;
            return Convert.ToDouble(value, CultureInfo.InvariantCulture);
        }

        private static void AddLayerToScene(string fcPath, string displayName)
        {
            var map = MapView.Active?.Map;
            if (map == null) return;

            // 重复导入时要素类被删过重建，场景里的旧图层会指向失效数据源，
            // 先移除同名图层，避免叠出一堆红色感叹号图层。
            try
            {
                var stale = map.GetLayersAsFlattenedList()
                    .OfType<FeatureLayer>()
                    .Where(l => string.Equals(l.Name, displayName, StringComparison.Ordinal))
                    .ToList();
                foreach (var l in stale) map.RemoveLayer(l);
            }
            catch
            {
                // 清理失败不阻塞添加
            }

            var lcp = new LayerCreationParams(new Uri(fcPath)) { Name = displayName };
            LayerFactory.Instance.CreateLayer<FeatureLayer>(lcp, map);
        }

        public static string EnsureFileGeodatabase(string dirPath)
        {
            if (string.IsNullOrWhiteSpace(dirPath)) return null;

            string gdb = dirPath.EndsWith(".gdb", StringComparison.OrdinalIgnoreCase)
                ? dirPath
                : Path.Combine(dirPath, "Campus3D.gdb");

            if (Directory.Exists(gdb)) return gdb;

            string parent = Path.GetDirectoryName(Path.GetFullPath(gdb));
            string name = Path.GetFileName(gdb);
            if (string.IsNullOrEmpty(parent) || string.IsNullOrEmpty(name)) return null;

            if (!Directory.Exists(parent)) Directory.CreateDirectory(parent);

            var gp = Geoprocessing.ExecuteToolAsync(ToolCreateGdb,
                Geoprocessing.MakeValueArray(new object[] { parent, name }),
                null, null, null, GPExecuteToolFlags.None);
            gp.Wait();

            return Directory.Exists(gdb) ? gdb : null;
        }

        private static bool RunTool(string tool, params object[] args)
        {
            var gp = Geoprocessing.ExecuteToolAsync(tool,
                Geoprocessing.MakeValueArray(args), null, null, null, GPExecuteToolFlags.None);
            gp.Wait();
            return gp.Result != null && !gp.Result.IsFailed;
        }

        /// <summary>
        /// 要素类是否已存在。
        /// 同样绕开 management.Exists —— 它在 QueuedTask 里返回值不可靠，
        /// 会误判成「不存在」，进而跳过属性回填与图层加载。
        /// </summary>
        private static bool ExistsItem(string fcPath)
        {
            return CountFeatures(fcPath) >= 0;
        }

        private static string ExtractError(IGPResult r)
        {
            if (r?.ErrorMessages == null) return "未知错误";
            var list = new List<string>();
            foreach (var m in r.ErrorMessages)
            {
                if (m == null) continue;
                string t = m.Text;
                if (!string.IsNullOrWhiteSpace(t)) list.Add(t);
            }
            return list.Count > 0 ? string.Join(" ｜ ", list) : "未知错误";
        }
    }
}
