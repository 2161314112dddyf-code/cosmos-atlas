# COSMOS ATLAS 宇宙图谱项目设计与 AI 开发规范

版本 1.0 · 编制日期 2026 年 10 月 26 日 · 交付用途 大数据课程项目与 AI 编程

## 1 项目结论与执行方式

本项目建设一个基于 Python 数据采集与大数据分析的天文可视化平台。以 NASA/IPAC 的 NED Local Volume Sample 星系目录作为百万级主数据，以 NASA Exoplanet Archive 的系外行星目录作为第二条探索主线。用户能够浏览星系在天球上的分布、筛选距离与物理参数、比较行星属性，并查看一个恒星系统中已收录的行星。

项目名称为 COSMOS ATLAS，中文名为宇宙图谱。正式课程题目建议使用《基于 Python 与 Spark 的 NASA 星系和系外行星数据采集分析及可视化平台》。展示风格为深空蓝黑背景、清晰的紫青色数据图层、暖金色行星元素，重视布局和交互的一致性。

核心交付是可复现的数据工程闭环：官方来源发现与获取、原始数据留存、FITS 和表格解析、PySpark 清洗、Parquet 分层存储、DuckDB 查询、FastAPI 服务、React 可视化、质量与性能报告。必须实际运行 Spark 清洗与聚合作业，不能仅在依赖中安装 Spark。

本文件是待实现的开发规范。数据源核验与文件头检查已经进行，但项目代码、完整数据下载、有效数据行数和性能结果尚未生成。所有性能数字都是验收目标；效果图是设计示意，不能作为运行结果提交。

### 1.1 默认实施条件

按 1 至 3 人、约 6 周课程项目设计；时间安排是估计。建议开发环境为 Windows 的 WSL2 Ubuntu 或 Linux，16 GB 内存可先完成小规模流程，32 GB 更适合全量处理与前后端同时运行。预留 20 GB 磁盘用于原始文件、Parquet、临时文件与两代快照。GPU 不是数据处理前置条件。

主数据的百万级体量由星系目录承担。系外行星目录属于规模较小但字段丰富的数据，不能通过复制行星记录来凑“大数据”。项目采用分布式计算框架的单机运行模式；除非真的部署集群并保留证据，报告不得称已经完成多机分布式计算。

老师的原始评分表未在本次提供。本规范按照数据采集、处理、分析、可视化、复现与展示这些常见课程要求组织，不冒充已逐条匹配教师评分标准。

### 1.2 AI 的阅读顺序

先完整阅读本文件，再阅读 API_CONTRACT.yaml、PROJECT_CONFIG.example.yaml 和 AI_START_PROMPT.md。实现时以本文件的业务与科学口径为准，以 OpenAPI 文件的接口结构为准。若发现矛盾，先修正契约并记录决定，再编写代码。不能自行更换项目主题、数据来源或删去 Spark 流水线。

## 2 范围与优先级

### 2.1 必须回答的研究问题

1. 本次导入目录中的对象在天球上如何分布，选择不同天区与距离区间后有何变化。
2. 星系目录中的距离、红移、恒星质量和恒星形成率分别是什么分布；哪些分析受到缺失值和质量标记影响。
3. 不同发现方法收录的系外行星，在半径与轨道周期上呈现什么观测分布。
4. 某个宿主系统已经收录哪些行星，其已知参数有什么差异。
5. 原始文件如何经过清洗形成可查询的数据，列式存储与预聚合对查询耗时有何影响。

“目录中的收录分布”是研究对象。不能把观测样本直接解释为宇宙中天体的真实总体比例，也不能把记录稀少的天区直接解释为宇宙空洞。

### 2.2 交付分级

| 等级 | 功能范围 | 完成判断 |
|---|---|---|
| P0 必做 | NED-LVS 采集、FITS 分批解析、PySpark 清洗聚合、真实百万级处理、6 个页面、行星 TAP 采集、统一 API、离线快照、来源与质量报告 | 数据和图表可追溯，核心流程可重复运行 |
| P1 加分 | 明确距离语义的三维星系探索、精选 NASA 图像、参数化统计实验、较完善的自动重试与基准测试 | P0 完成后逐项加入 |
| P2 后续 | Kepler 或 TESS 光变曲线、周期搜索、更多波段目录、真正多节点 Spark | 不纳入首版承诺 |

首版不实现账户体系、社交功能、聊天机器人、宜居评分、天文物理仿真、真实即时轨道、对两百万个对象逐一爬取图片。每个扩展必须服务于已有分析问题。

## 3 数据来源与核验事实

### 3.1 数据源分工

| 数据源 | 获取形式 | 在项目中的作用 | 认证与范围 |
|---|---|---|---|
| NASA/IPAC NED-LVS | 官方 FITS 批量文件 | 星系方向、距离、红移、恒星质量与恒星形成率分析 | 本次文件下载入口无需登录；目录存在选择与覆盖限制 |
| NASA Exoplanet Archive pscomppars | TAP 查询，优先 VOTable，支持 CSV | 一行一颗已确认系外行星，构建行星参数图和系统成员表 | 公开 TAP 服务；实际行数每次同步获取 |
| NASA Image and Video Library | 搜索元数据与媒体清单 | 可选的少量对象插图 | 不作为核心统计数据，也不与 NED 批量图片服务混用 |

上述服务不共用一个万能 NASA API Key。首版的两个核心目录不要求用户先申请 api.nasa.gov 的 Key。[S1][S5][S12]

### 3.2 NED-LVS 本次实际核验

官方介绍将 NED-LVS 定义为距离范围至约 1000 Mpc 的两百多万对象样本。2026 年 4 月版本加入了角直径等字段。它是经整理的目录样本，并非整个宇宙的完整星系普查。[S1][S3]

2026 年 10 月 26 日通过未认证 HTTPS Range 请求读取了官方文件的前 65,536 字节，检查结果如下。这里只核验文件头与少量前缀记录，未下载全部数据，也未宣称完成全表质量验证。

| 核验项目 | 返回结果 |
|---|---|
| 官方文件入口 | https://ned.ipac.caltech.edu/NED::LVS/fits/Current/ |
| Content-Disposition 文件名 | NEDLVS_20260424.fits |
| 文件总字节数 | 1,194,949,440，约 1.195 GB，约 1.113 GiB |
| FITS 表头 NAXIS2 | 2,103,732 条源表记录 |
| FITS 表头 TFIELDS | 84 个字段 |
| 表头 VERSION | 2026-04-24 |
| 返回状态 | HTTP 206，支持本次 Range 请求 |
| 数据 DOI | 10.26132/NED8 |

这些数字是这次文件头核验结果，必须存入 sources/SOURCE_VERIFICATION.json。开发程序不能把它们作为永远不变的运行指标。Current 是可变入口，每次实际下载都必须读取文件头、记录获取时间并计算完整文件 SHA256。源表行数不等于清洗后的独立星系数。

