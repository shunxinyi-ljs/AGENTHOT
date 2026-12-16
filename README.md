# AGENTHOT

> 把大厂 Agent 实践烧成一锅热点。

AGENTHOT 是一个个人向的「国内大厂 Agent 技术文章」聚合站：静态前端 + JSON 数据集 + GitHub Actions 定时抓取，零服务器。只保存标题、发布时间、原文链接、首段摘录与 h2/h3 大纲，不保存正文。

![AGENTHOT 首页](screenshots/home.png)

## 功能

- **文章流**：卡片展示公司、标题、首段、发布时间、来源、主题标签与章节目录。
- **筛选**：公司单选、主题多选、全文关键词搜索、发布时间 / 收录时间排序。
- **收藏**：「我的收藏」是受保护的站点分类，随 `articles.json` 发布，手机和电脑看到同一批文章。顶部「同步设置」可填写 Cloudflare Worker 地址与同步口令 `SYNC_KEY`，配置后点卡片「收藏 / 取消收藏」或确认「删除」会直接调用 `POST /sync` 触发 `quick-sync.yml`，约 1 分钟后站点与所有设备更新；未配置或请求失败时保留待提交队列，用「提交收藏 / 提交删除」生成 GitHub Issue 兜底。旧版本机收藏可在「本地收藏」里导入队列，不会自动提交。
- **贴链接**：无需登录或 token，生成预填内容的 GitHub Issue；Issue 触发 Actions 抓取并入库。
- **自动更新**：GitHub Actions 每天 08:00（北京时间）抓取、构建并部署到 EdgeOne Pages。
- **LLM-only 分类**：主题与 Agent 相关性全部由模型判定，只能使用 `config/tags.json` 内的标签；模型不可用时标为待分类，不做关键词猜测。

## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | Vite 6 + React 19，hash 路由，无后端 |
| 数据 | `data/articles.json` 静态 JSON；构建时拆成 `articles-index.json`（卡片字段）与 `articles-details.json`（首段/大纲，按需加载） |
| 爬虫 | Python 3.12 + requests + BeautifulSoup + Playwright（少量 JS 页面） |
| 自动化 | GitHub Actions（定时抓取 / Issue 补录）+ EdgeOne Pages |

## 项目结构

```text
AGENTHOT/
├── config/
│   ├── sources.json          # 源、公司色、过滤词、一年窗口、限速、重试
│   └── tags.json             # 唯一标签表（LLM 只能输出表内标签）
├── crawler/
│   ├── run.py                # CLI：全量抓取 / 单 URL 入库
│   ├── sources.py            # 各站 adapter 与详情补全
│   ├── fetch.py              # robots、限速、重试、Playwright
│   ├── extract.py            # h2/h3、RSS、meta、腾讯 __NEXT_DATA__
│   ├── classify.py           # OpenAI 兼容批量分类 + Agent 判定
│   ├── bootstrap_tags.py     # 抽样标题让 LLM 提议粗粒度主题
│   ├── store.py              # 去重、增量合并、统计
│   └── url_ingest.py         # Issue 单链接入库
├── data/
│   ├── articles.json         # 文章数据集
│   └── crawl-report.json     # 最近一次抓取报告
├── web/
│   ├── src/                  # React 页面与组件
│   ├── scripts/sync-data.mjs # 构建前同步 JSON，并拆分文章索引/详情
│   └── .env.example          # VITE_GITHUB_REPO
├── .github/workflows/
│   ├── crawl-deploy.yml      # 定时抓取 + 构建 + EdgeOne 部署
│   ├── favorites.yml         # Issue 触发收藏同步
│   ├── deleted.yml           # Issue 触发永久删除
│   ├── quick-sync.yml        # Worker 触发收藏/删除快速同步
│   └── ingest-issue.yml      # Issue 触发单链接入库
├── screenshots/              # 首页 / 贴链接页 / 移动端截图
└── README.md
```

## 本地运行

要求：Python 3.12+、Node 22+。以下命令均在项目根目录执行。

### 1. 安装爬虫依赖

```bash
python -m pip install -r crawler/requirements.txt
python -m playwright install chromium
```

Playwright 只用于腾讯混元等 JS 渲染页面；不跑该源时可以跳过浏览器安装。

### 2. 抓取数据

```bash
# 全量抓取所有启用源（增量合并，不会重复）
python -m crawler.run

# 只跑指定源
python -m crawler.run --sources meituan_tech,infoq_feed

# 单链接入库（Issue 流程使用）
python -m crawler.run --url "https://tech.meituan.com/2026/12/10/Agent-Ontology-in-meituan.html"

# 调试：不写文件 / 不抓详情 / 限制每源条数
python -m crawler.run --dry-run --no-detail --max-per-source 5
```

