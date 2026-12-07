# COSMOS ATLAS · 宇宙图谱

Python + Spark 数据采集、清洗、分析与 React 可视化课程项目。原始设计材料位于 `docs/specification/`。使用 NASA/IPAC NED-LVS 和 NASA Exoplanet Archive `pscomppars`，不生成假目录或伪造处理结果。

## 最终版 1.4.0

[下载最终版及离线演示数据](https://github.com/2161314112dddyf-code/cosmos-atlas/releases/tag/v1.4.0)。离线包内有已构建的网站、精选观测影像、已发布的科学目录及使用说明。克隆源码后也可以按下文下载原始数据并重建。

| 观测视图 | 演示方法 |
| --- | --- |
| [多波段影像](http://127.0.0.1:8000/observatory?view=bands) | 在 M81 或 M51 的同一视野中，拖动分界线比较可见光与 Spitzer 红外影像，核对仪器、波段和图像来源。 |
| [天区轮廓](http://127.0.0.1:8000/observatory?view=outlines) | 按 NED-LVS 的视直径、轴比和位置角从地球视角查看星系。有角标尺，可选择天区和巡天并比较对象。 |
| [九波段测光指纹](http://127.0.0.1:8000/observatory?view=fingerprint) | 从 M51a 与 M51b 开始，在绝对光度与归一化尺度之间切换，并与同质量范围内的星系分布比较。 |

[IRSA/SINGS 的 M81 观测](https://irsa.ipac.caltech.edu/data/SPITZER/SINGS/galaxies/ngc3031.html) · [M51 观测](https://irsa.ipac.caltech.edu/data/SPITZER/SINGS/galaxies/ngc5194.html) · [NED-LVS 目录字段与质量说明](https://ned.ipac.caltech.edu/NED%3A%3ALVS/)

| 多波段影像 | 天区轮廓 | 九波段指纹 |
| --- | --- | --- |
| ![M81 同一视野的两个观测波段](reports/screenshots/v14-bands.png) | ![M81 和 M82 的天区轮廓](reports/screenshots/v14-outlines.png) | ![M51a 和 M51b 的九波段测光](reports/screenshots/v14-fingerprint.png) |

## 当前交付范围

已实现采集 CLI、FITS 分批 Bronze、Spark 清洗与聚合、Parquet、DuckDB、17 个核心 API 与 7 个扩展接口、八个页面与系统 SVG 示意。真实网页爬虫、可旋转天球、发现时间热力图、累计曲线、距离分层、系统成员分布和完整度图均可运行。**已完成百万级全量闭环与重复运行校验**，实测结果与限制见 [实施状态](docs/IMPLEMENTATION_STATUS.md) 和 [验收报告](docs/ACCEPTANCE_REPORT.md)。

[爬虫与可视化升级说明](docs/CRAWLER_AND_VISUALIZATION.md)：进入 `/crawler` 可现场启动最多 5 页的官方 HTML 抓取，查看解析出的字段、链接、请求日志和原页面哈希；进入 `/observatory` 可旋转真实方向球面并切换统计条件。爬虫 CLI：`.venv/Scripts/python -m pipelines.cli crawl`。

[实际验收记录](docs/ACCEPTANCE_REPORT.md) · [五分钟演示](docs/DEMO.md)。正式执行日志见 `reports/full-run-proxy.log`，完成状态见 `reports/full-run-status.json`；全量复跑证据见 `reports/acceptance/reproducibility.json`。

完整 NED 文件 1,194,949,440 字节，已解析并保留 2,103,732 条记录，其中默认类型 G 子集 2,009,282 条；行星 6,451 条、非空宿主 4,847 个。正式 release 为 `r-75ed3c9c51d84cde`，默认启动从 `data/` 读取。旧的 20,000 条前缀开发样本仍隔离保存在 `.runtime/sample-data/`，只在显式使用 `-DevelopmentSample` 时加载。

## 星海漫游 1.3

访问 `/observatory` 可进入三维星系场。拖动旋转、滚轮缩放，点击一个光点查看它的 NED-LVS 档案。可以聚焦所选星系，然后沿当前样本的近邻探索。顶部可切换到全天密度、径向剖面或方向天球。

三维位置根据赤经、赤纬和目录光度距离换算。在 1,990,815 个合格星系中，按天区和距离层保留覆盖，再按固定排序补足至 200,000 个展示对象。近邻按这份样本在展示坐标中的直线距离计算。全天密度和径向统计仍使用全量合格记录。

点云接口 `/api/v1/observatory/cloud` 返回小端 float32 XYZ，物理单位为 Mpc。选中点后按同一发布版本读取 `/api/v1/observatory/cloud/points/{index}`，得到目录对象名称、赤经、赤纬、光度距离及红移。交互参考了[《诗云》](https://github.com/Cohenjikan/shiyun)的星点阅读和 [Software Galaxies](https://github.com/anvaka/pm) 的网络漫游。

## 巡天观测台 1.2（2026-12-04）

启动后访问 `/observatory`。默认全天图以 512 × 256 个等立体角格累计有效坐标的星系目录记录（object_type=G）。选择光度距离层可比较同一天区在不同距离段的收录情况。“径向剖面”将赤纬合并到赤经 × 光度距离格，展示 10 Mpc 分箱的计数。“方向天球”保留点选真实目录对象的探索方式。

新接口 `/api/v1/observatory/density` 提供分层计数、网格定义与径向分箱，`/api/v1/observatory/density/raster` 提供各层的小端 uint32 计数栅格。两者均使用当前 release_id。源数据仍为已验收的 2026-04-24 NED-LVS 快照。2026-10-26 验收报告记录上一版本的基准测试。

## 环境与安装

本机验证环境：Python 3.13.7、Node 24.14.1；Spark 4.1.1 需要完整 Java 17/21。IDE 裁剪运行时可能缺少 `jdk.incubator.vector`。可设置 `JAVA_HOME`，或将 JDK 根目录写入 `.runtime/java_home.txt`（仅覆盖当前项目进程）。

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.lock.txt
cd frontend
npm ci
npm run build
cd ..
.venv/Scripts/python -m pipelines.cli doctor
.venv/Scripts/python -m pipelines.cli spark-smoke
```

本机 pip 默认缓存/系统证书初始化发生停顿时，已验证可使用 `--no-cache-dir --use-deprecated=legacy-certs`；该选项仍校验 HTTPS 证书，不使用 `--trusted-host` 或关闭 TLS 验证。

## 运行网站

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1
# 已生成开发样本快照时，显式选择：
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1 -DevelopmentSample
```

打开 http://127.0.0.1:8000/overview 。前端静态文件由 FastAPI 提供。无已发布数据时返回 `DATA_NOT_READY` 并显示未导入状态。开发热更新：后端同上，另开终端 `cd frontend; npm run dev`，访问 5173 端口。

## 完整数据流水线

```powershell
.venv/Scripts/python -m pipelines.cli doctor
.venv/Scripts/python -m pipelines.cli verify-sources
.venv/Scripts/python -m pipelines.cli fetch --source ned_lvs
.venv/Scripts/python -m pipelines.cli fetch --source exoplanets
.venv/Scripts/python -m pipelines.cli parse --source all
.venv/Scripts/python -m pipelines.cli transform --profile course
.venv/Scripts/python -m pipelines.cli aggregate --profile course
.venv/Scripts/python -m pipelines.cli validate
.venv/Scripts/python -m pipelines.cli publish
.venv/Scripts/python -m pipelines.cli benchmark --suite course
.venv/Scripts/python -m pipelines.cli package-demo
```

也可执行 `scripts/run_pipeline.ps1`，任一步失败立即停止。禁止同时执行多个 NED 采集命令。`fetch` 默认复用 SHA256 校验通过的本地完整文件，`--refresh` 明确检查新快照；仅在可信 ETag/Last-Modified 与 Content-Range 一致时续传。`fetch` 不隐式发布。

阶段输入与产物：

| 命令 | 输入 | 产物 |
|---|---|---|
| doctor | 本机环境 | reports/environment.json |
| verify-sources | 官方端点 | reports/sources/ 来源/Schema 证据 |
| fetch | 来源配置 | data/raw/ 不可变原文件、HTTP 元数据、SHA256 |
| parse | 已校验原文件 | data/bronze/ 全字段分批 Parquet 与源行号 |
| transform | Bronze | Spark Silver、隔离与重复血缘、质量报告 |
| aggregate | Silver | Spark L0–L2 天区、分布摘要、系统和发现聚合 |
| validate | 阶段产物 | 守恒、唯一性、Gold 总数与产物哈希核对 |
| publish | 验证通过的同一产物 | 不可变 manifest 与原子 active_release.json |
| benchmark | 已发布 Raw/Silver/Gold | 真实 5 次路径对比、30 次 API 测量 |
| package-demo | 已发布快照和构建前端 | artifacts/ 离线展示 ZIP |

## 开发样本（明确的可选验证流程）

仅在已下载至少前 20,000 条完整原始记录时执行；不会替代生产文件。

```powershell
.venv/Scripts/python scripts/make_development_sample.py --rows 20000
$env:COSMOS_DATA_ROOT = "$PWD/.runtime/sample-data"
$env:COSMOS_REPORTS_ROOT = "$PWD/reports/development-sample"
.venv/Scripts/python -m pipelines.cli parse --source all
.venv/Scripts/python -m pipelines.cli transform
.venv/Scripts/python -m pipelines.cli aggregate
.venv/Scripts/python -m pipelines.cli validate
.venv/Scripts/python -m pipelines.cli publish
```

样本 FITS 是从官方文件前缀派生的本地产物，其 SHA256 不是完整官方文件哈希。manifest 保留原表声明行数与样本限制。恢复正式处理前清除两个 `COSMOS_*_ROOT` 环境变量。

## 测试和证据

```powershell
.venv/Scripts/python -m pytest tests -q --basetemp=.runtime/pytest
cd frontend
npm run build
npx playwright test
```

Playwright 使用本机 Chrome，默认访问 8000 端口。测试数据仅写临时目录。实际截图在 `reports/screenshots/`，浏览器结果在 `reports/browser/`；原始概念图保留在规格包内。

API 使用原始 OpenAPI 契约 `configs/API_CONTRACT.yaml`，分析请求必须传 `release_id`。FastAPI `/docs` 可查看接口。所有列表稳定排序；数值参数绑定，字段白名单；2 万点/5 千格预算；没有随机数据回退。开发样本环境运行测试时可同时核对全部接口响应 Schema。

## 实现口径

- Spark 执行指纹去重、窗口排名、质量资格与 groupBy 聚合；不将全表 collect 到 Python 清洗。Windows 使用 `toLocalIterator` 每次一个 Spark 分区、有界 Arrow 批次落盘，避免安装非官方 winutils。全量复跑的耗时和进程树 RSS 已记录于 `docs/ACCEPTANCE_REPORT.md`。
- Windows 由实际 SparkListener 写出 `spark-events/*.jsonl` 任务与阶段指标；此格式不是 Spark History Server 标准事件日志。完整 JDK 验证记录见 `reports/java_runtime.json`。
- 负红移保留；零距离只影响正距离图资格；三态质量不填 False。按距离方法区分可靠性，早型标志默认排除于 SFR 图。
- 天区采用 RA × sin(Dec) 等立体角格。RA=360 归一为 0；裁剪格密度为 null。任意数值筛选从 Silver 精确计算。
- 行星限值、非对称误差、来源与质量类别保留。Calculated Value、未知来源、Msin i 不进入默认独立质量—半径图。
- 参数 q 的名称搜索只作用于星系列表；其他天区与距离条件在图表和列表之间联动。页面固定一个快照，不自动混入新版本。
- 基准测试在同一 release 比较 L0 天区计数，先核对结果一致。FITS 仅读取查询所需三个字段，Silver 使用投影过滤，Gold 使用预聚合。表内 API 使用进程内 TestClient；真实 HTTP 和浏览器就绪测量另见验收报告。峰值 RSS 为定期采样，包含基础内存，不是精确独占堆峰值。

## 离线展示

`package-demo` 包含已处理快照、静态前端、API 源码、质量与性能报告、锁文件；不包含大型 Raw、JDK 或 Python/npm 依赖。提前装好依赖后，展示不需要访问 NASA。新机器离线安装仍需另备 wheel 包，不能仅凭 ZIP 宣称零安装运行。

## 来源

- [NASA/IPAC NED-LVS](https://ned.ipac.caltech.edu/NED::LVS/)，[DOI 10.26132/NED8](https://doi.org/10.26132/NED8)，[Cook et al. 2023](https://arxiv.org/abs/2306.06271)。
- [NASA Exoplanet Archive TAP](https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html)，[pscomppars 说明](https://exoplanetarchive.ipac.caltech.edu/docs/pscp_about.html)。
- [Apache Spark 4.1.1](https://spark.apache.org/docs/4.1.1/)。

本项目不是 NASA 官方产品，目录收录分布不是宇宙完整总体分布。