核验时 NED 的介绍页面暂时返回不可用提示，而文件入口可读取。因此“HTML 页面链接发现”属于待实现能力，不得写成已经成功验证。首次实现采用官方 Current 入口作为明确的备用获取地址；介绍页恢复后再解析真实下载链接，禁止凭经验拼出未经验证的历史文件地址。

### 3.3 系外行星目录的选择

使用 pscomppars 作为首版主表：一行对应一颗行星，适合总体统计。ps 表可以为同一颗行星保留不同文献的多套参数，直接对 ps 执行 COUNT(*) 会把文献解数量误当成行星数量。pscomppars 的参数可能来自不同文献，也可能包含档案计算值，因此不能把一行所有参数当作经过统一拟合的精确物理模型。[S5][S6]

首版不向 pscomppars 查询 default_flag、rowupdate 或 releasedate 来构造增量同步；必须先查询 TAP_SCHEMA.columns 确认字段所在表。对规模较小的 pscomppars 采用完整快照替换，简单且可审计。ps 文献解展示可放入 P1，按选中对象查询。

## 4 Python 爬虫与数据获取设计

### 4.1 采集器的边界

采集模块由 HTTP 请求、来源发现、下载调度、响应校验、文件解析入口和任务记录组成，使用 httpx、标准库、BeautifulSoup 与 Astropy。官网已提供结构化下载时，优先使用官方文件和接口；不使用 Selenium 模拟浏览器下载表格，不绕过认证与访问限制。

本项目的爬虫工作必须实际体现为：发现或解析官方链接、流式下载、失败重试、断点恢复、去重下载、版本检测、内容校验和数据入湖。接口采集同样要保留请求参数、响应状态与来源。若教师明确要求 HTML 解析，可把介绍页的版本说明和下载链接解析列为单独采集任务，但不能牺牲官方结构化数据通路。

### 4.2 NED 下载状态机

任务状态依次为 queued、discovering、downloading、validating、parsing、transforming、aggregating、publishing、succeeded；任一阶段可进入 failed 或 cancelled。阶段进度只来源于真实字节数或已处理记录数，无法估算时显示不定进度。

NED 请求保持同一主机单线程，在收到响应后至少等待 1 秒再发下一次请求，不伪装为人工浏览器，不自动批量获取 NED 图片。官网自动访问指南还对持续很长时间的批量查询提出联系支持团队的要求；首版采用一次目录批量文件下载，避免逐对象查询。[S2]

完整下载流程如下。

1. 读取项目配置与已有 manifest，核对允许的 HTTPS 主机与入口。
2. 尝试读取介绍页并解析真实链接；页面维护时使用配置中的官方 Current 入口。保存发现方式，不把备用入口伪装为页面解析结果。
3. 流式写入临时 .part 文件，默认缓冲块 1 MiB。记录 Content-Length 或 Content-Range、Last-Modified、Content-Disposition 与可用的 ETag。
4. 断点续传使用 Range 与可用的 If-Range 验证器。只有返回 206 且 Content-Range 起点等于现有文件长度、文件身份未改变时才能追加。返回 200、身份变化或范围不一致时重新下载。没有可信验证器时重新下载，不冒险拼接两个版本。
5. 验证实际字节数、FITS 标识、HDU 结构、NAXIS2、列名与列单位；存在 FITS CHECKSUM 或 DATASUM 时验证。SHA256 是本地身份与重复检测依据，不冒充官方校验和。
6. 完整成功后原子重命名，原始文件只读留存。被截断的文件不能进入解析阶段。
7. 相同完整 SHA256 且解析配置相同时复用结果；远端入口内容变化则新建快照。禁止每次启动应用就重下约 1.2 GB 文件。

网络超时、429 和可重试的 5xx 最多重试 5 次，按 2、4、8、16、32 秒加随机抖动退避；优先尊重 Retry-After。明确的 4xx、FITS 结构错误、缺少必需列不无限重试。失败保留上一次发布快照。

### 4.3 系外行星 TAP 获取

服务根地址为 https://exoplanetarchive.ipac.caltech.edu/TAP ，同步查询入口为 /sync。使用参数编码器传递 query、format 等参数，不能手工拼接未转义的对象名称。TAP 支持表结构查询与结构化返回。[S7]

同步步骤为读取表结构、执行 COUNT 查询、下载显式列集合、校验返回状态与行数、再次 COUNT、发布新快照。优先用 PyVO 和 VOTable 检查 QUERY_STATUS，识别 OVERFLOW；若使用 CSV，必须校验解析行数、列集合、主键唯一性与查询前后 COUNT。COUNT 相等只证明基本一致性，不代表获得了数据库事务快照；保存抓取起止时间和这个限制。

示例查询如下，实际列必须先与 TAP_SCHEMA 校验。

```sql
SELECT column_name, datatype, unit
FROM TAP_SCHEMA.columns
WHERE table_name = 'pscomppars'

SELECT COUNT(*) AS n FROM pscomppars

SELECT pl_name, hostname, discoverymethod, disc_year,
       pl_orbper, pl_rade, pl_bmasse, pl_bmassprov,
       pl_orbsmax, pl_orbeccen, pl_eqt, sy_dist, ra, dec
FROM pscomppars
ORDER BY pl_name
```

正式列集合还需加入本规范要求的上下误差、limit 标志和来源字段。发布硬门槛为 count_before=decoded_raw_rows=count_after，且无 OVERFLOW 或 ERROR、pl_name 非空并在完整响应中唯一。源站更新或截断导致不一致时有限重试，旧快照继续可用。

若服务返回截断或超时，读取服务能力，确认支持后再使用异步 TAP；否则按发现年份等互斥分组获取，并单独处理空年份。分组总行数和全局唯一性仍要校验。不得假定 ADQL 支持 OFFSET，也不能只下载前 1000 行后称全量。

### 4.4 图像增强

图片仅作为 P1。通过 NASA Image and Video Library 搜索并筛选 10 至 30 个有明确对象关系的媒体条目，保留 nasa_id、原始说明、来源地址和署名。图片与天体对象的关联须经过名称和描述核对，不能把同名搜索的第一张图自动当作该对象照片。

艺术想象图标注“艺术示意”，没有图像的对象使用简单符号。不能对所有 NED 对象逐一抓取图片，也不能假定所有 NASA 相关图片都无版权限制。离线演示不依赖这些图片。[S12]

## 5 总体架构与技术选型

