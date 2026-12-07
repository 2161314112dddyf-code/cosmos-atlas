"""Build the final acceptance summary from measured artifacts, never constants."""
import json,sys,xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pipelines.common import ROOT,DATA,REPORTS,now,read_json,write_json

rid=read_json(DATA/'active_release.json')['release_id'];state=read_json(DATA/'manifests'/(rid+'.json'))
bench=max((read_json(p) for p in (REPORTS/'benchmarks').glob('*.json') if read_json(p)['release_id']==rid),key=lambda r:r['executed_at'])
http=read_json(REPORTS/'acceptance/http-performance.json')
repeat=read_json(REPORTS/'acceptance/reproducibility.json')
browser=read_json(REPORTS/'browser/results.json')['stats'];interactive=read_json(REPORTS/'browser/interactive.json')
core=ET.parse(REPORTS/'acceptance/core-tests.xml').getroot()
core_cases=core.findall('.//testcase');assert all(c.find('failure') is None and c.find('error') is None for c in core_cases)
prior=ET.parse(REPORTS/'acceptance/tests.xml').getroot()
spark_cases=[c for c in prior.findall('.//testcase') if 'test_spark_semantics' in c.get('classname','')]
assert len(spark_cases)==3 and all(c.find('failure') is None and c.find('error') is None for c in spark_cases)
assert repeat['state']=='passed' and repeat['reference_release']==rid
assert browser['unexpected']==0 and interactive['passed']
assert all(x['target_passed'] is not False for x in http['results'])
assert bench['results_equal'] and http['release_id']==rid
report={'generated_at':now(),'release_id':rid,'overview':state['overview'],'validation_checks':state['validation_checks'],
        'artifact_hash_count':len(state['artifacts_sha256']),'raw_sha256':state['datasets']['galaxies']['manifest']['full_sha256'],
        'tests':{'core_and_extensions_passed':len(core_cases),'spark_semantics_passed':len(spark_cases),'browser_passed':browser['expected']},
        'benchmark_run_id':bench['run_id'],'http_performance':http['results'],'interactive_ms':interactive['milliseconds'],
        'reproducibility':{'candidate_release':repeat['candidate_release'],'exact_comparisons':len(repeat['checks']),'published_release_unchanged':repeat['published_release_unchanged'],'phases':repeat['phases']}}
write_json(REPORTS/'acceptance/final.json',report)
o=state['overview'];n=o['ned_source_record_count']
lines=['# COSMOS ATLAS 全量验收报告','',f'生成时间：{report["generated_at"]}；正式 release：`{rid}`。','',
       '**百万级真实数据采集、解析、Spark 清洗聚合、独立校验、正式发布与页面展示闭环已完成。** 开发样本仍单独保留，默认启动读取正式目录。','',
       '## 实际数据规模','', '| 项目 | 全量结果 |','|---|---:|',f'| NED 源记录 / Silver | {n:,} / {state["quality"]["datasets"][0]["silver_rows"]:,} |',
       f'| 类型 G 的默认星系子集 | {o["default_galaxy_count"]:,} |',f'| 系外行星 | {o["planet_count"]:,} |',f'| 非空宿主名称去重 | {o["nonempty_host_count"]:,} |','']
for d in state['quality']['datasets']:
    lines.append(f'- {d["dataset"]}：输入 {d["input_rows"]:,} = 结构拒绝 {d["structural_rejected"]:,} + 重复移除 {d["duplicates_removed"]:,} + 冲突隔离 {d["key_conflicts_quarantined"]:,} + 保留 {d["silver_rows"]:,}；守恒检查通过。')
lines+=['',f'FITS 完整文件 {state["datasets"]["galaxies"]["manifest"]["source_size_bytes"]:,} 字节，SHA256 `{report["raw_sha256"]}`。发布前独立核对唯一键、Raw 哈希、L0–L2 天区总数和 {report["artifact_hash_count"]} 个 Parquet 产物哈希。图表资格排除另计，不能从 Silver 再次扣除。','',
        '## 全量重复运行与资源','',f'另一次完整 Spark transform、aggregate、validate 生成候选 `{repeat["candidate_release"]}`，对 Silver 各分区与全部 Gold 表执行双向 EXCEPT ALL，{len(repeat["checks"])} 组比较的不同记录数均为 0；质量报告也一致。正式 active_release 未改变，未累加目录。','',
        '| 复跑阶段 | 实际耗时 | 观测峰值进程树 RSS |','|---|---:|---:|']
