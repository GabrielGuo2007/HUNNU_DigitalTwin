using System;
using System.Collections.Generic;
using System.Globalization;

namespace Campus3D.Core
{
    /// <summary>质检问题级别。</summary>
    public enum IssueSeverity
    {
        /// <summary>致命：模型无法导入。</summary>
        Error,
        /// <summary>警告：能导入但存在问题。</summary>
        Warning,
        /// <summary>提示：可优化项。</summary>
        Info
    }

    /// <summary>单条质检问题。</summary>
    public sealed class ValidationIssue
    {
        public IssueSeverity Severity { get; set; }
        public string EntryId { get; set; } = "";
        public string EntryName { get; set; } = "";
        public string Code { get; set; } = "";
        public string Message { get; set; } = "";

        public override string ToString()
        {
            string tag = Severity switch
            {
                IssueSeverity.Error => "错误",
                IssueSeverity.Warning => "警告",
                _ => "提示"
            };
            string who = string.IsNullOrEmpty(EntryName) ? EntryId : EntryName;
            return string.IsNullOrEmpty(who)
                ? $"[{tag}] {Message}"
                : $"[{tag}] {who}：{Message}";
        }
    }

    /// <summary>质检结果汇总。</summary>
    public sealed class ValidationReport
    {
        public List<ValidationIssue> Issues { get; set; } = new List<ValidationIssue>();
        public int TotalModels { get; set; }
        public int ValidModels { get; set; }
        public long TotalTriangles { get; set; }
        public long TotalBytes { get; set; }
        public DateTime CompletedAt { get; set; } = DateTime.Now;

        public int ErrorCount
        {
            get
            {
                int n = 0;
                foreach (var i in Issues) if (i.Severity == IssueSeverity.Error) n++;
                return n;
            }
        }

        public int WarningCount
        {
            get
            {
                int n = 0;
                foreach (var i in Issues) if (i.Severity == IssueSeverity.Warning) n++;
                return n;
            }
        }

        public bool HasFatalErrors => ErrorCount > 0;

        /// <summary>生成可直接贴进报告的中文摘要。</summary>
        public string BuildSummary()
        {
            var sb = new System.Text.StringBuilder();
            sb.AppendLine("校园三维模型清单质检报告");
            sb.AppendLine("================================");
            sb.AppendLine($"生成时间：{CompletedAt.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture)}");
            sb.AppendLine($"模型总数：{TotalModels}");
            sb.AppendLine($"通过校验：{ValidModels}");
            sb.AppendLine($"错误：{ErrorCount}　警告：{WarningCount}");
            sb.AppendLine($"三角面合计：{TotalTriangles:N0}");
            sb.AppendLine($"文件体积合计：{FormatBytes(TotalBytes)}");
            sb.AppendLine();

            if (Issues.Count == 0)
            {
                sb.AppendLine("未发现任何问题，清单可以直接导入。");
                return sb.ToString();
            }

            // 按级别排序：错误 → 警告 → 提示
            var ordered = new List<ValidationIssue>(Issues);
            ordered.Sort((a, b) => b.Severity.CompareTo(a.Severity));

            sb.AppendLine("明细");
            sb.AppendLine("--------------------------------");
            foreach (var issue in ordered)
            {
                sb.AppendLine(issue.ToString());
            }
            return sb.ToString();
        }

        public static string FormatBytes(long bytes)
        {
            if (bytes < 1024) return bytes + " B";
            double kb = bytes / 1024.0;
            if (kb < 1024) return kb.ToString("F1", CultureInfo.InvariantCulture) + " KB";
            double mb = kb / 1024.0;
            if (mb < 1024) return mb.ToString("F2", CultureInfo.InvariantCulture) + " MB";
            return (mb / 1024.0).ToString("F2", CultureInfo.InvariantCulture) + " GB";
        }
    }
}