| 层次 | 技术 | 明确职责 |
|---|---|---|
| 采集与解码 | Python、httpx、BeautifulSoup、Astropy、PyArrow、PyVO | 获取数据、分批解码、保留来源与任务证据 |
| 批处理 | PySpark DataFrame 与 Spark SQL | 类型规范化、质量检查、去重、派生字段、分组聚合 |
| 数据存储 | 原始 FITS 和 VOTable、Parquet、JSON manifest | 原始证据、分析数据、不可变版本与发布清单 |
| 在线查询 | DuckDB | 对已发布 Parquet 执行投影、过滤和聚合查询 |
| 后端 | FastAPI、Pydantic、Uvicorn | 参数校验、查询服务、分页、任务与质量报告 |
| 任务元数据 | SQLite | 单写者更新任务状态；不存百万条科学记录 |
| 前端 | React、TypeScript、Vite、ECharts、SVG、CSS | 6 页界面、天球聚合图、图表联动、轨道示意 |
| 验证与交付 | pytest、Playwright、Docker Compose 或 WSL2 启动脚本 | 语义测试、关键交互、复现实验与离线展示 |

参考兼容基线为 Python 3.11、Java 17 与 PySpark 4.1.1；Spark 官方说明支持本地模式、Java 17 和 Python 3.10 以上。[S8] 开发首阶段必须安装并跑通最小作业，然后锁定所有依赖版本。Astropy、PyArrow、DuckDB 与前端库的精确版本在兼容测试后写入锁文件，不使用 latest 镜像作为复现依据。

Spark 在独立批处理进程中运行，建议初始 local[4]，根据内存调整。API 不在请求内启动 Spark，不把全表 collect 到 driver。DuckDB 读取已发布的不可变 Parquet 文件；每个请求使用独立连接或明确隔离的连接池。不要让采集器和 API 共同写一个 DuckDB 数据库文件。

数据流为官方来源到 Raw 原始文件，再到 Bronze 解码表、Silver 规范表、Gold 聚合表，最后由只读 API 提供给前端。任务与 manifest 旁路记录每次处理；前端只能消费已发布快照。

## 6 数据分层与版本发布

### 6.1 各层产物

| 层 | 产物 | 规则 |
|---|---|---|
| Raw | 原始 FITS、VOTable 或 CSV，HTTP 元数据，来源页面快照 | 不修改，不以清洗结果覆盖原文件 |
| Bronze | 分批解析后的 Parquet，源字段与行级血缘 | 不做科学推断；保留空值与原始标志 |
| Silver | 统一字段类型的 galaxies 与 planets，质量状态 | 仅修复明确的编码与类型问题，不凭空补值 |
| Gold | 天区聚合、直方图、统计量、系统索引、质量摘要 | 每份产物记录过滤条件、单位和版本 |
| Quarantine | 无法使用的结构行、主键冲突及理由 | 保留源位置；不能静默丢弃 |

每条 Bronze 记录保留 source_file_sha256、source_row_index、source_snapshot_id、ingested_at。FITS 的 source_row_index 从 0 开始；CSV 或 VOTable 的索引按解析后的逻辑记录计数。不能使用 Spark 的不稳定分区序号冒充源行号。

### 6.2 原子发布

两个数据源分别维护不可变 snapshot_id。一个应用 release_id 引用确定的 galaxy_snapshot_id、planet_snapshot_id、Gold 路径、配置哈希和代码提交号。两者抓取时间可以不同，界面分别展示；不假装同一时刻观测。

处理先写入新的版本目录，完成行数核对、主键检查、聚合核对后，使用同一文件系统内的 os.replace 原子替换 active_release.json。读请求在开始时解析一次 release_id，并在整个请求内固定它。禁止直接 glob 扫描包含多代快照的目录。

更新 NED-LVS 或 pscomppars 时进行源级全量快照替换，不能追加新旧目录后把计数翻倍。首次实现允许完整重建 Gold，以减少增量失效错误。检查远端更新可每周运行或手动触发；它们是目录快照，不应包装成秒级实时宇宙监控。

### 6.3 存储布局

```text
data/raw/ned_lvs/<source_snapshot_id>/catalog.fits
data/raw/exoplanets/<source_snapshot_id>/pscomppars.vot
data/bronze/<dataset>/<source_snapshot_id>/part-*.parquet
data/silver/galaxies/<snapshot_id>/ra_sector=<0..11>/part-*.parquet
data/silver/planets/<snapshot_id>/part-*.parquet
data/gold/<release_id>/<table_name>/part-*.parquet
data/quarantine/<dataset>/<snapshot_id>/part-*.parquet
data/manifests/<release_id>.json
data/active_release.json
data/jobs.sqlite
reports/quality/<release_id>.json
reports/benchmarks/<run_id>.json
```

星系表可按每 30 度赤经形成 12 个 ra_sector 分区，并在分区内部按 ra 排序；不要按对象名分区产生上百万小目录。首次运行实测文件大小，控制分区内文件数，避免大量不足 1 MB 的小文件。日期用于快照版本，不把静态星系目录伪造成每天的观测时序。

## 7 数据字段与科学口径

### 7.1 星系规范表

Raw 与 Bronze 保留原始 84 个字段及 FITS 列元数据；Silver 首版至少保留下表字段。不能把 NED 字段名一律转小写后丢失原始映射。

| 源字段 | 规范字段 | 类型和单位 | 使用要求 |
|---|---|---|---|
| objname | object_name | string | 去除末尾空格与 NUL；保留原名 |
| ra、dec | ra_deg、dec_deg | float64，度 | RA 在 0 至 360，Dec 在负 90 至 90；采用来源赤道坐标说明 |
| objtype | object_type | string | 目录对象类型；G 不代表旋涡或椭圆形态 |
| z、z_unc | redshift、redshift_error | float64，无量纲 | 负红移不自动判无效 |
| z_tech | redshift_technique | string | 保留 SPEC 等原始枚举 |
| z_qual | redshift_unreliable | nullable bool | True 表示不可靠 |
| z_qual_flag | redshift_flag_updated | nullable bool | 表示标志是否更新，不能当质量结论 |
| DistMpc、DistMpc_unc | distance_mpc、distance_error_mpc | float64，Mpc | 目录选择的光度距离口径；非共动坐标半径 |
| DistMpc_method | distance_method | string | 保留 Redshift、zIndependent 等来源方法 |
| ziDist、ziDist_unc | independent_distance_mpc、independent_distance_error_mpc | float64，Mpc | 独立测距字段，保留而不混淆定义 |
| Mstar、Mstar_unc | stellar_mass_msun、stellar_mass_error_msun | float64，太阳质量 | 是恒星质量，不是含暗物质的总质量 |
| SFR_hybrid、SFR_hybrid_unc | sfr_hybrid_msun_per_yr、sfr_hybrid_error | float64，太阳质量每年 | 不与 W4 估计无说明混成一列 |
| SFR_W4、SFR_W4_unc | sfr_w4_msun_per_yr、sfr_w4_error | float64，太阳质量每年 | 独立保留估计方法 |
| ET_flag | sfr_caution_flag | nullable bool | 标记早型对象相关的 SFR 使用限制 |
| Diam、Diam_qual | angular_diameter_arcsec、diameter_quality_flag | float64 与 bool | P1 才用于分析，保留来源和波段 |
| z_refcode | redshift_reference | string | 保留文献来源 |

