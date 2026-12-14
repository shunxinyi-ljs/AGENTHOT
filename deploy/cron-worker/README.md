# AGENTHOT 定时抓取兜底 Worker

GitHub 的 `schedule` 事件偶发延迟或丢失。这个 Cloudflare Worker 在每天北京时间 **08:05** 和 **08:35** 调用 `workflow_dispatch`，触发 `crawl-deploy.yml`。工作流内有当天幂等闸门：只要当天已成功抓取一次，后续触发都会在 guard job 直接跳过，不会重复抓取或提交数据。

当前目录只包含配置和代码，**尚未部署**。

## 需要准备

1. 一个免费的 Cloudflare 账号：https://dash.cloudflare.com/sign-up
2. 一个 GitHub fine-grained PAT：
   - 只授权 `shunxinyi-ljs/AGENTHOT` 这一个仓库（Repository access → Only select repositories）
   - 仓库权限只给 **Actions: Read and write**（Metadata 会自动只读）
   - 设置较短过期时间，泄露后可随时吊销
3. 本机安装 Node.js 20+（Wrangler 4 的要求）。

## 配置与部署

```bash
cd deploy/cron-worker
npx wrangler login
npx wrangler secret put GITHUB_TOKEN   # 粘贴上一步创建的 PAT
npx wrangler deploy
```

`GITHUB_TOKEN` 只保存在 Cloudflare Secret 中，不要写进 `wrangler.toml`、代码或仓库。仓库名、workflow 文件名和分支在 `wrangler.toml` 的 `[vars]` 中，可按需修改。

部署后可在 Cloudflare Dashboard → Workers & Pages → `agenthot-cron` → Settings → Trigger Events 看到两个 cron：

- `5 0 * * *`：北京时间 08:05
- `35 0 * * *`：北京时间 08:35

Cloudflare 的 Cron Trigger 使用 UTC。

## 本地测试

```bash
cd deploy/cron-worker
npx wrangler dev --test-scheduled
# 另开终端：
curl "http://localhost:8787/__scheduled?cron=5+0+*+*+*"
```

本地测试同样需要 `GITHUB_TOKEN`（可放在未提交的 `.dev.vars` 中），会真实触发一次 workflow。查看线上日志：

```bash
npx wrangler tail agenthot-cron
```

## 去重说明

Worker 不判断今天是否抓过，只负责触发；真正的去重由仓库里的 `data/last-crawl.json` 和工作流 guard job 完成。因此 08:05 已成功时，08:35 的触发、以及 GitHub 自己的 09:00/10:00/11:00 定时触发都会安全跳过。
