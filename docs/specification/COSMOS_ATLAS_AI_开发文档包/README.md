# COSMOS ATLAS AI 开发文档包

这是 NASA 星系与系外行星数据探索项目的开发规范包，不是已经实现的应用源码。

建议先阅读 COSMOS_ATLAS_AI_SPEC.md，再将整个目录交给编程工具，并粘贴 AI_START_PROMPT.md 的内容。机器可读接口以 API_CONTRACT.yaml 为准，运行参数起点见 PROJECT_CONFIG.example.yaml。

## 文件说明

| 文件 | 用途 |
|---|---|
| COSMOS_ATLAS_AI_SPEC.md | 完整项目设计、字段语义、工程步骤、界面要求和验收 |
| API_CONTRACT.yaml | 后端与前端共同遵循的 OpenAPI 接口契约 |
| AI_START_PROMPT.md | 可直接粘贴给 AI 编程工具的启动指令 |
| PROJECT_CONFIG.example.yaml | 数据源、处理预算、查询与界面参数示例 |
| assets/COSMOS_ATLAS_overview_concept.png | 视觉布局示意，不是运行截图或 NASA 分析结果 |
| sources/SOURCE_VERIFICATION.json | 官方 NED 文件头轻量核验证据，含版本与字段 |

## 当前完成状态

已完成项目设计、官方资料核对、NED 文件前缀与表头检查、界面概念图和开发契约。没有在本包中附带 1.2 GB 完整源数据，也没有声称已经运行完整爬虫、Spark 或前端。所有实际计数、耗时和测试结果由后续开发过程产生。

## 数据规模说明

本次核验的 NEDLVS_20260424.fits 文件头声明 2,103,732 条源表记录和 84 个字段，文件大小为 1,194,949,440 字节。它不是全宇宙总量，也不是清洗后的有效星系数。Current 下载入口可能更新，实施时必须重新核验。

## 版本

规范版本 1.0，日期 2026 年 10 月 26 日。以星系与系外行星为主题，首版为单机多核批处理与本地交互展示。
