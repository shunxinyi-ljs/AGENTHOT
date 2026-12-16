# AGENTHOT

> 把大厂 Agent 实践烧成一锅热点。

AGENTHOT 是一个个人向的「国内大厂 Agent 技术文章」聚合站：静态前端 + JSON 数据集 + GitHub Actions 定时抓取，零服务器。线上由 GitHub Pages（main 分支 `/docs`）托管，可选 EdgeOne Pages 与 Cloudflare Worker（定时兜底 + 写入代理）。只保存标题、发布时间、原文链接、首段摘录、摘要与 h2/h3 大纲，不保存正文。

![AGENTHOT 首页](screenshots/home.png)

线上站点：<https://shunxinyi-ljs.github.io/AGENTHOT/>

## 功能

- **文章流**：卡片展示公司、标题、首段、发布时间、来源、主题标签、章节大纲与收藏 / 删除操作。
- **筛选**：公司单选、主题多选（含按需出现的「待分类」「待补全」）、全文关键词搜索、发布时间 / 收录时间排序。
- **收藏**：收藏状态保存在 `data/articles.json` 的 `favorite` 布尔字段，随站点发布，手机和电脑看到同一批收藏。右上角「收藏」按钮旁数字为收藏量，点开「我的收藏」抽屉（桌面两列紧凑卡片、手机单列）。顶部「同步设置」可填写 Worker 地址与同步口令 `SYNC_KEY`：配置后点卡片「收藏 / 取消收藏」或确认「删除」会直接调用 `POST /sync` 触发 `quick-sync.yml`，约 1 分钟后站点与所有设备更新；未配置或请求失败时保留待提交队列，用「提交收藏 / 提交删除」生成 GitHub Issue 兜底。旧版本机收藏会以横幅提示导入待提交队列，不会自动提交。
- **删除**：确认后立即隐藏并写入待提交删除；未配置 Worker 时用「提交删除」生成 GitHub Issue（单次最多 200 条）。服务端从 `data/articles.json` 移除并写入 `data/deleted.json` 墓碑（按 id 与归一化 URL 匹配），后续抓取、单链接入库和前端构建都会过滤，避免文章复活。
- **贴链接**：无需登录或 token，生成预填内容的 GitHub Issue；Issue 触发 Actions 抓取并入库。
- **自动更新**：GitHub Actions 每天 08:00 / 09:00 / 10:00 / 11:00（北京时间）尝试抓取、构建并提交 `docs/` 到 GitHub Pages；当天成功后自动跳过后续时间点。可选 EdgeOne Pages 部署和 Cloudflare Worker 定时兜底。
- **LLM-only 分类**：主题与 Agent 相关性全部由模型判定，只能使用 `config/tags.json` 内的标签；模型不可用时标为待分类，不做关键词猜测。

## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | Vite 6 + React 19，hash 路由，无后端 |
| 数据 | `data/articles.json` 静态 JSON；构建时拆成 `articles-index.json`（卡片字段）、`articles-details.json`（首段 / 大纲，按需加载）与 `site-meta.json`（标签、公司色、抓取报告）；构建时按 `data/deleted.json` 过滤墓碑 |
| 爬虫 | Python 3.12 + requests + BeautifulSoup + Playwright（混元、掘金 JS 页面） |
| 自动化 | GitHub Actions（定时抓取 / Issue 补录 / 收藏与删除同步）+ GitHub Pages（main `/docs`）+ 可选 EdgeOne Pages + 可选 Cloudflare Worker（`POST /sync` 与定时兜底） |

## 项目结构

