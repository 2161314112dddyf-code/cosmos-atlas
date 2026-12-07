# COSMOS ATLAS 实施状态

更新：2026-10-26。**全量真实数据闭环已完成并发布**，默认启动使用正式快照，不再使用开发样本。

| 阶段 | 结果 |
|---|---|
| 采集与来源 | 完整 FITS 1,194,949,440 字节，完整 SHA256 已验证；行星快照 6,451 条 |
| Bronze | 2,103,732 条 NED 记录、84 个源字段分批解析 |
| Spark Silver | 保留 2,103,732 条；重复、结构拒绝、同名冲突均为 0；类型 G 2,009,282 条 |
| Spark Gold | L0–L2 天区、分布、系统与发现聚合生成，独立查询核对通过 |
| 发布 | r-75ed3c9c51d84cde；59 个 Parquet 产物哈希复核后原子切换 |
| 可复现 | 全量清洗、聚合、校验再跑一次，Silver 分区及 Gold 共 23 组双向逐行比较完全相同，正式指针未变化 |
| 接口与页面 | 20 个接口、8 个页面连接正式数据；核心接口性能目标通过 |
| 爬虫 | 真实 HTML 抓取成功记录为 5 页、178 个字段；原页面、链接、哈希、请求日志与失败历史均保留 |
| 交付 | 实测报告、三尺寸截图、可离线展示的正式快照包；详细结果见验收报告 |

正式执行已结束：`reports/full-run-status.json` 为 succeeded，日志在 `reports/full-run-proxy.log`。全量曾因 DNS 失败中断，接入本地 Clash 代理后成功续传；完整原文件及当时的测速证据保留。当前没有需要等待的下载任务。

运行：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1`，打开 `http://127.0.0.1:8000/overview`。

旧开发样本位于 `.runtime/sample-data/`，只能显式 `-DevelopmentSample` 加载。它的截图和旧基准不能替代正式验收；最新常规页面截图对应正式数据。

Windows 采用真实 SparkListener JSONL 和有界 Arrow 分区写出，不依赖非官方 winutils。事件记录不能直接加载到 Spark History Server。方向球面不是三维物理距离模型；完整解析首轮峰值内存未全程捕获，已测完整 Spark 复跑和分批查询资源。

[全量验收报告](ACCEPTANCE_REPORT.md) · [五分钟演示](DEMO.md) · [爬虫与可视化说明](CRAWLER_AND_VISUALIZATION.md)
