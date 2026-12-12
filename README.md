# AGENTHOT

> 把大厂 Agent 实践烧成一锅热点。

AGENTHOT 是一个个人向的「国内大厂 Agent 技术文章」聚合站：静态前端 + JSON 数据集 + GitHub Actions 定时抓取，零服务器。只保存标题、发布时间、原文链接、首段摘录与 h2/h3 大纲，不保存正文。

![AGENTHOT 首页](screenshots/home.png)

## 功能

- **文章流**：卡片展示公司、标题、首段、发布时间、来源、主题标签与章节目录。
- **筛选**：公司单选、主题多选、全文关键词搜索、发布时间 / 收录时间排序。
- **收藏**：localStorage 本地收藏，支持导出 JSON、复制全部链接、一键清空。
- **贴链接**：无需登录或 token，生成预填内容的 GitHub Issue；Issue 触发 Actions 抓取并入库。
- **自动更新**：GitHub Actions 每天 08:00（北京时间）抓取、构建并部署到 EdgeOne Pages。
- **LLM-only 分类**：主题与 Agent 相关性全部由模型判定，只能使用 `config/tags.json` 内的标签；模型不可用时标为待分类，不做关键词猜测。

## 技术栈

| 层 | 选型 |
| --- | --- |
| 前端 | Vite 6 + React 19，hash 路由，无后端 |
| 数据 | `data/articles.json` 静态 JSON，构建时复制到 `web/public/data` |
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
│   ├── bootstrap_tags.py     # 抽样标题让 LLM 提议 8-12 个主题
│   ├── store.py              # 去重、增量合并、统计
│   └── url_ingest.py         # Issue 单链接入库
├── data/
│   ├── articles.json         # 文章数据集
│   └── crawl-report.json     # 最近一次抓取报告
├── web/
│   ├── src/                  # React 页面与组件
│   ├── scripts/sync-data.mjs # 构建前同步 JSON
│   └── .env.example          # VITE_GITHUB_REPO
├── .github/workflows/
│   ├── crawl-deploy.yml      # 定时抓取 + 构建 + EdgeOne 部署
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

`VITE_GITHUB_REPO` 只影响「贴链接」页生成的 Issue 地址。GitHub Actions 构建时会自动注入 `${{ github.repository }}`，无需在仓库里写死。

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
| `tags` | 1-3 个主题，来自 `config/tags.json` 枚举 |
| `collected_at` | 首次收录时间 |

当前窗口为 **2025-12-12 起近一年**，由 `config/sources.json` 的 `window.since` 控制；早于窗口的文章会被忽略。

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

`config/tags.json` 是唯一标签表，当前 10 个粗粒度主题：

`Agent 架构与协同`、`上下文与 RAG`、`工具调用与 MCP`、`模型与推理`、`AI Coding 与研发效能`、`搜索推荐与业务智能`、`数据与基础设施`、`评测与安全`、`多模态与具身智能`、`落地与行业实践`。

- 模型只能输出表内标签，规则打标已删除。
- 每轮抓取后，若同一语义簇有 ≥3 篇无法归类且总数 <15，允许新增 1 个 2-8 字标签；达到 15 个后只做同义合并。
- 增补/合并写入 `data/tags-history.json`，站内「主题」页可查看。

### LLM 分类

分类器读取三个环境变量，兼容 OpenAI Chat Completions 接口：

```bash
export OPENAI_BASE_URL="https://api.openai.com/v1"
export OPENAI_API_KEY="sk-..."
export OPENAI_MODEL="gpt-4.1-mini"

# 1) 可选：抽样标题，让模型提议 8-12 个主题，覆盖 config/tags.json
python -m crawler.bootstrap_tags
# 或从各源列表实时采样（不依赖已有数据）
python -m crawler.bootstrap_tags --from-sources --limit 100

# 2) 按固定主题枚举批量分类（每批 8-10 篇）
python -m crawler.run --llm on
```

- 未配置 key / model 或接口失败时，文章标 `tag_status=pending`，不写任何标签；下次运行自动重试。
- 模型同时输出 `is_agent` 与置信度；非 Agent 文章保留数据但前端不展示。
- 已成功的文章不会重复调用模型，失败文章才重试；每批 10 篇。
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

- `cron: '0 0 * * *'`（UTC）= 北京时间每天 **08:00**。
- 也支持手动 `workflow_dispatch`。
- 流程：安装依赖 → 抓取 → 写 Step Summary → `npm ci && npm run build` → 提交数据 → EdgeOne 部署。
- 与 Issue 流程共享 `concurrency: agenthot-data`，避免同时写数据冲突。

首次部署建议在 Actions 页面手动跑一次，确认抓取、提交、部署三段都正常。

## Issue 补录流程

「贴链接」页生成的 Issue 正文包含一行隐藏标记：

```html
<!-- AGENTHOT_URL: https://example.com/article -->
```

`.github/workflows/ingest-issue.yml` 在 Issue `opened` / `edited` 时：

1. 从正文提取 `AGENTHOT_URL:` 后的第一个 http(s) 链接。
2. 运行 `python -m crawler.run --url "<链接>"`，抓取标题、发布时间、h2/h3 与摘要。
3. 成功则提交数据，并在 Issue 下评论标题、公司、主题与当前总数；失败则评论错误原因，不写数据。
4. 同一链接重复提交会按 URL hash 去重，不会产生重复文章。

注意：

- `mp.weixin.qq.com` 的 robots.txt 为 `Disallow: /`，单链接入库会直接拒绝；请提交其他平台的原文。
- Issue 流程面向零散补录，不要用于批量灌入或压测。

## 抓取源状态

最近一次全量抓取（以 `data/crawl-report.json` 为准）：

| 来源 | 状态 | 抓取 / 保留 | 大纲 | 说明 |
| --- | --- | ---: | ---: | --- |
| 美团技术团队 | ok | 667 / 18 | 18 | RSS + 归档，详情页 `.vp-page-content` |
| 得物技术 | ok | 30 / 5 | 5 | 详情 `#articleCont` |
| 蚂蚁百灵 Ling 博客 | ok | 4 / 1 | 0 | 文章为微信链接，robots 禁止抓详情 |
| 腾讯混元研究博客 | ok | 4 / 1 | 1 | 卡片无 a 标签，Playwright 点击取 URL |
| 阿里云开发者社区 | empty | 500 扫描 / 0 | 0 | 10 页仅 1 条官方号且非 Agent，白名单 + 关键词过滤后为空 |
| 腾讯云开发者社区 | ok | 10 / 3 | 3 | 需 `Referer` + `Accept: */*`，正文取 `__NEXT_DATA__` |
| InfoQ 中文站 RSS | ok | 20 / 8 | 2 | RSS 列表 + 详情 meta 摘要；部分文章无 h2/h3 |
| 字节跳动技术（wechat2rss） | ok | 20 / 13 | 0 | 公开 feed 只有标题/时间/链接，无正文结构 |
| 哔哩哔哩技术（wechat2rss） | ok | 20 / 3 | 0 | 同上 |

已放弃的源记录在 `config/sources.json` 的 `disabled_sources`，包括火山引擎社区、字节官网、百度开发者中心、通义 Qwen Blog、京东云、网易数帆、滴滴博客、CSDN/掘金/知乎、搜狗微信等，原因分别是风控、停更、无日期或海外 IP 不可达。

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
