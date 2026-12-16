# AGENTHOT 优化方案（盘点 · 目标 · 分阶段）

> **历史快照（2026-12-12）**：文中 377 篇数据、3 个 workflow、旧版本机收藏抽屉与主题页等均为当时状态；当前实现、数据与测试命令以仓库根目录的 `README.md` 和 `FEATURE-MATRIX.md` 为准。

> 目标来自用户：代码量减少一半、现有功能全部保留、性能提升 100 万倍。
> 本文件先给可核验的现状和可达目标；P0 只做零风险清理，其余改造待确认后再落地。

## 1. 结论摘要

| 项目 | 结论 |
| --- | --- |
| 代码减半 | **不牺牲功能：稳妥约 31%，乐观 35%**；要做到 50% 必须放弃多项能力（见 §5），需要用户拍板 |
| 首屏性能 | 冷启动约 229KB gzip / 8 个请求；优化后首屏传输可降 55%–65%，LCP 约 2–2.8×，重复访问接近即时 |
| 抓取性能 | 当前 28 源串行 202s；并发 + 跳过空源 + 条件请求可到 45–70s（约 3–4.5×），礼貌限速是硬下限 |
| 分类性能 | 受模型 API 延迟约束，并行批次最多 2.5–3.5×，代码无法再快 |
| 100 万倍 | **不可达**：1s 的 1e6 分之一是 1µs，低于一次同城网络 RTT、低于模型单次推理、也违反 2.2s/请求的抓取礼貌约束。需要把目标改成可验收的 SLO |

## 2. 现状量化

### 2.1 代码行数（不含 `node_modules`、`web/dist`、`docs`、`package-lock.json`）

| 模块 | 行数 | 文件数 | 说明 |
| --- | ---: | ---: | --- |
| `crawler/*.py` | 3,528 | 15 | 抓取、抽取、分类、存储、回填、收藏同步 |
| `web/src/**/*.jsx|js` | 1,367 | 8 | React 页面与组件 |
| `web/src/styles.css` | 1,926 | 1 | 手写全站样式，占总代码 26% |
| web 配置/脚本 | 72 | 4 | `index.html`、`package.json`、`vite.config.js`、`sync-data.mjs` |
| `.github/workflows/*.yml` | 394 | 3 | 定时抓取、Issue 补录、收藏同步 |
| `tests/*.py` | 158 | 2 | 收藏同步与受保护标签测试 |
| **合计** | **7,445** | **33** | |

数据/生成物（不计入代码，也不建议手改）：

| 路径 | 体积 | 性质 |
| --- | ---: | --- |
| `data/articles.json` | 458KB（gzip 134KB） | 377 篇数据集，运行时真源 |
| `data/crawl-report.json` | 22KB（gzip 4KB） | 每次抓取生成 |
| `config/sources.json` | 428 行 / 19KB | 人工维护的源配置（28 个源、9 类适配器） |
| `config/tags.json` | 61 行 | 标签枚举 + `protected_tags` |
| `config/accounts.candidates.json` | 175 行 / 5.9KB | **代码未引用**的公众号候选调研表 |
| `docs/` | 808KB | 构建产物镜像（JS 251KB / CSS 26KB / 数据副本） |
| `web/dist/` | 656KB | 构建产物；`.gitignore` 已忽略，但历史上仍被 Git 跟踪 |
| `screenshots/` | 5.7MB | README 截图，4 张均在文档中引用 |

### 2.2 前端产物体积与首屏请求

| 资源 | 原始 | gzip |
| --- | ---: | ---: |
| JS `index-*.js` | 256,741 B | 80,351 B |
| CSS `index-*.css` | 26,243 B | 6,239 B |
| `index.html` | 955 B | 650 B |
| `data/articles.json` | 458KB | 134KB |
| `data/crawl-report.json` | 22KB | 4KB |
| `data/sources.json` | 19KB | 4KB |
| `data/tags.json` | 2KB | 1KB |
| `data/tags-history.json` | ~0KB | ~0KB |

