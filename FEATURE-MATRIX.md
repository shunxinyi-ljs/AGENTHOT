# AGENTHOT 功能点击矩阵

本文件列出站点当前可交互功能、静态核验位置与浏览器验证方式。浏览器验证由 `tests/ui_matrix.py`（Playwright Chromium）对 `web/dist`（或 `docs`）构建产物执行，输出逐项 PASS/FAIL；当前数据下执行 89 项检查。

运行：

```bash
cd web && npm run build
cd .. && python3 tests/ui_matrix.py --dist web/dist

# 也可以直接对 GitHub Pages 构建产物 docs 执行
python3 tests/ui_matrix.py --dist docs
```

其他校验：

```bash
python3 -m unittest discover -s tests -t .   # 88 项 Python unittest
node --test tests/worker_sync.test.mjs       # 8 项 Worker Node 测试
```

当前数据（2026-12-16）：`data/articles.json` 431 篇，`data/deleted.json` 10 条墓碑，首页可见（`is_agent !== false`）224 篇，收藏 3 篇；`ui_matrix.py` 的计数从数据动态读取。

## 矩阵

| # | 功能 | 入口 / 组件 | 静态核验方法 | 浏览器验证（`tests/ui_matrix.py`） | 状态 |
| --- | --- | --- | --- | --- | --- |
| 1 | 首页文章流渲染 | `web/src/components/HomePage.jsx`、`ArticleCard.jsx` | 检查 `visible` 过滤 `is_agent !== false` 与 `card-grid` 渲染 | 卡片数 = 当前可见文章数 | 通过 |
| 2 | 首屏只取索引与站点元数据 | `App.jsx` 数据加载 | 只请求 `articles-index.json` 与 `site-meta.json`，不请求完整 `articles.json` | 断言无 `data/articles.json` 请求、有索引请求 | 通过 |
| 3 | 详情按需加载与本地缓存 | `App.ensureDetails`、`INDEX_CACHE_KEY` / `DETAILS_CACHE_KEY` | 检查 idle 触发、hover / 搜索 / 大纲展开触发、版本化 localStorage 缓存 | 出现 `articles-details.json` 请求并渲染大纲；索引与详情写入缓存 | 通过 |
| 4 | 公司单选筛选 | `HomePage` 公司 chip 行 | 检查 `company !== '全部'` 过滤条件与公司计数 | 点第一个公司 chip，结果数 = chip 计数；点「全部」恢复 | 通过 |
| 5 | 主题多选筛选 | `HomePage` 主题 chip 行 + `toggleTopic` | 检查 `selectedTopics` 与 `article.tags` 交集；`待分类` / `待补全` 按 `tag_status` 过滤 | 点首个主题 chip 结果收窄，再点取消恢复全量 | 通过（仅首个主题 chip） |
| 6 | 关键词搜索 | `HomePage` `input[aria-label="搜索文章"]` | 检查 haystack 覆盖 title/intro/summary/company/source/tags/outline | 输入标题片段后有结果且被收窄；清空恢复全量 | 通过 |
| 7 | 排序（最新发布 / 最早发布 / 最新收录） | `HomePage` `sort-box select` | 检查 `SORT_OPTIONS` 与 `sortArticles` 分支 | 未在 `ui_matrix.py` 中断言排序顺序 | 仅静态核验 |
| 8 | 收藏入口与收藏量 | `Header.jsx` 右上角「收藏」按钮、`.header-stat` | 检查 `favoriteCount` 来自 `favoriteIds`，原「我的收藏」筛选行已移除 | 断言筛选栏无「我的」；收藏按钮旁显示 `N 篇` 收藏量 | 通过 |
| 9 | 我的收藏抽屉 | `FavoritesDrawer.jsx`（懒加载）、`App.favoritesOpen` | 检查条件渲染、lazy import、按发布时间倒序 | 点击收藏按钮打开抽屉；标题「我的收藏」、条数与收藏量一致、复用紧凑文章卡片、桌面宽度 ≥900px 且两列、手机 390px 满屏且单列；关闭后移除 | 通过 |
| 10 | 卡片收藏按钮与待提交队列 | `ArticleCard` `.card-fav`、`App` `QUEUE_KEY` | 检查未配置同步时写入 `queue`（add/remove），刷新后保留 | 点击后「待提交 1 条」；刷新后仍保留；再点移出 | 通过 |
| 11 | 提交收藏生成 Issue | `App.favoriteIssue`、`HomePage` `a.primary-btn`「提交收藏」 | 检查 `favorites-sync` 标记、`add` / `remove` 行与实际仓库 Issue 地址 | 断言 href 含 `issues/new`、`favorites-sync`、指向 `shunxinyi-ljs/AGENTHOT` | 通过（未真实提交 Issue） |
| 12 | 旧版本机收藏导入 | `App` `importPrompt`、`IMPORT_KEY`、`importLocalFavorites` | 检查旧 `agenthot:favorites:v1` 存在时显示横幅，导入只写入待提交队列 | 未在 `ui_matrix.py` 中点击（依赖旧 localStorage 数据） | 仅静态核验 |
| 13 | 卡片删除确认与待提交删除 | `DeleteConfirmDialog.jsx`、`ArticleCard` `.card-del`、`HomePage` `.delete-banner`、`App` `requestDelete` / `confirmDelete` / `DELETED_QUEUE_KEY` | 检查自定义 `alertdialog` 遮罩与居中样式、保留「不可恢复 / 不会再次抓回」文案、取消 / Esc / 确定 / Enter 行为、删除队列持久化、撤销逻辑、单 Issue 最多 200 条，且无 `window.confirm` | 首页与书架删除均打开自定义弹窗；取消按钮与 Esc 不删除；确定或 Enter 后卡片立即消失、显示「已删除 1 条，待提交」、生成含 `deleted-sync` 的 Issue、写入本地存储；刷新后仍隐藏；撤销恢复卡片并清空提示；未触发浏览器原生弹窗 | 通过（Issue 未真实提交） |
| 14 | 同步设置对话框 | `SyncSettingsDialog.jsx`、`App` `SYNC_CONFIG_KEY` | 检查 URL 规范化、必填校验、保存 / 清除 localStorage | 初始显示未配置；保存后对话框关闭、配置写入 localStorage、顶部按钮进入已配置态；重开显示已配置；清除后恢复未配置并移除存储 | 通过 |
| 15 | 配置后收藏调用 Worker | `App.postSync`、`toggleFavorite` | 检查 `POST <url>/sync`、`X-Sync-Key`、`{action, ids}`、20s 超时、失败回滚 | 用 route mock Worker：断言 `POST /sync`、口令头和 `favorite_add` 请求体；成功后待提交清零、卡片乐观更新、收藏量 +1；失败保留待提交、显示错误 toast、仍可走 Issue，重试后清空 | 通过（Worker 为前端 mock） |
| 16 | 配置后抽屉取消收藏 | `FavoritesDrawer` → `onToggleFavorite` | 检查调用动作 `favorite_remove` 与计数同步 | 断言 `favorite_remove` 请求；抽屉条目与顶部收藏量各减 1，待提交清零 | 通过（Worker 为前端 mock） |
| 17 | 配置后删除调用 Worker | `App.requestDelete`、`postSync('delete', ...)` | 检查乐观隐藏、成功移入 `syncedDeleted`、失败保留待提交 | 断言 `delete` 请求；成功后本地隐藏且待提交清空；失败显示待提交横幅、保留 Issue 兜底、给出错误提示，撤销可恢复 | 通过（Worker 为前端 mock） |
| 18 | 章节大纲展开 | `ArticleCard` `.card-outline` | 检查 `<details>`、详情数据合并与展开时触发按需加载 | 点击 summary 后大纲列表项 > 0 | 通过 |
| 19 | 首段展开 / 收起 | `ArticleCard` `.intro-toggle` | 检查 `introOpen` 与 78 字阈值 | 未在 `ui_matrix.py` 中断言 | 仅静态核验 |
| 20 | 阅读原文 / 标题外链 | `ArticleCard` `.card-title a`、`.card-link` | 检查 `article.url` 与 `target="_blank"` | 标题 href 以 http 开头；阅读原文链接存在 | 通过 |
| 21 | 贴链接页 | `SubmitPage.jsx`（懒加载） | 检查 `#/submit` 路由与 lazy import | 导航后 `.submit-page` 出现并加载 `SubmitPage` chunk | 通过 |
| 22 | 单篇文章入库 Issue | `SubmitPage` URL 解析 + `issue.href` | 检查 `AGENTHOT_URL`、`AGENTHOT_TITLE` 模板与仓库地址 | 输入美团链接后识别来源，Issue href 含 `AGENTHOT_URL` 且指向实际仓库 | 通过（未真实提交 Issue） |
| 23 | 微信单篇提示 | `SubmitPage` `isWechat` 分支 | 检查 `mp.weixin.qq.com` 正则与单条抓取提示 | 输入微信链接后出现「只对这一条链接」提示 | 通过 |
| 24 | 旧主题页链接兼容 | `App.currentRoute`、`web/public/topics/index.html` | 检查 `#/topics` 归一为 `#/`，`/topics/` 静态跳转页 | 导航无「主题」入口；访问 `#/topics` 与 `/topics/` 均显示首页，hash 回到 `#/`，无主题页组件 | 通过 |
| 25 | 筛选行与移动端响应式 | `HomePage` `.chip-scroll`、`styles.css`、`FavoritesDrawer` | 检查横向滚动与移动端抽屉样式 | 公司 / 主题筛选行无横向溢出；390px 视口收藏抽屉满屏单列 | 通过（仅视口模拟） |
| 26 | 浏览器控制台无错误 | 全站 | — | 除 mock 失败的 500 响应外无 console error / pageerror | 通过 |
| 27 | 每日抓取 / 构建 / 发布 | `.github/workflows/crawl-deploy.yml`、`crawler/crawl_state.py` | 检查 guard → crawl → mark → build → docs → 提交 → 可选 EdgeOne；`agenthot-crawl` / `agenthot-data` 并发组 | 不执行真实抓取；`test_crawl_state.py`（10 项）与 `test_window.py`（12 项）覆盖状态与窗口 | 单测 / 静态 |
| 28 | Issue 补录快速通路 | `.github/workflows/ingest-issue.yml`、`crawler/url_ingest.py` | 检查 `AGENTHOT_URL` 提取、`build-articles.mjs` + `build-site-meta.mjs` 更新 `docs/data` | 不触发 Actions；`test_sites.py`（5 项）覆盖站点解析与单条微信 | 单测 / 静态 |
| 29 | 收藏 Issue 同步 | `.github/workflows/favorites.yml`、`crawler/favorites.py` | 检查 `favorites-sync` 标记、`favorite` 字段写入、重建 `docs`、评论并关闭 Issue | 不触发 Actions；`test_favorites.py`（15 项）覆盖解析、幂等与受保护标签过滤 | 单测 / 静态 |
| 30 | 删除 Issue 与墓碑防复活 | `.github/workflows/deleted.yml`、`crawler/deleted.py`、`web/scripts/build-articles.mjs` | 检查 `deleted-sync` 标记、`data/deleted.json` 写入、抓取与构建按 id / URL 过滤 | 不触发 Actions；`test_deleted.py`（18 项）与 `test_web_data_split.py` 删除过滤用例覆盖 | 单测 / 静态 |
| 31 | Worker `POST /sync` 接口 | `deploy/cron-worker/src/index.js` | 检查 CORS、`X-Sync-Key`、请求体校验、数量上限、触发 `quick-sync.yml` | 不访问真实 Worker；`worker_sync.test.mjs`（8 项）与 `test_worker_sync.py` 覆盖 | 单测 / 静态 |
| 32 | `quick-sync.yml` 快速同步 | `.github/workflows/quick-sync.yml`、`crawler/quick_sync.py` | 检查无变更不构建、有变更重建 `docs` 并提交 `articles.json` / `deleted.json` / `docs` | 不触发 Actions；`test_quick_sync.py`（7 项）覆盖收藏增删、删除与幂等 | 单测 / 静态 |
| 33 | LLM 两段分类与 title-only | `crawler/classify.py`、`crawler/store.py`、`crawler/overrides.py` | 检查 only-LLM、标签枚举与每篇最多 3 个、pending 重试、覆盖规则 | `test_classify_title_only.py`（7 项）与 `test_store_confidence.py`（5 项） | 单测 |
| 34 | 构建数据拆分与站点元数据 | `web/scripts/sync-data.mjs`、`build-articles.mjs`、`build-site-meta.mjs` | 检查索引字段、详情字段、`site-meta.json` 内容与墓碑过滤 | `test_web_data_split.py`（8 项） | 单测 |

## 未在浏览器中覆盖的部分

- 真实创建 GitHub Issue、Actions 抓取 / 构建 / 提交、EdgeOne 部署（需要仓库权限与网络，不在本地验证范围）。
- 真实 Cloudflare Worker 部署与 GitHub `workflow_dispatch`：前端用例使用 route mock，Worker 自身逻辑由 Node 测试覆盖。
- 旧版本机收藏导入横幅的实际点击（依赖旧 localStorage 数据，未在 `ui_matrix.py` 中断言）。
- 排序顺序、首段展开 / 收起只做静态核验，未在浏览器矩阵中断言。
- 移动端真机与 Safari；仅做 390px 视口响应式模拟。
- 首屏 LCP 与真实网络 RTT：本地静态服务器无法代表生产 CDN；只统计传输体积。