抓取结果写入 `data/articles.json`，运行报告写入 `data/crawl-report.json`。单个源失败只会记为 `error` 并继续跑其他源。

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

## 数据格式

`data/articles.json` 是数组，每条记录：

```json
{
  "id": "57e77f2880aa61df",
  "company": "美团",
  "source": "美团技术团队",
  "title": "Agent 评测体系的构建与实践",
  "url": "https://tech.meituan.com/2026/12/10/agent-eval.html",
  "published_at": "2026-12-10T10:00:00+08:00",
  "outline": ["背景", "评测集设计", "线上效果"],
  "summary": "介绍评测集、自动评分与人工复核的工程实践。",
  "tags": ["评测与安全", "Agent 架构与协同"],
  "collected_at": "2026-12-13T00:15:14+08:00"
}
```

| 字段 | 说明 |
| --- | --- |
| `id` | URL 归一化后的 hash，用于去重 |
| `company` | 公司 / 组织 |
| `source` | 具体来源名称 |
| `published_at` | ISO 8601；无法识别时可能为 `null` |
| `outline` | 最多 30 个 h2/h3 标题，不含正文 |
| `summary` | 页面 meta description 或首段摘要，可能为空 |
| `tags` | 若干主题，来自 `config/tags.json` 枚举，数量由模型按内容判断 |
| `confidence` | 内部记录：仅标题级信息分类时写 `low`，缺省视为 `normal`；前端不展示、不参与筛选 |
| `relevance_confidence` | 低置信相关性判断（仅标题）写 `low`，便于人工复核被隐藏的文章 |
| `collected_at` | 首次收录时间 |

抓取窗口优先使用 `data/last-crawl.json` 的 `last_success_at` 往前 48 小时作为下界，且不会早于 `config/sources.json` 的 `window.since`；无成功记录时按 `window.since` 全量回填。时间比较按 `published_at` 的实际时间（含时区）进行。

## 配置说明

### 抓取源 `config/sources.json`

- `sources[]`：启用的源，包含 `id / name / company / adapter / url / headers` 等。
- `disabled_sources[]`：探测后放弃的源及原因，仅作记录，不参与抓取。
- `defaults.min_delay_sec`：同 host 请求间隔，默认 **2.2s**。
- `defaults.max_pages_per_run`：每源最多翻页数。
- `filters.marketing_title_patterns` / `exclude_title_patterns`：过滤营销、SEO、招聘等标题。
- `official_accounts.aliyun`：阿里云开发者社区只收官方号白名单。
- `companies[]`：前端公司颜色。

新增源时实现一个 adapter（参考 `crawler/sources.py`），或复用 `rss` / `wechat_rss` / `meituan` 等已有类型。

### 主题 `config/tags.json`

`config/tags.json` 是唯一标签表，当前 10 个领域标签：

`data-agent`、`coding-agent`、`infra`、`agent评测`、`RAG与记忆`、`工具调用与MCP`、`多智能体`、`产品与落地`、`模型与推理`、`多模态与具身`。

- 模型只能输出表内标签，规则打标已删除。
- `config/tag-overrides.json` 按 URL 或标题 hash（`sha1(title_key)[:16]`）强制指定标签，优先级高于模型；命中后直接 `tag_status=done`。
- 标签数量由模型按内容判断，不设固定目标或数量上限；同类概念合并成一个标签，不要拆到过细，也不要一个标签包住全部。
- 每轮抓取后，若待归类文章中反复出现现有标签覆盖不了的同类概念，允许新增 1 个 2-8 字粗粒度标签，不设篇数门槛；禁止「其他/综合」等兜底标签。
- 增补/合并写入 `data/tags-history.json` 留档；站内不单独提供主题页，直接用首页的主题筛选。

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