字段单位与含义依据官方目录说明、论文表格及本次 FITS 头核验。[S1][S3] 本次 20260424 文件中实际列名是 ET_flag，介绍页部分说明使用 SFR_flag。解析器必须建立显式版本映射，保存原始列名；两列同时存在且不一致时阻止发布，不能默默任选一个。

object_id=SHA256("ned:object:"+清理后的 object_name)。它是本项目的对象定位键，不宣称是跨所有 NED 版本永不变化的官方标识。名称变更通过版本差异报告呈现。

### 7.2 系外行星规范表

| 源字段 | 规范含义 | 单位和约束 |
|---|---|---|
| pl_name | 行星名与目录唯一键 | string，保留原名 |
| hostname | 宿主系统名 | nullable string，不把空值替换为同一个虚构恒星 |
| discoverymethod、disc_year | 发现方法、发现年份 | 发现年份不是形成时间 |
| pl_rade | 行星半径 | 地球半径；仅正值进入对数图 |
| pl_bmasse、pl_bmassprov | 最佳质量估计及来源类别 | 地球质量；保留真质量或 Msin i 等区别 |
| pl_orbper | 轨道周期 | 天 |
| pl_orbsmax | 轨道尺度，通常为半长轴 | AU；部分方法可能提供投影间距，保留来源定义 |
| pl_orbeccen | 轨道偏心率 | 无量纲，缺失不得填 0 |
| pl_eqt | 平衡温度估计 | K；不是已测地表温度 |
| sy_dist | 系统距离 | pc；不得与星系 Mpc 无单位混用 |
| ra、dec | 天球方向 | 度；不是行星在轨道上的即时位置 |
| sy_pnum、sy_snum | 目录提供的系统成员数量 | 可用于对照，不能直接跨行求和 |
| st_teff、st_rad、st_mass | 宿主参数 | K、太阳半径、太阳质量；保留来源 |
| pl_controv_flag | 确认状态存在文献争议标志 | 原始标志保留 |

对用于图表的 pl_rade、pl_bmasse、pl_orbper、pl_orbsmax、pl_orbeccen、pl_eqt 和 sy_dist，采集其实际存在的 err1、err2、lim 等伴随字段；不存在时在 schema 能力表中注明。采集 pl_rade_reflink、pl_bmasse_reflink 等确实存在的来源列。不能盲目假定所有参数都拥有完全相同后缀的字段。[S5]

上限、下限和普通测量在前端与分析中分开。对 *lim 的正负含义按官方列定义建立映射，遇到未知值保留为 unknown。默认相关性分析只纳入 limit=0 的有效测量；limit 缺失按 unknown 排除，数量单独报告。

pl_bmasse 可能包含 Msin i，不能统一展示成精确真质量。pscomppars 可能按质量半径关系计算缺失参数，因此质量与半径相关图默认排除来源为 Calculated Value 的参数；否则会把档案预先假定的关系展示成项目新发现的规律。[S6]

宿主数量使用非空 hostname 的 DISTINCT 计数，空宿主单列。系统已收录成员数从当前行星表分组计数，不 SUM(sy_pnum)。同一个 hostname 的恒星参数可能来自不同文献；首版详情保留每颗行星关联的来源，不能平均或任意 FIRST 后拼成虚构恒星。planet_id=SHA256("nea:planet:"+原始 pl_name)，非空宿主的 system_id=SHA256("nea:host:"+原始 hostname)。仅清理明确的传输填充，不删除名称标点或改变大小写；空宿主的 system_id=null。系统索引按档案 hostname 分组，不承诺识别全部多恒星物理系统的统一关系。

## 8 清洗与质量控制

### 8.1 FITS 的分批处理

通过 Astropy 打开本地完整文件，启用适合该文件的内存映射。按每批 50,000 行读取所需数据，逐批转换为 PyArrow 并写 Bronze Parquet，避免整张表先 to_pandas。FITS 可能涉及大端数值、固定长度字节串、NaN 和空值标记，必须验证转换后的值与源记录一致。内存映射不保证所有列转换零拷贝，因此仍须按批处理并测量峰值内存。[S9]

识别 FITS 的 TNULL、masked 值与非有限浮点数，转换为规范空值并保留质量原因。不用全表“空值填 0”。名称清理要处理 ASCII NUL 填充；不能只 strip 普通空格。本次前缀记录已出现负红移、距离为 0、质量与 SFR 缺失，它们是测试设计依据，不是全表缺失率估计。

### 8.2 去重与冲突

先去除完全相同的规范科学记录，完整保留被合并记录的血缘。去重指纹不包含文件路径、抓取时间和源行号；不能先把坐标四舍五入后生成指纹。

完全相同记录去重后，若同一 object_name 或 pl_name 仍对应不同科学参数行，记为主键冲突并隔离，阻止该源快照发布，要求检查源表粒度或解析器。不能用“保留最后一条”掩盖问题。同坐标不代表同一天体，不按 RA 与 Dec 合并相邻对象。

### 8.3 记录质量与分析资格分开

结构性错误包括记录无法解析和空对象主键；它们进入 Quarantine，使用有优先级的 primary_reason 保证每条记录在行数核算中只计一次。文件整体损坏或必需列缺失属于文件级失败。对象存在但坐标缺失、无法解析或越界时仍保留目录记录，设置 sky_eligible=false 并记录问题；特别不能因此把一颗已确认行星从目录总数中删除。

科学参数缺失或不适合某张图并不意味着整条对象记录应该删除。为 Silver 记录计算以下资格：sky_eligible、distance_eligible、redshift_eligible、mass_sfr_eligible、planet_radius_period_eligible。每张图返回匹配总数、可绘制数和各排除原因。

- 负红移保留，不能统一视为采集错误。
- distance_mpc 为 0 或负值时保留原值及标记，不进入正距离直方图、对数图或三维径向显示。
- redshift_unreliable=True 的记录不进入默认红移分析；其有效天球方向仍可展示。
- 当 distance_method=Redshift 且 redshift_unreliable 为 True 或 unknown 时，默认排除距离图、三维径向图和依赖该距离的质量与 SFR 分析。若为 zIndependent 且距离有效，不仅因红移质量不可靠而否定独立测距。未知距离方法默认不进入可靠距离子集。
- 质量与 SFR 的对数分析要求各自为正、有效且通过所选质量规则。
- ET_flag=True 的对象在默认 SFR 关系分析中排除，并提供显式“包含需谨慎对象”开关。
- 所有 nullable 质量标志的 null 都是 unknown，不能自动转成 False；默认可靠 SFR 子集要求 sfr_caution_flag=False。开启谨慎模式后仍保留三态标签及排除计数。
- 不用 IQR 或均值阈值直接删除天体极端值。极端对象可能有科学意义，应标记后检查来源。

行数守恒公式为：输入解析记录数 = 结构拒绝数 + 完全重复移除数 + 主键冲突隔离数 + Silver 保留记录数。各阶段按顺序作用，类别互斥。图表资格排除数不再从 Silver 总数中重复扣除。文件级解析失败单独记任务失败，不能伪造可解析记录数。