```text
AGENTHOT/
├── config/
│   ├── sources.json          # 源、公司色、过滤词、窗口、并发、限速、跳过/放弃源
│   ├── tags.json             # 唯一标签表（LLM 只能输出表内标签）
│   └── tag-overrides.json    # URL / 标题 hash 强制标签
├── crawler/
│   ├── run.py                # CLI：全量抓取 / 单 URL 入库
│   ├── crawl_state.py        # 每日抓取幂等标记与增量窗口
│   ├── sources.py            # 各站列表 adapter 与详情补全
│   ├── sites.py              # 统一站点详情解析规则
│   ├── fetch.py              # robots、限速、重试、条件请求、Playwright
│   ├── extract.py            # h2/h3、RSS、meta、腾讯 __NEXT_DATA__
│   ├── classify.py           # OpenAI 兼容两段式分类 + Agent 判定
│   ├── tags_admin.py         # 自动新增 / 合并主题并记录历史
│   ├── bootstrap_tags.py     # 抽样标题让 LLM 提议粗粒度主题
│   ├── store.py              # 去重、增量合并、统计、字段裁剪
│   ├── url_ingest.py         # Issue 单链接入库
│   ├── favorites.py          # `favorite` 字段收藏同步（Issue）
│   ├── deleted.py            # 永久删除与 `deleted.json` 墓碑
│   ├── quick_sync.py         # Worker 触发的收藏 / 删除快速同步
│   └── backfill_context.py   # 短上下文文章首段 / 摘要 / 大纲回填
├── data/
│   ├── articles.json         # 文章数据集
│   ├── deleted.json          # 删除墓碑
│   ├── last-crawl.json       # 最近成功抓取日期 / 时间
│   ├── crawl-report.json     # 最近一次抓取报告
│   ├── http-cache.json       # 列表页条件请求缓存（ETag / Last-Modified）
│   └── tags-history.json     # 主题新增 / 合并历史
├── deploy/
│   └── cron-worker/          # 可选 Cloudflare Worker：定时兜底 + `POST /sync`
├── docs/                     # GitHub Pages 构建产物（main 分支 /docs）
├── tests/
│   ├── test_*.py             # 88 项 unittest（含调用 Worker 测试的 test_worker_sync.py）
│   ├── worker_sync.test.mjs  # 8 项 Worker Node 测试
│   └── ui_matrix.py          # Playwright 功能点击矩阵（89 项检查）
├── web/
│   ├── src/                  # React 页面与组件
│   ├── scripts/sync-data.mjs # 同步 JSON 并拆分索引 / 详情 / site-meta
│   ├── scripts/build-articles.mjs
│   ├── scripts/build-site-meta.mjs
│   └── .env.example          # VITE_GITHUB_REPO
├── .github/workflows/
│   ├── crawl-deploy.yml      # 定时抓取 + 构建 + 提交 docs + 可选 EdgeOne 部署
│   ├── favorites.yml         # Issue 触发收藏同步
│   ├── deleted.yml           # Issue 触发永久删除
│   ├── quick-sync.yml        # Worker 触发收藏 / 删除快速同步
│   └── ingest-issue.yml      # Issue 触发单链接入库
├── screenshots/              # 首页 / 贴链接页 / 移动端截图
├── FEATURE-MATRIX.md         # 功能点击矩阵
└── README.md
```

## 本地运行

要求：Python 3.12+、Node 22+。以下命令均在项目根目录执行。

### 1. 安装爬虫依赖

```bash
python -m pip install -r crawler/requirements.txt
python -m playwright install chromium
```

Playwright 只用于腾讯混元、掘金等 JS 渲染页面；不跑这些源时可以跳过浏览器安装。

### 2. 抓取数据

```bash
# 全量抓取所有启用源（增量合并，不会重复；--llm 默认 auto）
python -m crawler.run

# 只跑指定源
python -m crawler.run --sources meituan_tech,infoq_feed

# 单链接入库（Issue 流程使用）
python -m crawler.run --url "https://tech.meituan.com/2026/12/10/Agent-Ontology-in-meituan.html"

# 调试：不写文件 / 不抓详情 / 限制每源条数
python -m crawler.run --dry-run --no-detail --max-per-source 5
```

抓取结果写入 `data/articles.json`，运行报告写入 `data/crawl-report.json`；单个源失败只会记为 `error` 并继续跑其他源。定时任务成功后由 `python -m crawler.crawl_state mark` 写入 `data/last-crawl.json`。抓取时会过滤 `data/deleted.json` 墓碑，已删除文章不会重新收录。

### 3. 开发 / 构建前端

```bash
cd web
cp .env.example .env          # 改成你的 GitHub 用户名/仓库名
npm install
npm run dev                   # http://localhost:5173
npm run build                 # 输出 web/dist
npm run preview               # 预览构建结果
```