- 首屏 HTTP 请求：1 HTML + 1 JS + 1 CSS + 5 个 JSON = **8 个**（favicon 为内联 data URI，不额外请求）。
- 首屏传输约 **229KB gzip**，其中 59% 是 `articles.json`。
- `App.jsx` 中数据请求使用 `cache: 'no-cache'`：每次打开都重新验证，重复访问没有命中强缓存。
- 首屏内容依赖 `articles.json` 返回后才渲染卡片；数据请求是串行链路的末端（HTML → JS → JSON）。

### 2.3 抓取耗时拆解（最近一次报告：2026-12-13 01:31–01:34）

- 总墙钟：**202s**；各源 `duration_sec` 之和 190.8s（串行执行）。
- 28 个源、9 类适配器：`juejin` 13、`wechat_rss` 8、其余站点各 1。
- 最慢：InfoQ 40.8s、混元 30.2s、阿里云 27.9s；6 个掘金空源各耗 2.3–2.5s，合计约 14.5s 纯等待。
- 限速：`min_delay_sec = 2.2`，同 host 串行；详情页同样逐篇串行（InfoQ 的 40.8s 主要来自此）。
- 重试：本次 `retries=0`；失败退避为 3s/6s。
- 模型：报告只记录 `llm_failed=37`、`pending=366`，**没有逐次调用耗时字段**；按批次数估算 30+ 次调用 × 5–60s，是分类阶段的主要成本，但无法从现有报告精确拆分。

### 2.4 重复与死代码线索

已确认未引用（本次 P0 删除）：

- `crawler/extract.py::select_text`（7 行）、`crawler/util.py::strip_html`（4 行）、`crawler/fetch.py::quiet_html`（2 行）——全仓库仅定义处出现。
- 未使用 import：`bootstrap_tags.py` 的 `re`/`sys`、`run.py` 的 `Path`、`sources.py` 的 `headings_from_markdown`、`fetch.py` 的 `clean_text`。
- 未使用样式：`.card-summary`（11 行）；`.history-action--add/merge` 是模板字符串拼接，保留。
- `web/dist/` 被 `.gitignore` 忽略却仍被跟踪，是 `docs/` 的过期副本。

结构性重复（列入 P1，不属零风险）：

- **两套站点解析规则**：`crawler/url_ingest.py` 的 `RULES`（7 个站点：selector/日期/公司映射）与 `crawler/sources.py` + `config/sources.json` 的适配器各自维护同样的站点知识。
- **两套详情抽取入口**：`sources.enrich_candidate`、`url_ingest.ingest_url`、`backfill_context.py` 三条路径都在做「取详情页 → intro/outline/summary」。
- **分类与标签管理**：`classify.py`（450）+ `tags_admin.py`（193）共享 `chat_json`/上下文判断，批量与重试逻辑相近。
- **三条 workflow** 重复 checkout / setup-python / setup-node / build / deploy 片段，约 60 行重复。
- **新旧收藏并存**：`FavoritesDrawer.jsx`（141 行，本机收藏）与新 `favorite` 站点收藏/待提交队列（App 内约 120 行）功能重叠，仅旧数据兼容需要。
- `crawler/bootstrap_tags.py`（153 行）只被 README 引用，运行链路不依赖；`tags.json` 已是 llm-only 枚举。
- `config/accounts.candidates.json` 无任何代码引用，属于一次性调研产物。

## 3. 代码减半路径（按模块）

> 原则：先删死代码与重复，再合并同职责模块；每步都以「功能清单不变 + 377 篇数据不变 + 测试/构建通过」为门槛。