### 8.4 行星散点的确定性资格

radius_origin 与 mass_origin 根据对应 reflink 的可验证文献链接和文本分类为 literature、calculated、unknown；不能根据有无误差猜测来源。质量来源类别从 pl_bmassprov 显式映射，未知值保留 unknown。

```text
planet_radius_period_eligible =
  pl_rade > 0 AND pl_orbper > 0
  AND pl_radelim = 0 AND pl_orbperlim = 0
  AND radius_origin = literature

planet_mass_radius_eligible =
  pl_rade > 0 AND pl_bmasse > 0
  AND pl_radelim = 0 AND pl_bmasselim = 0
  AND radius_origin = literature AND mass_origin = literature
  AND mass_provenance = true_mass
```

null limit 不等于 0，unknown origin 不等于 literature。首版采用上述默认资格；Calculated Value、Msin i 与来源未知记录保留在目录和详情中，并在图表排除摘要显示。任何放宽筛选的 P1 开关都必须改变 applied_filters 和图例。

## 9 大数据计算与分析算法

### 9.1 真正由 Spark 完成的作业

使用显式 Schema 读取 Bronze，完成类型规范化、质量标记、指纹去重、主键冲突检查、派生字段、分区写入与 Gold 聚合。至少包含 groupBy 聚合、条件表达式、多字段质量统计、分组分位数或窗口排名等可说明的数据处理操作。

Spark 会话固定 UTC；保留代码版本、配置、输入文件哈希、Spark 事件日志和阶段耗时。禁止通过 collect 或 toPandas 把百万行转回驱动进程后完成全部处理。小规模参考实现可用纯 Python 或 pandas，作为独立核对工具。

### 9.2 等立体角天区网格

采用 RA 等宽与 sin(Dec) 等宽的确定性分桶，避免普通 RA-Dec 方格在高赤纬处面积变小却被当作相同密度。首版不引入 H3、地理底图或地球行政边界。

| 层级 | RA 桶数 | sin Dec 桶数 | 全天天区数 |
|---|---:|---:|---:|
| L0 | 72 | 36 | 2,592 |
| L1 | 144 | 72 | 10,368 |
| L2 | 288 | 144 | 41,472 |

实现公式如下。

```text
ra_bin = floor(ra_deg / 360 * n_ra)
u = sin(dec_deg * pi / 180)
dec_bin = floor((u + 1) / 2 * n_dec)
ra_bin = clamp(ra_bin, 0, n_ra - 1)
dec_bin = clamp(dec_bin, 0, n_dec - 1)
solid_angle_sr = 4 * pi / (n_ra * n_dec)
solid_angle_deg2 = solid_angle_sr * (180 / pi)^2
catalog_density_deg2 = object_count / solid_angle_deg2
```

ra=360 规范到 0，并记录边界规范化；超出合法范围的值不能任意取模“修复”。Dec=90 必须归入最后一桶。Sky API 返回格子边界或足够重建边界的桶索引与层级元数据。

颜色可表达每格对象数，或该目录每平方度收录数。后者仍不是宇宙三维物理密度，也不校正目录观测选择效应。默认天球图使用 RA 与 sin(Dec) 的等面积矩形投影，纵轴显示对应赤纬刻度；RA 从右向左增加，全站保持一致。

### 9.3 预聚合与动态筛选

Gold 保存默认对象类型与质量规则下的 L0 至 L2 天区计数、距离分箱、红移分箱、质量和 SFR 摘要。Gold 元数据必须记录生成条件。只有请求筛选与预聚合维度完全兼容时才能命中 Gold。

用户设置任意距离阈值、质量范围或组合条件时，DuckDB 从 Silver 精确过滤后聚合，不能把预聚合桶中心当作对象位置做“精确过滤”。响应 meta 标明 query_engine 为 gold 或 silver。DuckDB 支持 Parquet 列选择和过滤下推，实际收益通过本项目基准测试证明。[S10]

任意天区的精确匹配总数按对象坐标计算；边缘聚合单元只统计筛选范围内的对象，同时标记 clipped。首版 clipped 单元只显示记录数，density_deg2=null，不能把局部计数除以完整格面积冒充局部密度。一次天球请求最多返回 5,000 个聚合格，超限自动降到更粗层级。原始点超过 20,000 时返回聚合视图或明确的预算错误，禁止静默截断。

### 9.4 受控抽样

统计量和 KPI 必须由全量筛选结果计算。二维局部点图可在预算内返回全部点；若提供采样模式，必须展示 sample_size、population_count、method 和 seed。

P1 三维点云采用 object_id 与固定种子产生的稳定哈希排序，按天区和距离层分层分配样本，记录各层总体数与样本数。样本图默认最多 20,000 点；不能使用文件前 N 行作为代表性样本，不能用采样点数替代全量星系数。

### 9.5 首版分析图

| 图表 | 输入与统计 | 必须解释的限制 |
|---|---|---|
| 天球分布 | RA 与 Dec，按等立体角格计数 | 目录收录与观测覆盖影响分布 |
| 距离直方图 | distance_mpc，20 或 40 或 80 桶 | 只展示正有效距离；标明光度距离口径 |
| 红移分布 | redshift，通过质量筛选 | 红移不是无条件等价的实际距离 |
| 恒星质量与形成率 | log10 Mstar 与 log10 SFR_hybrid，二维分箱 | 明确质量是恒星质量；筛选 ET 标志与缺失值 |
| 行星半径与周期 | 正有效 pl_rade 与 pl_orbper，对数坐标 | 排除限值与未知状态，显示可绘制数量 |
| 发现方法与年份 | discoverymethod 与 disc_year 分组 | 反映发现历史与方法选择，不是行星形成史 |
| 字段质量 | 有效、缺失、限值、异常计数 | 计数可重叠时明确，不与互斥行数守恒混淆 |

相关系数或聚类是 P1。若实现，至少返回有效样本量、筛选条件、计算方法，排除档案计算值造成的循环关系，不把相关性写成因果结论。

## 10 API 契约

完整机器可读定义见 API_CONTRACT.yaml。首版只提供只读 HTTP API，采集、重建、发布通过本地 CLI 执行。这样无需为课程演示增加管理员认证与远程任务执行面。