`VITE_GITHUB_REPO` 只影响「贴链接」页、收藏与删除生成的 Issue 地址，默认值为 `shunxinyi-ljs/AGENTHOT`。GitHub Actions 构建时会自动注入 `${{ github.repository }}`，fork 后无需改代码。Worker 地址与同步口令不写进代码，在站点顶部「同步设置」里保存到浏览器 localStorage，部署说明见 `deploy/cron-worker/README.md`。

### 4. 测试

```bash
# Python 单元测试（88 项，含调用 Worker Node 测试的 test_worker_sync.py）
python3 -m unittest discover -s tests -t .

# Worker 测试（8 项，需 Node 20+）
node --test tests/worker_sync.test.mjs

# 浏览器功能点击矩阵（当前数据下 89 项检查；需先构建并安装 Playwright Chromium）
cd web && npm run build && cd ..
python3 tests/ui_matrix.py --dist web/dist
```

## 数据格式

`data/articles.json` 是数组，每条记录：

```json
{
  "id": "57e77f2880aa61df",
  "company": "美团",
  "source": "美团技术团队",
  "account": "",
  "title": "Agent 评测体系的构建与实践",
  "url": "https://tech.meituan.com/2026/12/10/agent-eval.html",
  "published_at": "2026-12-10T10:00:00+08:00",
  "intro": "介绍评测集、自动评分与人工复核的工程实践。",
  "outline": ["背景", "评测集设计", "线上效果"],
  "summary": "介绍评测集、自动评分与人工复核的工程实践。",
  "tags": ["agent评测", "RAG与记忆"],
  "tag_status": "done",
  "is_agent": true,
  "agent_confidence": 0.92,
  "agent_reason": "介绍 Agent 评测体系与工程实践",
  "robots_exception": false,
  "manual_status": "",
  "collected_at": "2026-12-13T00:15:14+08:00",
  "favorite": false
}
```

| 字段 | 说明 |
| --- | --- |
| `id` | URL 归一化后的 SHA-1 前 16 位，用于去重 |
| `company` | 公司 / 组织 |
| `source` | 具体来源名称 |
| `account` | 微信公众号名（微信来源或单条入库时填写，可为空） |
| `title` | 文章标题 |
| `url` | 归一化后的原文链接（去掉跟踪参数） |
| `published_at` | ISO 8601；无法识别时可能为 `null` |
| `intro` | 首段摘录（入库时一般截取 ≤300 字，可能为空） |
| `outline` | 最多 30 个 h2/h3 标题，不含正文 |
| `summary` | 页面 meta description 或首段摘要，可能为空 |
| `tags` | 主题数组，来自 `config/tags.json` 枚举；模型按内容判断，入库时每篇最多保留 3 个 |
| `tag_status` | `done` / `pending_relevance` / `pending_tag` / `tip`（兼容旧数据 `pending`） |
| `is_agent` | 相关性闸门结果：`true` / `false` / `null`（待判断）；`false` 保留数据但前端不展示 |
| `agent_confidence` | 相关性闸门置信度 0-1（可能为空） |
| `agent_reason` | 相关性判断理由，最多 120 字 |
| `confidence` | 仅标题级信息打标时写 `low`，缺省视为普通；前端不展示、不参与筛选 |
| `relevance_confidence` | 仅标题级信息判断相关性时写 `low`，便于人工复核被隐藏的文章 |
| `robots_exception` | 是否为微信单条入库例外（`true` / `false`） |
| `manual_status` | 单条入库状态（`parsed` / `tip`），普通抓取为空 |
| `collected_at` | 首次收录时间 |
| `favorite` | 是否收藏（`true` / `false`），独立于 `tags` |

- `data/deleted.json`：删除墓碑数组，每条为 `{id, url, title, deleted_at}`；抓取、单链接入库和前端构建按 id 与归一化 URL 过滤。
- `data/last-crawl.json`：`last_success_date`、`last_success_at`（北京时间），定时任务还会记录 `run_id` / `run_url`；用于当天幂等与增量窗口。
- `data/http-cache.json`：列表页的 `ETag` / `Last-Modified` 条件请求缓存。
- `data/tags-history.json`：主题新增 / 合并历史记录。