# 2) 两段式分类：相关性闸门（每批 12-16 篇）→ 主题标签（每批 8-10 篇）
python -m crawler.run --llm on
```

- 分类分两段，均只走模型，不做关键词打标：
  1. 相关性闸门：只输出 `is_agent`、`confidence` 和一句理由，每批 12-16 篇；不相关文章不写标签、前端不展示但保留数据。
  2. 主题标签：只对通过闸门的文章，用标题 + 首段 + 摘要/大纲从 `config/tags.json` 选择贴合的标签，数量由模型按内容判断，每批 8-10 篇。
- 两段都要求结合标题与首段内容判断，不得仅凭标题关键词下结论；首段与标题冲突时以首段语义为准。首段用于分类时最多取 500 字，展示长度不变。
- 首段/摘要/大纲合计不足 80 字时不跳过：把标题、公司/来源、域名（有摘要/大纲也带上）送模型，并在条目标注 `context=title_only`，要求给出 1-3 个最贴近的现有主题；只有确实无法归类时才允许空数组，空结果会留在 `pending_tag` 下次重试。此类结果仍写 `confidence=low`（缺省即 normal），仅内部记录；低置信判为非 Agent 的文章仍隐藏，但记录 `relevance_confidence=low` 便于复核。
- 未配置 key / model 或接口失败时，第一段标 `tag_status=pending_relevance`，第二段标 `pending_tag`，不写任何标签；下次运行只重试失败的那一段，已成功的文章不会重复调用模型。此前因缺首段而待分类的文章会在下次运行自动重试，也可手动触发一次：`gh workflow run crawl-deploy.yml --repo shunxinyi-ljs/AGENTHOT --ref main`。
- 报告中的 `classification_stats` 分别记录 `relevance_batches/relevance_ok/relevance_failed` 与 `tag_batches/tag_ok/tag_failed`，以及两段各自的文章成功/失败数和低置信统计 `low_context_relevance/low_context_tags/low_confidence_tags/relevance_confidence_low`。
- `OPENAI_BASE_URL` 可填 `https://host/v1`、`https://host` 或完整 `.../chat/completions`。

## 部署到 GitHub + EdgeOne Pages

> 本项目的开发环境没有创建 GitHub 仓库、没有 push、也没有部署；以下步骤在你自己的机器 / 账号执行。

### 1. 建仓库并推送

```bash
git init
git add .
git commit -m "feat: AGENTHOT initial site"
git branch -M main
git remote add origin https://github.com/<你的用户名>/AGENTHOT.git
git push -u origin main
```

### 2. 打开 Actions 写权限

仓库 **Settings → Actions → General → Workflow permissions** 选择 **Read and write permissions**。定时任务需要提交更新后的 `data/articles.json` 与 `data/crawl-report.json`。

### 3. 配置 Secrets / Variables

| 名称 | 类型 | 必填 | 用途 |
| --- | --- | --- | --- |
| `OPENAI_BASE_URL` | Secret | 否 | OpenAI 兼容接口地址 |
| `OPENAI_API_KEY` | Secret | 否 | 模型 key；不填则全部标记待分类 |
| `OPENAI_MODEL` | Secret | 否 | 模型名 |
| `EDGEONE_API_TOKEN` | Secret | 否 | EdgeOne Pages 部署 token；不填则跳过部署 |
| `EDGEONE_PROJECT_NAME` | Variable | 否 | EdgeOne 项目名，默认 `agenthot` |

### 4. 创建 EdgeOne Pages 项目

1. 在 EdgeOne 控制台创建 Pages 项目（项目名与 `EDGEONE_PROJECT_NAME` 一致）。
2. 在账号 / 项目设置中生成有部署权限的 API Token。
3. 本地先手动发布一次，确认项目和 token 可用：

```bash
npm install -g edgeone
cd web && npm run build && cd ..
edgeone makers deploy ./web/dist -n agenthot -t "<EDGEONE_API_TOKEN>" -e production
```

4. 把 token 写入仓库 Secret `EDGEONE_API_TOKEN`。之后 `crawl-deploy.yml` 会在每次抓取构建后自动部署；未配置 token 时会跳过部署但照常提交数据。

前端使用 hash 路由（`#/submit`），静态托管无需额外的 SPA fallback 配置。

### 5. 定时任务

`.github/workflows/crawl-deploy.yml`：

- `cron: '0 0,1,2,3 * * *'`（UTC）= 北京时间每天 **08:00 / 09:00 / 10:00 / 11:00**，失败后由后面的时间点自动重试。
- 当天幂等：guard job 读取 `data/last-crawl.json`，如果北京时间当天已成功抓取则直接跳过；`workflow_dispatch` 勾选 `force` 可强制重跑。抓取失败不会写状态，后续时间点继续重试。
- 也支持手动 `workflow_dispatch`。
- 流程：guard 检查 → 安装依赖 → 抓取 → 记录成功日期 → 写 Step Summary → `npm ci && npm run build` → 提交数据 → EdgeOne 部署。
- 实际执行写入的 job 与 Issue 流程共用 `concurrency: agenthot-data`（`cancel-in-progress: false`），串行写入数据；未命中正文标记的 Issue job 会跳过，不占用并发组。`crawl-deploy.yml` 另有工作流级 `concurrency: agenthot-crawl` 合并重复外部 dispatch，并在同一 job 内先检查当天幂等标记。
- 可选的 Cloudflare Worker 外部兜底见 `deploy/cron-worker/`，在北京时间 08:05 / 08:35 额外触发一次，同样受当天幂等保护。