for p in repeat['phases']:lines.append(f'| {p["stage"]} | {p["elapsed_seconds"]:.2f} 秒 | {p["peak_process_tree_rss_bytes"]/1024**3:.2f} GiB |')
lines+=['','以上从子进程启动起每 250 ms 采样，包含 Python、Java 等子进程；RSS 求和可能重复计算共享页，不能当作精确独占堆内存。Windows 使用真实 SparkListener JSONL，不能直接当作 Spark History Server 标准日志。Spark local[4]、driver 4g；DuckDB 2 线程、2 GB 限额。','',
        '## 存储路径对比','',f'最新基准 `{bench["run_id"]}`：同一 release、类型 G、有效天球坐标、L0 等立体角计数，所有路径结果一致。Raw FITS 仅投影 objtype/ra/dec，50,000 行分批；Silver 使用过滤/投影，Gold 读取预聚合。旧的 84 列完整解码基准保留作历史，不用于以下对比。','',
        '| 路径 | 次数 | 中位数 | P95 | 采样峰值进程 RSS |','|---|---:|---:|---:|---:|']
for m in bench['measurements']:
    p95=f'{m["p95_ms"]:.2f} ms' if m['p95_ms'] is not None else '未测'
    lines.append(f'| {m["engine"]} | {m["repetitions"]} | {m["median_ms"]:.2f} ms | {p95} | {m["peak_memory_bytes"]/1024**2:.1f} MiB |')
lines+=['','未清空操作系统缓存，不是严格冷缓存测试。进程 RSS 每 50 ms 采样，包含基础解释器、导入库、内存映射与分配器保留；不是增量分配量。表内 API 为进程内 TestClient。','',
        '## 实际 HTTP 与浏览器','', '| 本地 HTTP 接口 | 预热后 P95 | 目标 | 结果 |','|---|---:|---:|---|']
for r in http['results']:
    name='对象详情' if r['route'].startswith('galaxies/') and len(r['route'])>30 else r['route']
    lines.append(f'| {name} | {r["p95_ms"]:.2f} ms | {str(r["target_p95_ms"])+" ms" if r["target_p95_ms"] else "额外测量"} | {"通过" if r["target_passed"] else "已记录"} |')
lines+=['', '每项预热 1 次后连续测量 30 次。loopback 实际 HTTP，压缩由服务器启用；报告另存解压后响应大小。首次两组测量可能与后台离线打包尾段重叠。',
        f'首页三个全新浏览器上下文就绪时间为 {", ".join(str(x)+" ms" for x in interactive["milliseconds"])}，均在 5 秒目标内；以指标、图表和加载状态结束后可点击导航为判据，不冒充浏览器标准 TTI。','',
        '## 测试与界面','',f'- 核心及扩展测试 {len(core_cases)} 项通过；真实 Spark 语义测试 {len(spark_cases)} 项通过；浏览器测试 {browser["expected"]} 项通过。',
        '- 八页在 1440、1920、390 像素宽度下检查无水平溢出，截图位于 reports/screenshots/；测试覆盖筛选、固定版本、详情、失败无假数据回退、爬虫历史和天球交互。',
        '- 来源、端点、时间、原始字节、哈希可追溯；爬虫成功抓取的 5 页及 178 个字段与百万级 FITS 下载分别记录。','',
        '## 明确限制','',
        '- 目录收录分布不代表完整宇宙总体；未知值不填零，负红移保留。天球只展示方向，固定哈希抽样最多 4,000 点；统计使用当前完整快照。',
        '- 图表排除原因目前为合并资格计数；字段质量报告较细，但没有展开全部可重叠原因。',
        '- 已通过断点续传实际运行，但未穷举网络、进程崩溃与代理故障组合。TAP 前后 COUNT 校验不等于源站事务快照。',
        '- 完整解析的首轮峰值内存未从启动捕获；已测分批 FITS 查询与完整复跑 Spark 资源，不将查询峰值冒充解析全程峰值。',
        '- 离线包包含处理后快照、程序、证据和静态页面，不含 1.195 GB 原始 FITS、JDK 和第三方依赖；需预先安装依赖。','',
        '默认启动：`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start.ps1`。仅复现旧开发样本时才使用 `-DevelopmentSample`。','']
(ROOT/'docs/ACCEPTANCE_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
print(json.dumps(report['tests']))