| 方法与路径 | 作用 |
|---|---|
| GET /api/v1/health | 服务与数据就绪状态 |
| GET /api/v1/catalogs | 当前 release、数据源快照、覆盖与字段能力 |
| GET /api/v1/overview | 两个目录分别计数与概览 |
| GET /api/v1/galaxies/sky | 有预算的天球格或点 |
| GET /api/v1/galaxies | 星系对象列表，服务端分页 |
| GET /api/v1/galaxies/{object_id} | 规范参数、质量与血缘 |
| GET /api/v1/galaxies/distributions | 距离或红移直方图 |
| GET /api/v1/planets | 行星列表与搜索 |
| GET /api/v1/planets/scatter | 半径与周期或质量与半径图 |
| GET /api/v1/planets/discoveries | 发现年份与方法聚合 |
| GET /api/v1/planets/{planet_id} | 行星详情及参数来源 |
| GET /api/v1/systems/{system_id} | 系统成员与示意布局所需参数 |
| GET /api/v1/lab/histogram | 字段白名单内的分布实验 |
| GET /api/v1/lab/mass-sfr | 星系质量与形成率二维分箱 |
| GET /api/v1/pipeline/jobs | 真实任务记录 |
| GET /api/v1/quality | 当前版本质量报告 |
| GET /api/v1/benchmarks | 已运行的性能测试结果 |

### 10.1 通用规则

分析请求必须传 release_id，前端先由 catalogs 取得当前版本。响应统一为 data 与 meta；meta 至少包含 release_id、query_hash、applied_filters、matched_count、returned_count、query_engine、elapsed_ms 和 sampling。未采样时 sampling 为 null。

同一页面的多个图表必须绑定同一 release_id 和规范化过滤条件；收到版本更新提示后由用户刷新整页数据，不能让一张图悄悄读取新版本。旧版本不存在时返回 409 VERSION_UNAVAILABLE，不能用其他版本替代后保持旧标签。

列表 page_size 默认 50，最大 200；page 最大 500，超限提示缩小筛选。超大导出在 CLI 离线执行，不在浏览器接口内运行长时间全量下载。表格按 object_id 或 planet_id 稳定排序。

RA 范围使用 ra_min 与 ra_max，0 到 360 表示全天；ra_min 大于 ra_max 表示跨越 0 度，例如 350 到 10。除了 0 到 360 的全天表达，起止相同视为非法。Dec 范围使用 dec_min、dec_max。坐标顺序不能借用地理经纬度约定。

距离和数值区间采用明确的闭区间筛选，直方图桶为左闭右开，最后一个桶包含上边界。空值不落入数值区间。仅查询白名单字段，SQL 参数值使用参数绑定，排序列从枚举映射，禁止接收前端传来的 SQL。

### 10.2 错误与空结果

有效查询但无记录返回 200、空 data 和 matched_count=0。尚未发布数据返回 503 DATA_NOT_READY；参数非法返回 422 INVALID_FILTER；请求超过预算返回 422 QUERY_BUDGET_EXCEEDED，并附建议；对象不存在返回 404。服务异常返回 request_id，详细堆栈保留在本地日志。

API 不直接代理任意外部 URL。来源链接只返回经过校验的公开地址；不要返回原始磁盘路径。日志不包含密钥、会话或可执行 HTML。文献 reflink 作为待解析数据处理，前端采用白名单安全链接与纯文本，不直接 dangerouslySetInnerHTML。

## 11 前端页面与交互

### 11.1 视觉基础

设计基准为 1440×900，兼顾 1920×1080。侧栏 216 px，顶栏 64 px，页面边距 24 px，12 列网格，间距 20 px，卡片圆角 12 px，内部留白 20 至 24 px。中文正文 14 至 16 px，图表文字不小于 12 px，指标约 32 px。

| 用途 | 色值 |
|---|---|
| 页面背景 | #070B16 |
| 卡片与次面板 | #10182A 与 #15213A |
| 分隔线 | #26344E |
| 主文字与次文字 | #E8EEF9 与 #A3B2CA |
| 操作与选中 | #74C9F5 |
| 星系连续色带 | #263561 到 #4F5FA7 到 #8A8FD3 到 #D5D9F3 |
| 行星高亮 | #F2BF77 |
| 成功与错误 | #71C5AE 与 #EA7C8E |

数字使用 tabular-nums。用光度渐变表达数量，但图例注明这不是星系真实发光颜色。装饰星光只能出现在导航或标题背景，不能混入数据绘图区。不要使用滚动数字假装实时变化，不把整页做成持续旋转的宇宙动画。

附带 assets/COSMOS_ATLAS_overview_concept.png 为布局和色彩示意，所有图形不代表 NASA 实测结果。其中椭圆天球投影是可选视觉方案，P0 按第 9 章实现等面积矩形天球图，P1 可在保持同一聚合与筛选口径的条件下增加 Mollweide 投影。

### 11.2 六个页面

| 路由 | 页面 | 必需内容 |
|---|---|---|
| /overview | 宇宙总览 | 分开标注的目录指标、天球预览、行星预览、最近处理任务 |
| /galaxies | 星系天球 | 天区与距离筛选、等立体角图、分布图、分页表、对象详情 |
| /planets | 行星与恒星系统 | 参数散点、发现方式筛选、成员表、SVG 轨道示意 |
| /lab | 数据实验室 | 分箱实验、质量与 SFR 图、缺失分析、性能结果入口 |
| /pipeline | 数据流水线 | 来源、任务状态、真实字节与行数、层级产物、质量核对 |
| /methods | 方法与来源 | 字段与单位、选择偏差、统计规则、引用、复现步骤 |

总览四个指标分别为 NED 源表记录数、符合当前默认规则的星系数、目录行星数、非空宿主系统数。不能把两个目录加成一个没有科学意义的“宇宙天体总量”。源表记录数取实际 manifest，星系子集默认 object_type=G，界面明确这一过滤条件。

星系页左侧 280 px 筛选栏，中间主图，右侧 360 px 可关闭详情抽屉。图旁显示筛选对象数与绘制格数。用户拖动或缩放只改变天球局部请求；点击“以当前天区筛选”后，才改变其他图表的全局过滤条件。

行星页默认横轴为轨道周期，纵轴为地球半径，均为对数轴；颜色表示发现方法。点击一点同步高亮对应行星、打开参数抽屉与系统成员表。行星参数缺失时仍保留在目录总数中，图旁说明可绘制数量。

### 11.3 轨道图必须是可解释的示意

采用 SVG 绘制，不引入重型物理引擎。优先按半长轴排序；半长轴缺失时按已知周期排序，并注明。没有这两项时列在“轨道参数未提供”区域。轨道间距与图标大小按可读性布局，始终标注“不代表当前相位，大小与轨道间距未按同一真实比例”。

缺少偏心率不填 0；有偏心率但缺少方向或相位数据，也不声称绘制精确轨道。多恒星系统默认展示成员关系与参数表，不强行画成所有行星绕单恒星运行。没有宿主的对象不生成虚构宿主。首版不自动播放行星运动，不自动推断宜居性。

### 11.4 联动与状态

星系与行星筛选状态分别写入 URL，使用规范化查询键。筛选更新约 300 ms 防抖，取消过期请求；禁止旧请求较晚返回后覆盖新筛选。图表刷选结束后才提交计算，避免鼠标每移动一帧就查询两百万行。

