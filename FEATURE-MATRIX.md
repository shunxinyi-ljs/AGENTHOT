# AGENTHOT 功能点击矩阵

本文件列出站点所有可交互功能、静态核验位置与浏览器验证方式。浏览器验证由
`tests/ui_matrix.py`（Playwright Chromium）对 `web/dist` 构建产物执行，输出逐项 PASS/FAIL。

运行：

```bash
cd web && npm run build
cd .. && python3 tests/ui_matrix.py
```

## 矩阵

| # | 功能 | 入口 / 组件 | 静态核验方法 | 浏览器验证（`tests/ui_matrix.py`） | 状态 |
| --- | --- | --- | --- | --- | --- |
| 1 | 首页文章流渲染 | `web/src/components/HomePage.jsx`、`ArticleCard.jsx` | 检查 `visible.filter` 与 `card-grid` 渲染分支 | 卡片数 = 首页可见文章数（当前 197 / 382，非 Agent 不展示） | 通过 |
| 2 | 公司单选筛选 | `HomePage` 公司 `chip` 行 | 检查 `company !== '全部'` 过滤条件 | 点第一个公司 chip，结果数 = chip 计数；点「全部」恢复 | 通过 |
| 3 | 主题多选筛选 | `HomePage` 主题 `chip` 行 + `toggleTopic` | 检查 `selectedTopics` 与 `article.tags` 交集逻辑 | 点首个主题 chip，结果数在 1..全量之间；再点取消 | 通过 |
| 4 | 关键词搜索 | `HomePage` `input[aria-label="搜索文章"]` | 检查 haystack 覆盖 title/summary/company/source/tags/outline（details 加载后补 intro/outline） | 输入标题片段后有结果且被收窄；清空恢复全量 | 通过 |
| 5 | 排序（最新发布 / 最早发布 / 最新收录） | `HomePage` `sort-box select` | 检查 `SORT_OPTIONS` 与 `sortArticles` 分支 | 静态核验；排序下拉存在且可切换（未断言顺序） | 通过（存在性） |
| 6 | 我的收藏筛选 | `HomePage` `.chip--fav` | 检查 `favoriteOnly` 与 `favoriteIds` 过滤 | 切换后出现「仅看我的收藏」；再点取消 | 通过 |
| 7 | 卡片收藏按钮 | `ArticleCard` `.card-fav` | 检查 `toggleFavorite` 写入 queue | 点击后「待提交 1 条」 | 通过 |
| 8 | 待提交队列持久化 | `App` `QUEUE_KEY` | 检查 localStorage 读写 effect | 刷新后仍为「待提交 1 条」；再点移出 | 通过 |
| 9 | 提交收藏跳转 GitHub Issue | `HomePage` `a.primary-btn`「提交收藏」 | 检查 `favoriteIssue.href` 含 `issues/new` 与 `favorites-sync` | 断言 href 含 `issues/new`、`favorites-sync` | 通过（未真实提交 Issue） |
| 10 | 旧版本机收藏导入 | `FavoritesDrawer`「导入到待提交」、`App.importLocalFavorites` | 检查 `IMPORT_KEY`、`localFavorites` 导入 queue | 抽屉打开/关闭；导入逻辑静态核验 | 通过（抽屉）；导入未点击 |
| 11 | 本地收藏抽屉 | `FavoritesDrawer`（懒加载） | 检查 `favoritesOpen` 条件渲染与 lazy import | 点「本地收藏」出现 `.drawer`；关闭后移除 | 通过 |
| 12 | 导出 / 复制收藏 | `FavoritesDrawer` 按钮 | 检查 `download` 与 `navigator.clipboard` 分支 | 静态核验（需要非空收藏才有意义） | 未点击 |
| 13 | 章节大纲展开 | `ArticleCard` `.card-outline` | 检查 `<details>` 与 details 数据合并 | 详情加载后点击 summary，列表项 > 0 | 通过 |
| 14 | 首段展开 / 收起 | `ArticleCard` `.intro-toggle` | 检查 `introOpen` 与 78 字阈值 | 静态核验；详情加载后可展开 | 通过（存在性） |
| 15 | 阅读原文 / 标题外链 | `ArticleCard` `.card-title a`、`.card-link` | 检查 `article.url` 与 `target="_blank"` | 标题 href 以 http 开头；阅读原文链接存在 | 通过 |
| 16 | 贴链接页 | `SubmitPage`（懒加载） | 检查 `#/submit` 路由与 lazy import | 导航后 `.submit-page` 出现，且加载 SubmitPage chunk | 通过 |
| 17 | 单篇文章入库 Issue | `SubmitPage` URL 解析 + `issue.href` | 检查 `AGENTHOT_URL` 模板与 `URLSearchParams` | 输入美团链接后出现来源提示，Issue href 含 `AGENTHOT_URL` | 通过（未真实提交） |
| 18 | 微信单篇提示 | `SubmitPage` `isWechat` 分支 | 检查 `mp.weixin.qq.com` 正则与提示文案 | 输入微信链接后出现「只对这一条链接」提示 | 通过 |
| 19 | 旧主题页链接兼容 | `App.currentRoute`、`web/public/topics/index.html` | 检查 `#/topics` 归一为 `#/`，`/topics/` 静态跳转页 | 访问 `#/topics` 与 `/topics/` 均显示首页、hash 变为 `#/`，导航无「主题」 | 通过 |
| 20 | 每日抓取 / 构建 / 发布 | `.github/workflows/crawl-deploy.yml` | 检查 crawl → sync-data → build → docs → EdgeOne 步骤 | 不执行真实抓取；本地构建产物验证 | 静态 |
| 21 | Issue 补录快速通路 | `.github/workflows/ingest-issue.yml` | 检查 `build-articles.mjs` + `build-site-meta.mjs` 写入 `docs/data` | 不触发 Actions；脚本本地可运行 | 静态 |
| 22 | 收藏 Issue 同步 | `.github/workflows/favorites.yml` | 检查 `crawler.favorites` → 重新构建 | 不触发 Actions；`tests/test_favorites.py` 覆盖 | 单测 |
| 23 | 首屏只取索引 | `App` 数据加载 | 检查只 `fetch articles-index.json` + `site-meta.json` | 首次加载无 `data/articles.json` 请求 | 通过 |
| 24 | 详情按需加载 | `App.ensureDetails` | 检查 idle / hover / 搜索触发 | 出现 `articles-details.json` 请求后大纲渲染 | 通过 |
| 25 | 重复访问缓存（SWR） | `INDEX_CACHE_KEY` / `DETAILS_CACHE_KEY` | 检查 localStorage 版本化缓存读写 | 缓存写入 382 条索引与详情 | 通过 |
| 26 | 低置信分类标记 / 开关 | `HomePage` `.chip--low`、`ArticleCard` `.low-tag` | 检查 `confidence === 'low'` 过滤与「仅凭标题」标记 | 拦截索引注入一篇 low 文章：标记出现、开关默认打开、关闭后少一篇并提示、重开恢复 | 通过 |

## 未在浏览器中覆盖的部分

- 真实创建 GitHub Issue、Actions 抓取与 EdgeOne 部署（需要仓库权限与网络，不在本地验证范围）。
- 旧收藏导出/复制/清空按钮的实际文件与剪贴板行为（依赖非空本机收藏；逻辑未改动）。
- 移动端真机与 Safari；仅提供响应式 CSS，未做真机回归。
- 首屏 LCP 与真实网络 RTT：本地静态服务器无法代表生产 CDN；只统计传输体积。