抓取窗口优先使用 `data/last-crawl.json` 的 `last_success_at` 往前 48 小时作为下界，且不会早于 `config/sources.json` 的 `window.since`；无成功记录时按 `window.since` 全量回填。时间比较按 `published_at` 的实际时间（含时区）进行。

## 配置说明

### 抓取源 `config/sources.json`

- `sources[]`：启用的源，包含 `id / name / company / adapter / url / headers` 等。
- `skip_sources`：按 `until` 日期临时跳过的源及原因，用于长期无更新的掘金账号。
- `disabled_sources[]`：探测后放弃的源及原因，仅作记录，不参与抓取。
- `skipped_sources[]`：官网博客等实测不可用入口的记录，会同步写入抓取报告。
- `defaults.min_delay_sec`：同 host 请求间隔，默认 **2.2s**；`defaults.concurrency`：跨 host 并发 worker 数，默认 **5**。
- `defaults.max_pages_per_run`：每源最多翻页数（源配置的 `max_pages` 可覆盖）。
- `filters.marketing_title_patterns` / `exclude_title_patterns`：过滤营销、SEO、招聘等标题。
- `official_accounts.aliyun`：阿里云开发者社区只收官方号白名单。
- `companies[]`：前端公司颜色。

现有 adapter 类型：`meituan`、`dewu`、`antling`、`hunyuan`、`aliyun_feed`、`tencent_community`、`infoq`、`wechat_rss`、`juejin`。新增源时在 `crawler/sources.py` 实现 adapter，并在需要统一详情解析时同步 `crawler/sites.py`。

### 主题 `config/tags.json`

`config/tags.json` 是唯一标签表，当前 11 个领域标签：

`data-agent`、`coding-agent`、`infra`、`agent评测`、`RAG与记忆`、`工具调用与MCP`、`多智能体`、`产品与落地`、`模型与推理`、`多模态与具身`、`推荐系统`。

- 模型只能输出表内标签，规则打标已删除。`protected_tags` 仍保留「我的收藏」，仅用于禁止模型把它输出成主题标签；收藏实际存于 `favorite` 字段，不是主题标签。
- `config/tag-overrides.json` 按 URL 或标题 hash（`sha1(title_key)[:16]`）强制指定标签，优先级高于模型；命中后强制 `is_agent=true`、`tag_status=done`。
- 分类提示词不设固定标签数量，但写入 `data/articles.json` 时每篇最多保留 3 个标签（`crawler/store.py`）；同类概念合并成一个标签，不要拆到过细，也不要一个标签包住全部。
- 每轮分类成功后，如待归类（`is_agent=true` 且无标签）文章中出现现有标签覆盖不了的同类概念，允许由 `crawler/tags_admin.py` 新增 1 个 2-8 字粗粒度标签或合并同义标签，不设篇数门槛；禁止「其他/综合」等兜底标签。
- 增补/合并写入 `data/tags-history.json` 留档；站内不单独提供主题页，直接用首页的主题筛选；旧 `#/topics` 与 `/topics/` 链接自动跳回首页。

### LLM 分类

分类器读取三个环境变量，兼容 OpenAI Chat Completions 接口：

```bash
export OPENAI_BASE_URL="https://api.openai.com/v1"
export OPENAI_API_KEY="sk-..."
export OPENAI_MODEL="gpt-4.1-mini"

# 1) 可选：抽样标题，让模型提议粗粒度主题，覆盖 config/tags.json
python -m crawler.bootstrap_tags
# 或从各源列表实时采样（不依赖已有数据）
python -m crawler.bootstrap_tags --from-sources --limit 100

# 2) 两段式分类：相关性闸门（默认每批 14 篇）→ 主题标签（默认每批 9 篇）
python -m crawler.run --llm on
```

- 分类分两段，均只走模型，不做关键词打标：
  1. 相关性闸门：只输出 `is_agent`、`confidence` 和一句理由，默认每批 14 篇；不相关文章不写标签、前端不展示但保留数据，结果写入 `is_agent`、`agent_confidence`、`agent_reason`。
  2. 主题标签：只对通过闸门的文章，用标题 + 首段 + 摘要 / 大纲从 `config/tags.json` 选择贴合的标签，默认每批 9 篇；入库时每篇最多保留 3 个。