初始无数据时显示“尚未导入”与本地命令说明，指标显示待生成。加载时采用骨架屏；更新时保留旧图并标记正在更新。空结果显示当前筛选与重置入口。错误不能偷偷回退到随机星点或固定 KPI。外部图片不可用时仅替换图片区域，不影响本地数据图表。

小于 1024 px 收起侧栏；移动端单列，主图最小高度 360 px，详情改底部或整页抽屉。支持键盘操作、可见焦点、图表文字摘要和 prefers-reduced-motion。不能只靠颜色区分类别。

## 12 三维展示的实施边界

三维星系视图属于 P1。首版二维视图完成后，可在星系页加入“目录距离示意”模式，使用有效 RA、Dec 与通过第 8 章可靠性规则的正 distance_mpc 构建探索坐标。

```text
x = D * cos(dec) * cos(ra)
y = D * cos(dec) * sin(ra)
z = D * sin(dec)
```

角度转弧度，D 的单位为 Mpc。因为目录的 DistMpc 是光度距离口径，此模式必须标注“按目录光度距离构建的探索性示意，非统一共动坐标”。不得用它测算宇宙实际体密度、宣称准确的星系间三维距离，或展示未经计算的宇宙演化。[S3]

如要增加严格的共动距离视图，需另立任务：确定红移筛选、参考系、宇宙学参数与 Astropy 计算方法，记录参数与不确定性。不能直接把红移乘一个任意常数当真实距离。默认三维上限 20,000 个稳定抽样点，显示样本数和总体数；WebGL 不可用时回退二维。星系 Mpc 场景与行星系统 AU 场景分开，不能将行星自动关联到外部星系。

## 13 代码结构与命令契约

下面是 AI 需要创建的目标目录和命令，不代表当前已经存在可运行项目。

| 路径 | 职责 |
|---|---|
| backend/app/api | 路由、请求模型、响应模型 |
| backend/app/services | 查询规划、过滤规范化、版本解析 |
| backend/app/repositories | DuckDB 只读查询、SQLite 任务读取 |
| pipelines/collectors | NED、TAP、可选媒体采集 |
| pipelines/parsers | FITS 与 VOTable 分批解码 |
| pipelines/jobs | Spark Silver、Gold 与质量作业 |
| pipelines/publish | 原子发布与版本检查 |
| frontend/src/pages | 六个页面 |
| frontend/src/components | SkyPlot、ParameterScatter、SystemDiagram、QualitySummary |
| frontend/src/api | 由契约约束的请求与类型 |
| configs | 数据源、字段映射、预算与主题配置 |
| tests | 语义、数据契约、API 与关键端到端测试 |
| reports | 自动生成的质量、性能与验收报告 |
| docs | 运行说明、来源、演示与已知限制 |

统一采用 Python 模块 CLI，支持 Windows 环境。README 须说明下列命令的输入和输出。

```bash
python -m pipelines.cli doctor
python -m pipelines.cli fetch --source ned_lvs
python -m pipelines.cli fetch --source exoplanets
python -m pipelines.cli parse --source all
python -m pipelines.cli transform --profile course
python -m pipelines.cli aggregate --profile course
python -m pipelines.cli validate
python -m pipelines.cli publish
python -m pipelines.cli benchmark --suite course
python -m pipelines.cli package-demo
```

doctor 检查 Python、Java、内存、磁盘、已锁版本与配置。fetch 只采集，不能隐式发布；publish 仅接收验证成功的产物。package-demo 打包已处理的本地快照、前端静态资源与运行说明，不依赖现场下载 NASA 数据。

## 14 AI 分阶段实现与进度安排

### 阶段 1 数据与契约验证

目标是证明真实来源可访问、字段可解析。读取本规范，初始化仓库与依赖，运行 doctor；获取 NED 文件头与少量受控样本，核验 TAP 表结构，保存字段与单位报告。编写与源样本有关的语义测试。完成后输出来源状态、实际字段、未解决差异和锁文件。

此阶段先用确定的小样本搭通流程，但最终课程交付仍须处理完整百万级星系数据。开发小样本明确标注，不能冒充全量。

### 阶段 2 采集与 Bronze

实现真实下载、恢复、内容校验、任务状态、原始文件留存和分批解析。能在中断后安全恢复，HTML 错误页不能被当 FITS，重复运行不重复下载。记录实际文件字节与解析行数。

### 阶段 3 Spark 与数据质量

实现 Silver、所有资格标记、去重与冲突处理、Gold 聚合、manifest 和原子发布。通过独立小样本复算与行数守恒测试，保留 Spark 日志。然后在完整 NED-LVS 上运行，生成真实规模报告。

### 阶段 4 API 与前端主流程

按照 OpenAPI 实现只读服务和参数预算，完成主题、总览、星系页与行星页。三个页面必须连接真实 API；图表、详情与筛选口径一致。固定 release_id，错误与空状态通过测试。

### 阶段 5 实验室与展示完善

完成质量实验、真实流水线页、方法与来源、响应式布局和离线演示。实现 SVG 系统示意。性能测试实际执行后才显示提速结果。按时间余量选择一个 P1 功能，不同时扩张多个方向。

### 阶段 6 验收与答辩

完成关键边界测试、性能报告、页面截图、README、一键演示说明、已知限制和五分钟答辩脚本。每阶段约一周，可根据团队能力调整。任何未实现或未测功能都写入验收报告，不以“计划支持”冒充完成。

## 15 验收标准

### 15.1 数据与计算正确性

| 编号 | 验收内容 | 通过条件 |
|---|---|---|
| D01 | 来源真实 | 原始文件、URL、获取时间、完整 SHA256 与表头可追溯 |
| D02 | 实际规模 | 完成完整 NED 快照解析，报告源记录与清洗记录；完整目录处理和 Silver 可用对象达到百万级，若不足说明原因；单张科学图的有效样本量如实报告，不要求每图百万条 |
| D03 | Spark 实际运行 | 清洗、去重与聚合有可重复命令、事件日志、耗时与产物 |
| D04 | 行数守恒 | 互斥阶段计数满足公式，科学资格排除另列 |
| D05 | 幂等 | 相同输入与配置再次运行不增加对象数，Gold 数值一致 |
| D06 | 版本替换 | 新快照不会与旧快照重复累计，失败不破坏已发布版本 |
| D07 | 字段语义 | z_qual 与 z_qual_flag 不混淆；ET 标志、单位与限值保留 |
| D08 | 采样透明 | 全量统计与样本绘图分开，同种子重复得到相同对象集合 |

### 15.2 必需边界测试

用小型人工 fixture 测试 RA=0、接近 360、360 边界、Dec=正负 90、跨 0 度筛选、负红移、距离 0、NaN、NUL 字符串、未知枚举、重复记录、同名冲突和损坏 FITS。fixture 仅用于测试，不进入正式展示数据。

行星测试覆盖空宿主、多恒星系统、sy_pnum 重复、缺失半长轴、偏心率未知、上限值、非对称误差、Msin i 与 Calculated Value。独立参考脚本对小样本核对 KPI、天区总数、直方图总数和系统成员。

