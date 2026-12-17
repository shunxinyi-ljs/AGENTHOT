# AGENTHOT

> 读一点新的，留住想再读的。

一个自己用的国内大厂 Agent 技术文章聚合站，用来浏览文章、收纳收藏和补录链接。只保存标题、发布时间、原文链接、摘要与章节大纲，不保存全文。

[打开站点](https://shunxinyi-ljs.github.io/AGENTHOT/)

## 功能

- **阅览**：展示未收藏文章，支持搜索、公司 / 主题筛选和排序。
- **书架**：收藏后立即从阅览移入书架，取消收藏后回到阅览。
- **补录**：粘贴文章链接，生成 GitHub Issue，确认提交后自动抓取入库。
- **删除**：移除本站文章记录，并防止后续抓取重新收录。

## 架构

```text
技术博客 / RSS → Python 爬虫 → JSON 数据 → React 页面 → GitHub Pages

收藏 / 删除 → Cloudflare Worker 或 GitHub Issue → GitHub Actions → 更新站点
链接补录   → GitHub Issue → GitHub Actions → 更新站点
```

- **前端**：React 19 + Vite 6，静态页面，分为阅览、书架和补录三个入口。
- **数据**：存放在 `data/`，GitHub Actions 定时抓取和更新，无需数据库。
- **部署**：GitHub Pages 发布 `main` 分支的 `docs/`；可选 Worker 提供带口令的自动同步。

收藏与删除在本机立即生效，远端异步更新；配置 Worker 后自动提交，否则通过 Issue 手动提交，等待发布完成后刷新即可同步。