- 两段都要求结合标题与首段内容判断，不得仅凭标题关键词下结论；首段与标题冲突时以首段语义为准。首段用于分类时最多取 500 字，展示长度不变。
- 首段 / 摘要 / 大纲合计不足 80 字时不跳过：把标题、公司 / 来源、域名（有摘要 / 大纲也带上）送模型，并在**该次请求项**中标注 `context=title_only`，要求给出 1-3 个最贴近的现有主题；只有确实无法归类时才允许空数组，空结果会留在 `pending_tag` 下次重试。此类结果仍写 `confidence=low`（缺省即 normal），仅内部记录；低置信判为非 Agent 的文章仍隐藏，但记录 `relevance_confidence=low` 便于复核。
- 未配置 key / model 或接口失败时，第一段标 `tag_status=pending_relevance`，第二段标 `pending_tag`，不写任何标签；下次运行只重试失败的那一段，已成功的文章不会重复调用模型。此前因缺首段而待分类的文章会在下次运行自动重试，也可手动触发一次：`gh workflow run crawl-deploy.yml --repo shunxinyi-ljs/AGENTHOT --ref main`。
- 报告中的 `classification_stats` 分别记录 `relevance_batches/relevance_ok/relevance_failed`、`tag_batches/tag_ok/tag_failed`、两段各自的文章成功 / 失败数，以及 `low_context_relevance/low_context_tags/low_confidence_tags/relevance_confidence_low` 等低置信统计。
- `OPENAI_BASE_URL` 可填 `https://host/v1`、`https://host` 或完整 `.../chat/completions`。

## 部署到 GitHub Pages（可选 EdgeOne Pages）

### 1. 打开 Actions 写权限

仓库 **Settings → Actions → General → Workflow permissions** 选择 **Read and write permissions**。定时任务与 Issue 同步需要提交更新后的 `data/` 与 `docs/`。

### 2. 配置 Secrets / Variables

| 名称 | 类型 | 必填 | 用途 |
| --- | --- | --- | --- |
| `OPENAI_BASE_URL` | Secret | 否 | OpenAI 兼容接口地址 |
| `OPENAI_API_KEY` | Secret | 否 | 模型 key；不填则全部标记待分类 |
| `OPENAI_MODEL` | Secret | 否 | 模型名 |
| `EDGEONE_API_TOKEN` | Secret | 否 | EdgeOne Pages 部署 token；不填则跳过部署 |
| `EDGEONE_PROJECT_NAME` | Variable | 否 | EdgeOne 项目名，默认 `agenthot` |

Cloudflare Worker 使用的 `GITHUB_TOKEN`、`SYNC_KEY` 只配置在 Cloudflare Secret，不放进 GitHub 仓库。

### 3. GitHub Pages

仓库 **Settings → Pages → Source** 选择 **Deploy from a branch**：分支 `main`，目录 `/docs`。`crawl-deploy.yml`、`favorites.yml`、`deleted.yml`、`quick-sync.yml` 在构建后重建并提交 `docs/`；`ingest-issue.yml` 直接运行数据脚本更新 `docs/data/`。前端使用 hash 路由（`#/submit`），静态托管无需额外的 SPA fallback 配置。

### 4. EdgeOne Pages（可选）

未配置 `EDGEONE_API_TOKEN` 时所有 workflow 跳过部署但仍照常提交数据和 `docs/`。如需额外部署到 EdgeOne Pages：

1. 在 EdgeOne 控制台创建 Pages 项目（项目名与 `EDGEONE_PROJECT_NAME` 一致）。
2. 在账号 / 项目设置中生成有部署权限的 API Token，写入仓库 Secret `EDGEONE_API_TOKEN`。
3. 在 EdgeOne 页面设置环境变量 `EDGEONE_PROJECT_NAME`（或使用默认值 `agenthot`）。
4. 本地可先手动发布确认：