接口测试覆盖 SQL 注入参数拒绝、过大 page_size、错误 release_id、未知字段、空查询、超过点数预算和旧请求取消。大数组不会被前端完整下载后再伪装服务端筛选。

### 15.3 性能目标与测量方式

以下为初始目标，不是保证。基准条件记录实际 CPU、内存、磁盘、数据行数、软件版本和查询参数。优先在至少 16 GB 内存和 SSD 的环境测试；机器不同允许调整目标但必须解释。

| 项目 | 初始目标 |
|---|---|
| 默认总览聚合 API | 预热后 P95 不高于 1.5 秒 |
| 有预算的天区查询 | 预热后 P95 不高于 2 秒 |
| 列表与对象详情 | 预热后 P95 不高于 1 秒 |
| 首次可交互 | 本地快照与已构建前端条件下目标 5 秒内 |
| 天区响应 | 不超过 5,000 格或 20,000 点，压缩后目标不超过 3 MB |
| 浏览器主视图 | 不加载百万级原始对象；操作时无持续长时间冻结 |
| 峰值内存 | 下载与解析按批有界；Spark 和 DuckDB 配置单独记录并实测 |

对默认分布查询比较原始 FITS 分批扫描、Silver Parquet 查询、Gold 读取三条路径；必须采用相同过滤条件、同一指标，并先验证结果一致。每条路径至少运行 5 次报告中位数；API 延迟测试至少 30 次报告 P50 与 P95。未清理操作系统缓存时应写“首次运行”与“预热运行”，不能冒充严格冷缓存。不要预写提速倍数，也不要求 Spark 在小数据上必然比 pandas 更快。

### 15.4 界面验收

保存 1440×900、1920×1080、390×844 三个尺寸的关键页面截图。检查图例、坐标轴、抽屉、错误提示和长名称没有重叠；验证键盘焦点和减少动画设置。每张图必须有标题、单位、数据版本和筛选摘要。真实页面不存在随机演示回退、伪造任务进度或写死的性能数字。

## 16 课程报告与答辩组织

| 课程工作 | 项目中可展示的证据 |
|---|---|
| Python 采集 | 官方入口、下载器、重试恢复、HTTP 元数据与原始文件 |
| 大数据预处理 | 约两百万源记录、FITS 分批解析、PySpark 质量与去重 |
| 存储与查询 | Raw 到 Gold、Parquet 分区、DuckDB 查询计划与基准 |
| 分析方法 | 天区分桶、分布、分组统计、缺失与限值分析 |
| 可视化 | 天球联动、行星参数图、系统示意、实验室与任务页 |
| 可复现性 | 来源哈希、依赖锁、版本 manifest、CLI、离线演示 |
| 结果解释 | 目录覆盖限制、发现偏差、距离口径与采样说明 |

五分钟答辩顺序建议为：总览说明两类目录及实际规模；星系页筛选天区和距离；行星页选择一个多行星系统；实验室展示参数缺失和分箱变化；流水线展示真实处理和性能证据；最后说明数据局限与复现方式。

最终提交包含项目源码、运行说明、数据来源清单、下载或恢复说明、处理后演示快照、质量报告、性能报告和演示截图。源数据过大时按课程提交限制提供下载命令和文件哈希；不要把 1.2 GB 数据直接提交 Git 仓库。

## 17 风险与降级策略

| 风险 | 处理方式 |
|---|---|
| 官网介绍页面维护 | 采用已核验的官方 Current 文件入口，并记录发现方式 |
| 网络不稳定或数据过大 | 断点恢复、保留原始文件；答辩使用提前生成的本地快照 |
| FITS 字段与页面说明不同 | 以实际版本 Schema 为输入，显式适配并保留差异报告 |
| 内存不足 | 缩小解码批次、减少 Spark 并行度和 shuffle 分区，避免全量 pandas |
| 查询筛选复杂 | Silver 精确过滤；不能误用不兼容的 Gold 聚合 |
| 前端图点过多 | 聚合或明确抽样，保留匹配总数与绘制数量 |
| 三维坐标解释不清 | 保持二维主视图，推迟三维扩展 |
| 图像不可用 | 使用有含义的占位符，核心图表继续运行 |

若 Current 文件暂时不可访问，允许用户提供此前下载的官方原始 FITS，再走同一校验与解析流程；或从官方页面列出的历史版本下载并明确版本差异。没有合法真实数据时，系统应显示未就绪，不能自动造出两百万星系。

## 18 来源与引用

以下来源核验于 2026 年 10 月 26 日。官方接口与版本可能变化，开发阶段仍须进行 Schema 和连通性检查。本规范中的架构、布局与验收目标是项目设计决策；数据字段和接口事实依据下列原始资料。

- [S1] NASA/IPAC NED Local Volume Sample：https://ned.ipac.caltech.edu/NED::LVS/ ，下载入口 https://ned.ipac.caltech.edu/NED::LVS/fits/Current/ ，数据 DOI https://doi.org/10.26132/NED8 。介绍页当次访问维护，文件头核验记录见 sources/SOURCE_VERIFICATION.json。
- [S2] NED General Guidelines for Automated Queries：https://ned.ipac.caltech.edu/help/guidelines_auto.html 。
- [S3] Cook 等，Completeness of the NASA/IPAC Extragalactic Database Local Volume Sample，2023：https://arxiv.org/abs/2306.06271 ，字段与距离定义参见论文表 7 及正文。论文的历史样本量不能替代当前文件头行数。
- [S4] NED 引用说明：https://ned.ipac.caltech.edu/Documents/Overview/Acknowledgments
- [S5] NASA Exoplanet Archive 字段定义：https://exoplanetarchive.ipac.caltech.edu/docs/API_TD_columns.html 。
- [S6] Planetary Systems Composite Parameters 说明：https://exoplanetarchive.ipac.caltech.edu/docs/pscp_about.html 。
- [S7] Exoplanet Archive TAP 使用说明：https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html 。
- [S8] Apache Spark 4.1.1 概览与本地模式：https://spark.apache.org/docs/4.1.1/ 。
- [S9] Astropy FITS 表与大文件注意事项：https://docs.astropy.org/en/stable/io/fits/usage/table.html ，https://docs.astropy.org/en/stable/io/fits/appendix/faq.html 。
- [S10] DuckDB Parquet 查询说明：https://duckdb.org/docs/stable/data/parquet/overview 。
- [S11] NASA Exoplanet Archive 致谢与数据引用：https://exoplanetarchive.ipac.caltech.edu/docs/acknowledge.html 。
- [S12] NASA Image and Video Library API：https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf 。

使用公开数据不代表可省略引用。最终来源页保存所用数据版本、DOI、论文、获取日期与适用署名；媒体资源的具体要求逐项核对。项目标题可以说明数据来自 NASA，不将项目伪装成 NASA 官方产品。