首次部署建议在 Actions 页面手动跑一次，确认抓取、提交、部署三段都正常。

## Issue 补录流程

「贴链接」页生成的 Issue 正文包含一行隐藏标记：

```html
<!-- AGENTHOT_URL: https://example.com/article -->
```

`.github/workflows/ingest-issue.yml` 在 Issue `opened` / `edited` 时：

1. 从正文提取 `AGENTHOT_URL:` 后的第一个 http(s) 链接；可选 `AGENTHOT_TITLE:` 作为解析失败时的标题。
2. 运行 `python -m crawler.run --url "<链接>" --title "<标题>"`，抓取标题、发布时间、首段与 h2/h3。
3. 成功则提交数据，并在 Issue 下评论标题、公众号、公司、主题与当前总数；失败则保留链接并标为 `tip`，不丢数据。
4. 同一链接重复提交会按 URL hash 去重，不会产生重复文章。

微信链接按「手动单条例外」处理：只对该 Issue 里的这一条 URL 做一次 GET（正常 UA，不递归、不跟随列表页、不批量），从 `#js_content` 取第一个可用 `<p>` 作为 `intro`（≤300 字），只保存标题/公众号/时间/首段，不保存全文；记录 `source=manual`、`account`、`robots_exception=true`。若被风控拦截，则用 Issue 标题兜底并写入 `tag_status=tip`。

- Issue 流程面向零散补录，不要用于批量灌入或压测。

## 抓取源状态

最近一次全量抓取（以 `data/crawl-report.json` 为准）：

| 来源 | 状态 | 抓取 / 保留 | 大纲 | 说明 |
| --- | --- | ---: | ---: | --- |
| 美团技术团队 | ok | 667 / 50 | 22 | RSS + 归档，详情页 `.vp-page-content` |
| 得物技术 | ok | 30 / 28 | 17 | 详情 `#articleCont` |
| 蚂蚁百灵 Ling 博客 | ok | 4 / 4 | 0 | 文章为微信链接，robots 禁止抓详情 |
| 腾讯混元研究博客 | ok | 4 / 4 | 4 | 卡片无 a 标签，Playwright 点击取 URL |
| 阿里云开发者社区 | ok | 1 / 1 | 1 | 10 页仅 1 条官方号，白名单过滤后保留 |
| 腾讯云开发者社区 | ok | 10 / 10 | 7 | 需 `Referer` + `Accept: */*`，正文取 `__NEXT_DATA__` |
| InfoQ 中文站 RSS | ok | 20 / 20 | 12 | RSS 列表 + 详情 meta 摘要；部分文章无 h2/h3 |
| 6 个 wechat2rss 技术号 | ok | 20 / 18-20 | 0 | 只取 feed 内标题/时间/链接/正文首段 |
| 13 个掘金企业号 | 新增 | 10-20 / 0-20 | 0 | `api.juejin.cn` 公开接口，匿名可读；按 `account` 记录公众号名 |

掘金已接入快手、小红书、携程、滴滴、京东（云/零售）、网易（智企/伏羲）、百度、蚂蚁（研究院/支付宝体验）、字节、B站共 13 个账号。官网博客除美团/得物/蚂蚁 Ling/腾讯混元/阿里云/腾讯云外，多数 DNS 失败、停更或需要登录；CSDN、知乎、51CTO 匿名访问分别返回 521、登录跳转、567。实测不可用的入口逐条记录在 `config/sources.json` 的 `skipped_sources`，并在 `data/crawl-report.json` 中同步。

外站改版可能导致某次抓取 `empty` 或 `error`；报告会保留原因，其他源继续执行，不会阻塞整轮任务。

## 合规与限制

- 只读公开页面，遵循各站 `robots.txt`；`mp.weixin.qq.com` 明确禁止抓取，代码不做绕过。
- 同 host 请求间隔 ≥2.2s，带超时与有限重试，不并发压测。
- 只保存标题、发布时间、原文 URL、摘要与 h2/h3 大纲，**不保存正文**；原文版权归各作者与平台。
- 微信生态来源只使用 wechat2rss 公开 feed 的元数据，不抓微信正文。
- 阿里云社区只保留官方号白名单，并过滤营销 / SEO 标题。
- 抓取结果受页面结构、登录墙、地域风控影响；失败源会在报告中标注，不保证每次全量成功。
- 未配置 LLM 或模型不可用时，文章标记「待分类」，不会生成猜测标签；模型恢复后自动重试。
- 本站为个人聚合与检索用途，删除 / 更正请求请通过仓库 Issue 联系。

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

# 检查数据集分布
python -c "import json;d=json.load(open('data/articles.json'));print(len(d))"
```