```bash
npm install -g edgeone
cd web && npm run build && cd ..
edgeone makers deploy ./web/dist -n agenthot -t "<EDGEONE_API_TOKEN>" -e production
```

### 5. 定时任务与工作流

`crawl-deploy.yml`：

- `cron: '0 0,1,2,3 * * *'`（UTC）= 北京时间每天 **08:00 / 09:00 / 10:00 / 11:00**，失败后由后面的时间点自动重试。
- 当天幂等：guard job 读取 `data/last-crawl.json`，如果北京时间当天已成功抓取则直接跳过；`workflow_dispatch` 勾选 `force` 可强制重跑。抓取失败不会写状态，后续时间点继续重试。
- 也支持手动 `workflow_dispatch`。
- 流程：guard 检查 → 安装依赖 → 抓取（`--llm auto`）→ 记录成功日期 → 写 Step Summary → `npm ci && npm run build` → 重建 `docs/` → 提交数据与 `docs/` → 可选 EdgeOne 部署。
- 抓取窗口按 `last-crawl.json` 的 `last_success_at` 往前 48 小时与 `window.since` 取较晚者，已删除文章不会复活。
- 工作流级 `concurrency: agenthot-crawl` 合并重复外部 dispatch；实际写入的 job 与 Issue 流程、`quick-sync.yml` 共用 job 级 `concurrency: agenthot-data`（`cancel-in-progress: false`），串行写入数据；未命中正文标记的 Issue job 会跳过，不占用并发组。
- 可选的 Cloudflare Worker 外部兜底见 `deploy/cron-worker/`，在北京时间 08:05 / 08:35 额外触发 `crawl-deploy.yml`，同样受当天幂等保护。

首次部署建议在 Actions 页面手动跑一次，确认抓取、提交、`docs/` 构建与 Pages 更新都正常。

## Issue 补录流程

「贴链接」页生成的 Issue 正文包含一行隐藏标记：

```html
<!-- AGENTHOT_URL: https://example.com/article -->
```

`.github/workflows/ingest-issue.yml` 在 Issue `opened` / `edited` 且正文含 `AGENTHOT_URL:` 时：

1. 从正文提取 `AGENTHOT_URL:` 后的第一个 http(s) 链接；可选 `AGENTHOT_TITLE:` 作为解析失败时的标题，未填写时使用 Issue 标题。
2. 运行 `python -m crawler.run --url "<链接>" --title "<标题>" --llm auto`，抓取标题、发布时间、首段与 h2/h3；若链接命中 `data/deleted.json` 墓碑，会拒绝重新收录。
3. 成功则提交 `data/articles.json`、`data/crawl-report.json`，并用 `web/scripts/build-articles.mjs`、`build-site-meta.mjs` 更新 `docs/data/`（不做完整前端构建），在 Issue 下评论标题、公众号、公司、发布时间、主题、状态、链接与当前总数；失败则评论错误原因，不写入数据。
4. 同一链接重复提交会按 URL hash 去重，不会产生重复文章。

微信链接按「手动单条例外」处理：只对该 Issue 里的这一条 URL 做一次 GET（正常 UA，不递归、不跟随列表页、不批量），从 `#js_content` 取第一个可用 `<p>` 作为 `intro`（≤300 字），只保存标题 / 公众号 / 时间 / 首段，不保存全文；记录 `source=manual`、`account`、`robots_exception=true`。若被风控拦截，则用 Issue 标题兜底并写入 `tag_status=tip`。

- Issue 流程面向零散补录，不要用于批量灌入或压测。

## 收藏、删除与 Worker 同步