| 模块 | 现在 | 目标 | 省 | 怎么砍 | 风险 | 回归验证 |
| --- | ---: | ---: | ---: | --- | --- | --- |
| `crawler/` | 3,528 | 2,600 | −928 | 1) 合并 `url_ingest` 与 `sources` 的站点注册表；2) `backfill_context` 并入 `run --backfill`；3) `fetch` 三个请求方法抽成一个重试内核；4) `classify`+`tags_admin` 合并；5) `extract`+`util` 去重；6) 4 个列表适配器收敛为配置驱动 | 中高：解析选择器与站点差异 | 录制 HTML fixture 做离线金样对比；0 次真实抓取 |
| `web/src` JSX/JS | 1,367 | 850 | −517 | App/HomePage 收敛为 `useArticles`+`useFavoritesQueue` 两个 hook；Header 并入 App；三个组件里重复的 `formatDate/hostOf` 抽公共；筛选/计数逻辑单一来源 | 中：交互回归 | 构建 + 关键路径点击矩阵（筛选/收藏/提交/主题/贴链接） |
| `web/src/styles.css` | 1,926 | 1,100 | −826 | 删除未用规则、合并重复卡片/抽屉规则、抽 30–40 个布局/文本工具类、去掉被覆盖的响应式声明 | 中：视觉细节 | 1440/390 两档截图对比 + 关键元素断言 |
| workflows | 394 | 260 | −134 | 抽 `_build-deploy` 复用工作流，crawl/favorites 共用 build+docs+EdgeOne 步骤 | 低 | 本地 `act` 不可用则 YAML 校验 + 步骤清单对比 |
| web 配置/脚本 | 72 | 60 | −12 | `sync-data.mjs` 收敛到构建脚本 | 低 | `npm run build` |
| tests | 158 | 400 | +242 | 新增适配器金样、数据完整性、前端构建断言 | — | 全部通过 |

**无功能损失加总**：7,445 → **约 5,100 行（−31%）**。乐观情况（CSS/JSX 更彻底）约 **4,850 行（−35%）**。

**要到 3,722 行（−50%）还差约 1,100–1,400 行**，只能来自 §5 的能力取舍，无法在「全部功能保留」前提下达成。

## 4. 性能可达目标

### 4.1 用户首屏（静态站）

| 指标 | 现状 | P1/P2 目标 | 倍数 |
| --- | --- | --- | --- |
| 首屏 gzip 传输 | ~229KB | 80–100KB（索引与详情分离，卡片只取 id/标题/公司/日期/标签） | 2.3–2.8× |
| 首屏请求数 | 8 | 5–6（合并小 JSON、去掉 tags-history 首屏拉取） | 1.3–1.6× |
| 冷启动 LCP | 估算 1.5–2.0s（4G） | 0.6–0.9s | 2–2.8× |
| 重复访问 | 每次 `no-cache` 重新验证 | 文件名带内容哈希 + `immutable`，数据走 `stale-while-revalidate` | 接近即时（~5KB） |

天花板：HTML/JS/CSS/必需的 80–100KB 数据仍要过一次网络；同城 RTT 约 5–20ms，冷启动不可能低于 ~150ms。

### 4.2 抓取吞吐

| 指标 | 现状 | 目标 | 倍数 |
| --- | --- | --- | --- |
| 28 源总墙钟 | 202s | 45–70s | 2.9–4.5× |
| 空源浪费 | ~14.5s/次 | 连续 3 次空后降频/跳过 | 省 7% 时间 |
| 条件请求 | 无 | ETag/Last-Modified 缓存，未变源只回 304 | 流量 −20%–40%，时间 −5%–15% |

天花板：`min_delay=2.2s` 与 robots 是设计要求；同 host 若需抓 N 个详情页，下限就是 2.2×N 秒。并发只能跨 host，不能突破礼貌间隔。

### 4.3 分类

| 指标 | 现状 | 目标 | 倍数 |
| --- | --- | --- | --- |
| 批次并发 | 串行 | 3–4 并发（受 API 配额/错误率约束） | 2.5–3.5× |
| 单批延迟 | 5–60s（模型侧） | 代码无法降低 | 1× |
| 366 篇待分类 | 30+ 批次 | 并发后约 1/3 时间 | 3× 左右 |

天花板：模型推理与限流；任何代码优化都不能让 API 从 10s 变 10µs。

### 4.4 为什么「100 万倍」不可达

1. 口径缺失：延迟、吞吐、P50/P99、冷/热缓存是不同的数；没有基线就无法定义 1e6。
2. 物理下限：1s ÷ 1e6 = 1µs。一次同城网络 RTT 约 5–20ms，是目标的 5,000–20,000 倍；134KB 数据即使 1Tbps 链路也要约 1µs 纯传输，且光在光纤中 200km 就要 1ms。
3. 模型下限：单次 LLM 调用的排队+推理通常 ≥10ms，代码侧不可压缩。
4. 礼貌约束：抓取被设计为同 host 至少 2.2s 间隔；提速 1e6 倍等同于对目标站点发起攻击，明确不做。
5. 真实可达：首屏 2–3×、抓取 3–4.5×、分类 2.5–3.5×；三者叠加也远小于 10×。建议把目标改写为「首屏 ≤0.9s、抓取 ≤70s、分类吞吐 ≥3×」这类 SLO。

