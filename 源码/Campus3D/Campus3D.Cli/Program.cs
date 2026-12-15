using System;
using System.Collections.Generic;
using System.IO;
using Campus3D.Core;

namespace Campus3D.Cli
{
    /// <summary>
    /// 命令行质检工具，用于脱离 ArcGIS Pro 验证清单。
    /// 用法：
    ///   Campus3D.Cli check &lt;manifest.json&gt;
    ///   Campus3D.Cli fill  &lt;manifest.json&gt;   回填文件大小后写回
    /// 退出码：0 无错误，1 存在错误，2 用法或读取失败。
    /// </summary>
    internal static class Program
    {
        private static int Main(string[] args)
        {
            Console.OutputEncoding = System.Text.Encoding.UTF8;

            if (args.Length < 2)
            {
                Console.WriteLine("用法：");
                Console.WriteLine("  Campus3D.Cli check <manifest.json>   校验清单并输出报告");
                Console.WriteLine("  Campus3D.Cli fill  <manifest.json>   回填文件大小后写回");
                return 2;
            }

            string command = args[0].ToLowerInvariant();
            string path = args[1];

            var manifest = ManifestValidator.TryLoad(path, out string error);
            if (manifest == null)
            {
                Console.WriteLine("读取清单失败：" + error);
                return 2;
            }

            Console.WriteLine($"清单：{Path.GetFullPath(path)}");
            Console.WriteLine($"校园：{manifest.CampusName}　坐标系 WKID：{manifest.SpatialReferenceWkid}");
            Console.WriteLine();

            switch (command)
            {
                case "check":
                {
                    var report = ManifestValidator.Validate(manifest, path);
                    Console.WriteLine(report.BuildSummary());
                    return report.HasFatalErrors ? 1 : 0;
                }

                case "fill":
                {
                    string baseDir = Path.GetDirectoryName(Path.GetFullPath(path));
                    int filled = 0;
                    foreach (var entry in manifest.Models)
                    {
                        if (entry == null || string.IsNullOrWhiteSpace(entry.File)) continue;
                        string full = ManifestValidator.ResolvePath(baseDir, entry.File);
                        if (!File.Exists(full)) continue;
                        long len = new FileInfo(full).Length;
                        if (entry.FileSizeBytes != len)
                        {
                            entry.FileSizeBytes = len;
                            filled++;
                        }
                    }
                    ManifestValidator.Save(manifest, path);
                    Console.WriteLine($"已回填 {filled} 条记录的文件大小并写回清单。");
                    return 0;
                }

                default:
                    Console.WriteLine("未知命令：" + command);
                    return 2;
            }
        }
    }
}