- **站点「同步设置」**：顶部按钮打开对话框，保存 Worker 地址和 `SYNC_KEY` 到 localStorage（`agenthot:sync-config:v1`）。配置后收藏 / 取消收藏 / 删除会直接 `POST <Worker 地址>/sync`，请求头带 `X-Sync-Key`，请求体为 `{"action":"favorite_add|favorite_remove|delete","ids":["16 位十六进制 id"]}`，20 秒超时；收藏采用乐观更新，失败会回滚显示并保留待提交队列。
- **Worker `POST /sync`**：允许来源为正式站点 `https://shunxinyi-ljs.github.io` 和本地 `localhost` / `127.0.0.1`；校验口令与请求体，`favorite_add` / `favorite_remove` 最多 500 个 id，`delete` 最多 200 个 id；成功后以 `ref=main` 触发 `quick-sync.yml` 并返回 `202`。未配置 `SYNC_KEY` 返回 `503`，口令缺失或错误返回 `401`，触发失败返回通用 `502`。Worker 代码与部署步骤见 `deploy/cron-worker/README.md`。
- **`quick-sync.yml`**：由 Worker `workflow_dispatch` 触发，运行 `python -m crawler.quick_sync --action ... --ids ...`；收藏类动作更新 `favorite` 字段，`delete` 移除文章并写入 `data/deleted.json`。仅在有变更时重建 `docs/` 并提交 `data/articles.json`、`data/deleted.json`、`docs/`，与抓取共享 `agenthot-data` 并发组。
- **Issue 兜底（收藏）**：未配置同步或 Worker 请求失败时，点「提交收藏」生成含 `<!-- favorites-sync -->` 的 Issue，正文为 `add: id,...` / `remove: id,...`（每条最多 500 个 id）。`favorites.yml` 运行 `crawler.favorites` 更新 `favorite` 字段、重建 `docs/`、评论并关闭 Issue。
- **Issue 兜底（删除）**：点「提交删除」生成含 `<!-- deleted-sync -->` 的 Issue，正文为 `delete: id,...`（单次最多 200 条）。`deleted.yml` 运行 `crawler.deleted` 移除文章、写入 `data/deleted.json` 墓碑（同时处理同归一化 URL 的重复记录）、重建 `docs/`、评论并关闭 Issue。重复或未知 id 不会产生额外变更。

## 抓取源状态

当前 `config/sources.json` 启用 **28 个源**（9 类适配器）：7 个站点源 + 8 个 wechat2rss 技术号 + 13 个掘金企业号。另有 5 个掘金账号通过 `skip_sources` 暂时跳过，`disabled_sources` 10 条，`skipped_sources` 13 条。

| 来源 / 适配器 | 数量 | 说明 |
| --- | ---: | --- |
| 美团技术团队 | 1 | RSS + 全站归档，详情页 `.vp-page-content` |
| 得物技术 | 1 | Nuxt SSR 列表，详情 `#articleCont` |
| 蚂蚁百灵 Ling 博客 | 1 | 文章为微信链接，robots 不抓详情 |
| 腾讯混元研究博客 | 1 | 卡片无 a 标签，Playwright 点击取 URL 与大纲 |
| 阿里云开发者社区 | 1 | 10 页列表，只收官方号白名单并过滤营销 / SEO 标题 |
| 腾讯云开发者社区 | 1 | 需 `Referer` + `Accept: */*`，详情取 `__NEXT_DATA__` |
| InfoQ 中文站 RSS | 1 | RSS 列表 + 详情 meta 摘要；部分文章无 h2/h3 |
| wechat2rss 技术号 | 8 | 字节、哔哩哔哩、阿里技术、阿里云开发者、阿里巴巴中间件、腾讯技术工程、小米技术、爱奇艺技术产品团队；只解析 feed 内字段（标题 / 时间 / 链接 / 摘要与 content 大纲），不抓微信详情页 |
| 掘金企业号 | 13 | 快手、小红书、携程、滴滴、京东云、京东零售、网易智企云信、网易伏羲、百度 Geek 说、蚂蚁技术研究院、支付宝体验科技、字节跳动技术团队、哔哩哔哩技术；公开接口匿名可读；5 个长期无更新账号由 `skip_sources` 跳过 |

最近一次抓取报告（`data/crawl-report.json`，2026-12-16 00:03 北京时间，增量窗口自 2026-12-13 00:03 起）无失败源，状态汇总：