## 5. 需要用户拍板的能力取舍（可换 50%）

| 决策 | 可省 | 代价 |
| --- | ---: | --- |
| 删除 `bootstrap_tags` 手工建标签工具 | ~153 行 | 失去「从抽样标题重建标签表」的手动入口 |
| 删除旧版本机收藏抽屉/导入（只保留站点收藏） | ~300 行（含 CSS） | 旧 localStorage 收藏不能再导出/清空；与用户此前「旧收藏保留」的要求冲突 |
| 放弃掘金 Playwright 详情抓取（13 个源） | ~250 行 | 掘金文章只剩列表标题，无 intro/outline |
| 6 个站点专属适配器合并为通用配置解析 | ~350 行 | 美团/得物/蚂蚁/阿里云/腾讯/混元的解析质量可能下降 |
| 改用 Tailwind/工具类 CSS | 最多 ~600 行 CSS | 新增依赖，全站样式重写，需完整视觉回归 |
| 精简 `articles.json` 字段（`agent_reason`、`agent_confidence`、`robots_exception` 等） | ~50 行代码 + 数据体积 | 改变数据结构，报告/排障信息减少 |

只有同时采纳前四项 + CSS 重写，才接近 50%；单独任何一项都不够。

## 6. 分阶段执行计划

### P0 无损清理（本次已执行）

范围：删除确认未引用的函数/import/样式；取消跟踪已忽略的 `web/dist/`；新增本方案文档。
不做：任何行为、数据结构、抓取策略、分类逻辑改动。

验收：
- `python3 -m compileall -q crawler` 通过；crawler 全模块可导入。
- `python3 -m unittest discover -s tests -t .` 15/15 通过。
- `cd web && npm run build` 通过；`docs/` 与构建产物一致。
- `data/articles.json` 仍为 377 篇、无 `favorite` 键、与 `docs/data/articles.json` 完全一致。
- 未触发真实抓取或模型调用。

### P1 后端合并重构（已执行，提交 `bd8ff18`）

范围：站点注册表统一、详情抽取单入口、`classify`+`tags_admin` 合并、`fetch` 重试内核、workflow 复用、条件请求缓存。

验收：
- 用录制的 HTML fixture 离线跑 28 个源，输出字段与当前版本逐条一致（除时间戳）。
- `python -m crawler.run --dry-run` 不写数据、不访问网络也能通过 fixture 模式。
- 377 篇数据零丢失、字段不变；15 个既有测试 + 新增金样测试全绿。
- 抓取墙钟目标 ≤70s（需一次授权后的真实运行验证）。

### P2 前端瘦身（已执行，提交见本文件所在提交）

范围：数据拆分为「索引 + 详情」、组件/hook 收敛、CSS 去重与工具类、缓存策略。

验收：
- 构建产物 JS gzip ≤65KB、CSS gzip ≤4KB；首屏传输 ≤100KB gzip。
- 关键操作可用：公司/主题/收藏筛选、搜索、排序、卡片收藏→待提交→提交 Issue、旧收藏导入、主题页、贴链接页。
- 377 篇数据与标签完全不变；桌面 1440 与移动 390 截图对比无布局回归。

## 7. P0 执行记录

| 项目 | 变更 | 行数/体积 |
| --- | --- | ---: |
| 删除 `extract.select_text` | 无引用 | −7 |
| 删除 `util.strip_html` | 无引用 | −4 |
| 删除 `fetch.quiet_html`（连带 `clean_text` import） | 无引用 | −2 / −1 |
| 删除未使用 import（`re`、`sys`、`Path`、`headings_from_markdown`） | 静态检查确认 | −4 |
| 删除 `.card-summary` 样式 | JSX 无引用 | −11 |
| 取消跟踪 `web/dist/` | `.gitignore` 已忽略的构建产物 | −7 文件 / 656KB（仓库） |
| 两个 workflow 增加 `docs/optimization-plan.md` 保留步骤 | 防止 `rm -rf docs` 删除本方案 | +12（YAML） |
| 新增 `docs/optimization-plan.md` | 本文档 | +本文件 |

