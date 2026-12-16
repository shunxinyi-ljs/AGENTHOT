# AGENTHOT Cloudflare Worker（定时抓取兜底 + 写入接口）

这个 Worker 承担两件事：

1. **定时抓取兜底**：GitHub 的 `schedule` 事件偶发延迟或丢失。Worker 在每天北京时间 **08:05** 和 **08:35** 调用 `workflow_dispatch`，触发 `crawl-deploy.yml`。工作流内有当天幂等闸门：只要当天已成功抓取一次，后续触发都会在 guard job 直接跳过，不会重复抓取或提交数据。
2. **带口令的写入接口 `POST /sync`**：站点配置同步口令后，收藏 / 取消收藏 / 删除直接调用 Worker，由 Worker 用 `GITHUB_TOKEN` 触发 `.github/workflows/quick-sync.yml`，不再手动提交 GitHub Issue。未配置同步设置时，站点仍保留旧 Issue 流程作为兜底。

`GITHUB_TOKEN` 与 `SYNC_KEY` 都只保存在 Cloudflare Secret 中，不要写进 `wrangler.toml`、代码或仓库。Worker 不会打印或回显 `SYNC_KEY`。

## 需要准备

1. 一个免费的 Cloudflare 账号：https://dash.cloudflare.com/sign-up
2. 一个 GitHub fine-grained PAT：
   - 只授权 `shunxinyi-ljs/AGENTHOT` 这一个仓库（Repository access → Only select repositories）
   - 仓库权限只给 **Actions: Read and write**（Metadata 会自动只读）
   - 设置较短过期时间，泄露后可随时吊销
3. 一个自己设定的同步口令（任意足够长的随机字符串，只保存在 Cloudflare Secret 和浏览器 localStorage 里）。
4. 本机安装 Node.js 20+（Wrangler 4 的要求），或在 Cloudflare 控制台直接用浏览器操作。

## 方式一：Cloudflare 控制台手工部署（无需本机环境）

1. 登录 https://dash.cloudflare.com/ ，进入 **Workers & Pages**。
2. 打开已有 Worker `agenthot-cron`（没有就新建一个同名 Worker）。
3. 进入 **Edit code**（或 **Quick edit**），把 `deploy/cron-worker/src/index.js` 的**完整内容**粘贴覆盖编辑器里的代码，点击 **Deploy**。
4. 进入该 Worker 的 **Settings → Variables and Secrets**：
   - 确认已有 Secret `GITHUB_TOKEN`（没有则 **Add → Secret**，名称 `GITHUB_TOKEN`，值填上面的 GitHub PAT）。
   - **Add → Secret**，名称填 `SYNC_KEY`，值填你自己设定的同步口令，保存。
5. 仍在 **Settings → Trigger Events / Cron Triggers** 检查 cron：
   - 保留 `5 0 * * *`（北京时间 08:05）和 `35 0 * * *`（北京时间 08:35）。
   - 如果这里曾临时添加过 `*/5 * * * *`，点该条右侧的 Edit/Delete（垃圾桶）删除它，只保留上面两条。Cloudflare 的 Cron Trigger 使用 UTC。
6. 在 Worker 概览页复制正式地址，形如 `https://agenthot-cron.<你的子域>.workers.dev`。
7. 打开 AGENTHOT 站点，点顶部 **同步设置**，填入 Worker 地址和刚才设置的 `SYNC_KEY`，保存。之后卡片上的收藏 / 取消收藏 / 删除会直接调用 `POST /sync`；同步要等 GitHub Actions 跑完 `quick-sync.yml` 并重新构建 Pages，通常约 1 分钟，刷新后以站点数据为准。

## 方式二：Wrangler 命令行部署

```bash
cd deploy/cron-worker
npx wrangler login
npx wrangler secret put GITHUB_TOKEN   # 粘贴上一步创建的 PAT
npx wrangler secret put SYNC_KEY       # 输入自己设定的同步口令
npx wrangler deploy
```

仓库名、workflow 文件名和分支在 `wrangler.toml` 的 `[vars]` 中，可按需修改。

部署后可在 Cloudflare Dashboard → Workers & Pages → `agenthot-cron` → Settings → Trigger Events 看到两个 cron：

- `5 0 * * *`：北京时间 08:05
- `35 0 * * *`：北京时间 08:35

## 写入接口说明

- 路径：`POST /sync`；`OPTIONS /sync` 处理 CORS 预检；其他路径返回 `404`。
- 允许来源：正式站点 `https://shunxinyi-ljs.github.io`，以及本地开发地址 `http://localhost:<端口>` / `http://127.0.0.1:<端口>`。
- 认证：请求头 `X-Sync-Key` 与 Secret `SYNC_KEY` 对比；缺失或错误返回 `401`，未配置 `SYNC_KEY` 返回 `503`。
- 请求体：`{"action": "favorite_add" | "favorite_remove" | "delete", "ids": ["16 位十六进制 id", ...]}`。
  - `ids` 会去重，`favorite_add` / `favorite_remove` 最多 500 条，`delete` 最多 200 条；非法请求返回 `400`。
- 成功后 Worker 以 `ref=main` 触发 `quick-sync.yml`，传入 `action` 与逗号拼接的 `ids`（超过 GitHub `workflow_dispatch` 长度限制会返回 `400` 提示分批），返回 `202` JSON。
- 触发失败返回 `502` 与通用错误，不向浏览器泄露 GitHub 返回细节。

## 本地测试

```bash
cd deploy/cron-worker
npx wrangler dev --test-scheduled
# 另开终端：
curl "http://localhost:8787/__scheduled?cron=5+0+*+*+*"

# /sync 本地调试（需要 .dev.vars 里配置 SYNC_KEY 和 GITHUB_TOKEN）
curl -i -X POST "http://localhost:8787/sync" \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5173" \
  -H "X-Sync-Key: 你的口令" \
  -d '{"action":"favorite_add","ids":["0123456789abcdef"]}'
```

本地测试同样需要 `GITHUB_TOKEN`（可放在未提交的 `.dev.vars` 中），会真实触发一次 workflow。查看线上日志：

```bash
npx wrangler tail agenthot-cron
```

## 去重说明

Worker 不判断今天是否抓过，只负责触发；真正的去重由仓库里的 `data/last-crawl.json` 和工作流 guard job 完成。因此 08:05 已成功时，08:35 的触发、以及 GitHub 自己的 09:00/10:00/11:00 定时触发都会安全跳过。

`quick-sync.yml` 与抓取、Issue 同步共用 job 级 `concurrency: agenthot-data`（`cancel-in-progress: false`），写入串行执行；收藏 / 删除本身幂等，重复或未知 id 不会产生额外变更。