| 来源 | 最近状态 | 抓取 / 保留 | 说明 |
| --- | --- | ---: | --- |
| 美团技术团队 | empty | 667 / 0 | 增量窗口内无新增 |
| 得物技术 | empty | 30 / 0 | 增量窗口内无新增 |
| 蚂蚁百灵 Ling 博客 | not_modified | 0 / 0 | 条件请求返回 304，列表未变更 |
| 腾讯混元研究博客 | empty | 4 / 0 | 增量窗口内无新增 |
| 阿里云开发者社区 | ok | 5 / 5 | 仅官方号白名单 |
| 腾讯云开发者社区 | ok | 10 / 7 | 详情大纲 7 条 |
| InfoQ 中文站 RSS | ok | 20 / 20 | 详情大纲 11 条 |
| wechat2rss（8 个） | 3 ok / 5 not_modified | 60 / 6 | 字节、腾讯技术工程、阿里巴巴中间件各保留 2；其余 5 个 304 |
| 掘金（13 个） | 8 empty / 5 skipped | 各 10-20 / 0 | 8 个窗口内无新增，5 个配置跳过 |

当前 `data/articles.json` 共 **431 篇**（最新报告 `stats.total` 为 441 篇，之后经 Issue 永久删除 10 篇，墓碑见 `data/deleted.json`）；`docs/data/articles-index.json` 与 `docs/data/articles-details.json` 构建时已按墓碑过滤，均为 431 条。最新报告 `tag_support` 显示 11 个主题均有 3 篇以上文章。

未接入渠道：`disabled_sources` 记录火山引擎、字节官网、百度开发者中心、阿里云官方博客、通义 Qwen Blog、京东云社区、网易数帆、滴滴官网博客、CSDN / 知乎、搜狗微信等探测后放弃的入口；`skipped_sources` 记录官网技术博客等实测不可用入口（DNS 失败、停更、无日期列表等），并随报告同步。CSDN、知乎、51CTO 匿名访问分别返回 521、登录跳转、567。

外站改版可能导致某次抓取 `empty` 或 `error`；报告会保留原因，其他源继续执行，不会阻塞整轮任务。

## 合规与限制

- 只读公开页面，常规抓取遵循各站 `robots.txt`；`mp.weixin.qq.com` 不使用抓取源绕过，唯一例外是「贴链接」单条入库：仅对该 Issue 中的一条 URL 做一次 GET 并标记 `robots_exception=true`，不递归、不批量。
- 同 host 请求间隔 ≥2.2s，跨 host 并发受 `defaults.concurrency` 限制，带超时与有限重试，不压测。
- 只保存标题、发布时间、原文 URL、首段摘录、摘要与 h2/h3 大纲，**不保存正文**；原文版权归各作者与平台。
- 微信生态来源只解析 wechat2rss 公开 feed 的内容，常规抓取不访问微信正文页。
- 阿里云社区只保留官方号白名单，并过滤营销 / SEO 标题。
- 抓取结果受页面结构、登录墙、地域风控影响；失败源会在报告中标注，不保证每次全量成功。
- 未配置 LLM 或模型不可用时，文章标记「待分类」，不会生成猜测标签；模型恢复后自动重试。
- 删除不可恢复；删除会写入 `data/deleted.json` 墓碑并阻止后续抓取复活。
- 本站为个人聚合与检索用途，删除 / 更正请求可通过站点删除按钮或仓库 Issue 联系。

## 截图

| 文件 | 说明 |
| --- | --- |
| `screenshots/home.png` | 桌面首页（1440×1100 视口，1.5x） |
| `screenshots/home-full.png` | 桌面首页整页长图 |
| `screenshots/home-mobile.png` | 移动端首页（390×844，2x） |
| `screenshots/submit.png` | 「贴链接」页 |

## 常用命令速查

```bash
# 抓取 + 构建 + 本地预览
python -m crawler.run && cd web && npm run build && npm run preview

# 只重建前端（复用现有 JSON）
cd web && npm run build

# 重新抓取所有已有文章的详情大纲
python -m crawler.run --refresh-details

# 回填短上下文文章的首段 / 摘要 / 大纲
python -m crawler.backfill_context --dry-run

# 运行测试
python3 -m unittest discover -s tests -t .
node --test tests/worker_sync.test.mjs
cd web && npm run build && cd .. && python3 tests/ui_matrix.py --dist web/dist

# 检查数据集分布
python -c "import json;d=json.load(open('data/articles.json'));print(len(d))"
```