合计：源码净减约 **20 行**（32 行删除 − 12 行保留逻辑），仓库减 **656KB** 构建产物；CSS raw 26,411→26,243（−168B），gzip 6,246→6,239（−7B）。

## 8. P1/P2 执行记录（2026-12-12）

### P1 后端合并（提交 `bd8ff18`）

- 新增 `crawler/sites.py` 作为站点适配器统一入口；`sources.enrich_candidate`、`url_ingest.ingest_url`、`backfill_context.fetch_detail` 三条详情路径合并到 `sites.fetch_detail`，保留每站 referer/headers/selector/Playwright 参数。
- `fetch.PoliteClient` 支持跨 host 并发、同 host 2.2s 间隔、If-Modified-Since/ETag 条件请求；`run.crawl_all` 按 host 调度，`config/sources.json` 新增 `defaults.concurrency=5` 与可恢复的 `skip_sources`。
- `bootstrap_tags` 复用 `classify.chat_json` 与 `tags_admin.build_topic`，脚本入口保留。
- 离线金样：6 个站点 adapter + 通用单链接 + 微信单篇，字段与生产数据一致；`tests/test_sites.py` 5 项、全量 20/20 通过。
- 抓取墙钟未实测：本阶段明确禁止真实抓取；本地调度模拟验证同 host 串行、跨 host 并行，条件请求返回 304。**≤70s 目标仍待在授权后的真实运行中确认。**

### P2 前端瘦身（本提交）

- 路由级懒加载：`SubmitPage`、`TopicsPage`、`FavoritesDrawer` 独立 chunk；首屏只加载首页必需代码。
- 数据拆分：`data/articles.json` 保持原样（377 篇、字段不变），构建时生成 `articles-index.json`（卡片字段）与 `articles-details.json`（intro/outline）；首屏只取索引，详情在 idle / hover / 展开 / 搜索时加载。字段逐项语义对比由 `tests/test_web_data_split.py` 覆盖。
- 小 JSON 合并：tags/sources/report/tags-history 合并为 `site-meta.json`，首屏请求由 8 降到 5。
- 重复访问：索引、详情、站点元数据写入带数据版本号的 localStorage，SWR 先渲染缓存再后台校验；数据请求保持 `no-cache` 以尽快看到 Issue 同步结果。
- CSS：审计 119 个类名均有引用；删除一条无效果的 `linear-gradient(transparent, transparent)` 声明。构建产物类名集合前后一致。
- 功能验证：`tests/ui_matrix.py` 用 Playwright Chromium 对构建产物执行 36 项点击检查，全部通过（公司/主题/搜索/收藏→待提交→Issue 链接/刷新持久化/大纲/贴链接/微信提示/主题页/抽屉/懒加载 chunk）。

| 指标 | P2 前 | P2 后 | 变化 |
| --- | ---: | ---: | ---: |
| 首屏 gzip（HTML+JS+CSS+索引+meta） | 234,685B（229.2KiB） | 163,572B（159.7KiB） | −30.3% |
| 首屏请求数 | 8 | 5 | −3 |
| 主 JS gzip | 80,135B | 77,850B | −2.8% |
| CSS gzip | 6,239B | 6,200B | −0.6% |
| 首屏数据 gzip | 136,816B（完整 articles.json） | 73,562B 索引 + 5,310B meta | −42.4% |
| 详情文件（按需） | 无 | 88,175B gzip | 冷启动全量访问 +88KB |

未达标项（不牺牲功能的前提下无法再降）：

- 首屏 159.7KiB，未到 ≤100KiB；主 JS 77.85KiB，未到 ≤65KiB；CSS 6.2KiB，未到 ≤4KiB。
- 原因是 React 19 运行时约占主 JS 绝大部分，剩余数据仍含 377 篇标题/URL/摘要/日期；继续压缩只能删卡片摘要、搜索字段或换框架，属于功能/技术栈取舍，需用户确认。
- 冷启动若等到 idle 详情加载完成，总传输约 251.7KB，比拆分前多约 17KB；换来首屏更快。重复访问走 localStorage，不再重复下载。
- GitHub Pages / EdgeOne 的响应头无法由仓库控制；本次缓存不依赖 `immutable` 响应头。
