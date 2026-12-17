"""功能点击矩阵的浏览器验证脚本（手动运行，不属于 unittest 套件）。

用法：
    python3 tests/ui_matrix.py [--dist web/dist] [--port 4173]

需要本机已安装 Playwright Chromium：
    python3 -m playwright install chromium
"""

import argparse
import functools
import http.server
import json
import re
import socketserver
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crawler.deleted import filter_deleted, load_tombstones  # noqa: E402

FAILURES = []
EXPECTED_REPO = "shunxinyi-ljs/AGENTHOT"
EXPECTED_ISSUE_PREFIX = f"https://github.com/{EXPECTED_REPO}/issues/new?"


def check(name, condition, detail=""):
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {name}{' — ' + detail if detail else ''}")
    if not condition:
        FAILURES.append(name)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve(directory, port):
    handler = functools.partial(QuietHandler, directory=str(directory))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


def result_count(page):
    return int(page.locator(".result-line strong").nth(1).inner_text())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", default=str(ROOT / "web" / "dist"))
    parser.add_argument("--port", type=int, default=4173)
    args = parser.parse_args()

    dist = Path(args.dist).resolve()
    if not (dist / "index.html").exists():
        sys.exit(f"missing build: {dist}/index.html (run npm run build first)")

    articles, _ = filter_deleted(
        json.loads((ROOT / "data" / "articles.json").read_text(encoding="utf-8")),
        load_tombstones(ROOT / "data" / "deleted.json"),
    )
    index_total = len(articles)
    visible_articles = [row for row in articles if row.get("is_agent") is not False and row.get("favorite") is not True]
    visible_total = len(visible_articles)
    all_agent_total = sum(1 for row in articles if row.get("is_agent") is not False)
    sample_title = next(row["title"] for row in visible_articles if len(row.get("title") or "") > 12)
    favorite_total = sum(1 for row in articles if row.get("favorite") is True)

    httpd = serve(dist, args.port)
    base = f"http://127.0.0.1:{args.port}/"
    requests = []
    console_errors = []
    native_dialogs = []

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("request", lambda req: requests.append(req.url))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            page.on("dialog", lambda dialog: (native_dialogs.append(dialog.message), dialog.dismiss()))

            # 1. 首屏只取索引
            page.goto(base, wait_until="networkidle")
            page.wait_for_selector(".card")
            page.wait_for_timeout(2200)

            data_requests = [url for url in requests if "/data/" in url]
            check("阅览只展示未收藏文章", page.locator(".card").count() == visible_total, f"{page.locator('.card').count()}/{visible_total}")
            published_favorite_urls = {row["url"] for row in articles if row.get("favorite") is True}
            reading_urls = set(page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"))
            check("已发布收藏不出现在阅览", not reading_urls.intersection(published_favorite_urls))
            check("首次加载不请求完整 articles.json", not any("data/articles.json" in url for url in data_requests))
            check("首次加载请求文章索引", any("articles-index.json" in url for url in data_requests))
            check("详情文件按需加载", any("articles-details.json" in url for url in data_requests))
            check("详情加载后出现章节大纲", page.locator(".card-outline").count() > 0)

            index_cache = page.evaluate("JSON.parse(localStorage.getItem('agenthot:articles-index:v1') || 'null')")
            details_cache = page.evaluate("JSON.parse(localStorage.getItem('agenthot:articles-details:v1') || 'null')")
            check("文章索引写入本地缓存", bool(index_cache) and len(index_cache.get("rows", [])) == index_total)
            check("文章详情写入本地缓存", bool(details_cache) and len(details_cache.get("rows", [])) == index_total)

            # 2. 公司筛选
            check("默认收起筛选，首屏留给文章", page.locator("#article-filters").get_attribute("hidden") is not None)
            page.locator(".filter-toggle").click()
            check("筛选可展开", page.locator("#article-filters").is_visible())
            company_chips = page.locator(".filter-row").filter(has_text="公司").locator(".chip")
            full_count = result_count(page)
            company_chips.nth(1).click()
            expected = int(company_chips.nth(1).locator("em").inner_text())
            check("公司筛选生效", result_count(page) == expected, f"{result_count(page)}/{expected}")
            check("公司筛选结果非全量", result_count(page) <= full_count)
            company_chips.nth(0).click()
            check("公司筛选可恢复全部", result_count(page) == full_count)

            # 3. 搜索
            search = page.locator('input[aria-label="搜索文章"]')
            search.fill(sample_title[:8])
            page.wait_for_timeout(150)
            check("搜索有结果", result_count(page) >= 1, sample_title[:8])
            check("搜索结果被收窄", result_count(page) <= full_count)
            page.locator(".search-clear").click()
            check("清空搜索恢复全量", result_count(page) == full_count)

            # 4. 主题筛选
            topic_chips = page.locator(".chip--topic")
            if topic_chips.count():
                topic_chips.first.click()
                page.wait_for_timeout(100)
                filtered = result_count(page)
                check("主题筛选生效", 0 < filtered <= full_count, f"{filtered}/{full_count}")
                page.locator(".filter-toggle").click()
                check("收起后仍能看到已选主题", page.locator(".result-line .active-filter-name").count() == 1)
                check("收起后清除入口仍可见", page.locator(".text-btn").is_visible())
                page.locator(".filter-toggle").click()
                topic_chips.first.click()
                check("主题筛选可取消", result_count(page) == full_count)
                if topic_chips.count() >= 2:
                    topic_chips.nth(0).click()
                    topic_chips.nth(1).click()
                    check("主题多选保留", page.locator('.chip--topic[aria-pressed="true"]').count() == 2)
                    page.locator(".text-btn").click()
                    check("清除多选恢复全量", result_count(page) == full_count)
            else:
                check("主题筛选生效", False, "没有主题 chip")

            # 5. 收藏按钮 -> 待提交 -> 提交收藏链接
            first_card = page.locator(".card").first
            moved_url = first_card.locator(".card-title a").get_attribute("href")
            first_card.locator(".card-fav").click()
            check("收藏进入待提交", "待提交 1 条" in page.locator(".pending-pill").inner_text())
            check("待提交收藏立即移出阅览", page.locator(".card").count() == visible_total - 1 and moved_url not in page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"))
            check("收藏后阅览计数更新", result_count(page) == visible_total - 1)
            check("待提交收藏计入书架数量", int(page.locator(".favorite-count").inner_text()) == favorite_total + 1)
            submit_link = page.locator("a.primary-btn").filter(has_text="提交收藏")
            check("提交收藏生成 Issue 链接", submit_link.count() == 1 and "issues/new" in submit_link.get_attribute("href"))
            check("收藏 Issue 指向实际仓库", submit_link.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX), submit_link.get_attribute("href"))
            check("Issue 链接包含收藏指令", "favorites-sync" in submit_link.get_attribute("href"))

            # 6. 刷新后待提交队列仍在
            page.reload(wait_until="networkidle")
            page.wait_for_selector(".card")
            check("刷新后待提交队列保留", "待提交 1 条" in page.locator(".pending-pill").inner_text())
            check("刷新后待提交收藏仍不在阅览", moved_url not in page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"))
            page.locator(".nav .favorite-btn").click()
            page.wait_for_selector(".favorites-page")
            moved_shelf_card = page.locator(".favorite-item").filter(has=page.locator(f'.card-title a[href="{moved_url}"]'))
            check("待提交收藏立即进入书架", moved_shelf_card.count() == 1)
            check("书架明确显示待同步收藏", moved_shelf_card.locator(".card-fav").inner_text().strip() == "待同步收藏")
            check("书架不谎称本机队列已同步", "含本机待同步" in page.locator(".collection-note").inner_text())
            moved_shelf_card.locator(".card-fav").click()
            check("可在书架撤回待提交收藏", "待提交 0 条" in page.locator(".pending-pill").inner_text() and moved_shelf_card.count() == 0)
            page.locator(".nav-link").filter(has_text="阅览").click()
            page.wait_for_selector(".home")
            check("撤回收藏返回阅览", moved_url in page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"))

            # 7. 书架是同级页面，支持直接访问与历史导航
            check("我的筛选栏已移除", page.locator(".filter-row").filter(has_text="我的").count() == 0)
            check("导航数量为收藏量", int(page.locator(".favorite-count").inner_text()) == favorite_total)
            page.locator(".filter-toggle").click()
            check(
                "公司/主题筛选无横向溢出",
                page.locator(".filter-row .chip-scroll").evaluate_all(
                    "els => els.every((el) => el.scrollWidth <= el.clientWidth + 1)"
                ),
            )
            page.locator(".nav .favorite-btn").click()
            page.wait_for_selector(".favorites-page")
            check("书架页面懒加载", any("FavoritesPage" in url for url in requests))
            check("书架是独立路由", page.evaluate("location.hash") == "#/favorites")
            check("我的收藏标题", page.locator(".shelf-toolbar h2").inner_text().strip() == "我的收藏")
            check("书架条数", page.locator(".favorite-item").count() == favorite_total)
            check("书架复用文章卡片", page.locator(".favorite-grid .card").count() == favorite_total)
            shelf_width = page.locator(".favorites-page").bounding_box()["width"]
            check("桌面端书架使用完整阅读画布", shelf_width >= 900, f"{shelf_width:.0f}px")
            if favorite_total >= 2:
                cols = page.locator(".favorite-grid").evaluate(
                    "el => getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length"
                )
                check("书架桌面三列网格", cols == 3, str(cols))
            if favorite_total:
                first_fav_href = page.locator(".favorite-grid .card .card-title a").first.get_attribute("href")
                check("收藏条目链接原文", bool(first_fav_href and first_fav_href.startswith("http")))
                page.locator(".favorite-grid .card-fav").first.click()
                check("未配置同步时取消收藏移出书架", page.locator(".favorite-item").count() == favorite_total - 1)
                page.locator(".nav-link").filter(has_text="阅览").click()
                page.wait_for_selector(".home")
                restored_card = page.locator(".card").filter(has=page.locator(f'.card-title a[href="{first_fav_href}"]'))
                check("待提交取消收藏进入阅览", restored_card.count() == 1 and restored_card.locator(".card-fav").inner_text().strip() == "待同步取消")
                restored_card.locator(".card-fav").click()
                check("撤回取消收藏后移回书架", restored_card.count() == 0 and result_count(page) == visible_total)
                page.locator(".nav .favorite-btn").click()
                page.wait_for_selector(".favorites-page")
            page.reload(wait_until="networkidle")
            page.wait_for_selector(".favorites-page")
            check("书架可直接访问和刷新", page.locator(".favorite-item").count() == favorite_total)
            if favorite_total:
                page.locator(".favorite-grid .card-del").first.click()
                page.wait_for_selector(".confirm-dialog")
                shelf_confirm_desc = page.locator(".confirm-desc").inner_text()
                check(
                    "书架删除入口使用同一确认弹窗",
                    page.locator(".confirm-backdrop").count() == 1
                    and "不可恢复" in shelf_confirm_desc
                    and "不会再次抓回" in shelf_confirm_desc,
                )
                page.locator(".confirm-dialog button").filter(has_text="取消").click()
                page.wait_for_timeout(100)
                check(
                    "书架取消删除不改变书架",
                    page.locator(".favorite-item").count() == favorite_total
                    and page.locator(".confirm-dialog").count() == 0,
                )
            page.locator(".nav-link").filter(has_text="阅览").click()
            page.wait_for_selector(".home")
            check("书架可返回阅览", page.locator(".favorites-page").count() == 0)
            page.go_back(wait_until="networkidle")
            page.wait_for_selector(".favorites-page")
            check("浏览器后退返回书架", page.evaluate("location.hash") == "#/favorites")
            page.go_forward(wait_until="networkidle")
            page.wait_for_selector(".home")
            check("浏览器前进返回阅览", page.locator(".card").count() == visible_total)

            page.set_viewport_size({"width": 390, "height": 844})
            page.locator(".nav .favorite-btn").click()
            page.wait_for_selector(".favorites-page")
            check("手机端书架无横向溢出", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            if favorite_total >= 2:
                mobile_cols = page.locator(".favorite-grid").evaluate(
                    "el => getComputedStyle(el).gridTemplateColumns.split(' ').filter(Boolean).length"
                )
                check("手机端书架单列", mobile_cols == 1, str(mobile_cols))
            page.locator(".nav-link").filter(has_text="阅览").click()
            page.wait_for_selector(".home")
            page.set_viewport_size({"width": 1280, "height": 900})

            # 8. 首段与章节大纲展开
            intro_card = page.locator(".card").filter(has=page.locator(".intro-toggle")).first
            intro_before = intro_card.locator(".card-intro").inner_text()
            intro_card.locator(".intro-toggle").click()
            check("首段可展开完整摘录", "is-open" in intro_card.locator(".card-intro").get_attribute("class") and len(intro_card.locator(".card-intro").inner_text()) >= len(intro_before))
            intro_card.locator(".intro-toggle").click()
            check("首段可收起", intro_card.locator(".card-intro").inner_text() == intro_before)
            outline_card = page.locator(".card").filter(has=page.locator(".card-outline")).first
            if outline_card.count():
                outline_card.locator(".card-outline summary").click()
                check("章节大纲可展开", outline_card.locator(".card-outline li").count() > 0)
            else:
                check("章节大纲可展开", False, "没有带大纲的卡片")

            # 9. 阅读原文 / 标题外链
            href = page.locator(".card .card-title a").first.get_attribute("href")
            check("标题链接指向原文", bool(href and href.startswith("http")))
            check("阅读原文链接存在", page.locator(".card .card-link").first.count() == 1)

            # 9. 永久删除 -> 自定义确认弹窗 -> 待提交 -> 撤销
            before_delete = page.locator(".card").count()
            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_selector(".confirm-dialog")
            confirm_dialog = page.locator(".confirm-dialog")
            confirm_desc = page.locator(".confirm-desc").inner_text()
            check(
                "删除确认使用自定义弹窗",
                page.locator(".confirm-backdrop").count() == 1
                and confirm_dialog.get_attribute("role") == "alertdialog"
                and "不可恢复" in confirm_desc
                and "不会再次抓回" in confirm_desc,
            )
            check(
                "删除确认按钮为取消和确定",
                page.locator(".confirm-actions button").all_inner_texts() == ["取消", "确定"]
                and "primary-btn" in (page.locator(".confirm-actions button").filter(has_text="确定").get_attribute("class") or ""),
            )
            confirm_box = confirm_dialog.bounding_box()
            check(
                "删除确认弹窗居中显示",
                bool(confirm_box)
                and abs(confirm_box["x"] + confirm_box["width"] / 2 - 640) <= 2
                and abs(confirm_box["y"] + confirm_box["height"] / 2 - 450) <= 2,
                f"{confirm_box['x'] + confirm_box['width'] / 2:.0f},{confirm_box['y'] + confirm_box['height'] / 2:.0f}" if confirm_box else "",
            )
            page.locator(".confirm-dialog button").filter(has_text="取消").click()
            page.wait_for_timeout(100)
            check(
                "取消确认不删除",
                page.locator(".confirm-dialog").count() == 0
                and page.locator(".card").count() == before_delete
                and page.locator(".delete-banner").count() == 0,
            )

            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_selector(".confirm-dialog")
            page.keyboard.press("Escape")
            page.wait_for_timeout(100)
            check(
                "Esc 取消删除确认",
                page.locator(".confirm-dialog").count() == 0 and page.locator(".card").count() == before_delete,
            )

            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_selector(".confirm-dialog")
            page.keyboard.press("Enter")
            page.wait_for_timeout(100)
            check(
                "回车确认删除",
                page.locator(".confirm-dialog").count() == 0 and page.locator(".card").count() == before_delete - 1,
            )
            check("删除后卡片立即消失", page.locator(".card").count() == before_delete - 1)
            delete_banner = page.locator(".delete-banner")
            check(
                "显示待提交删除数量",
                delete_banner.count() == 1 and "已删除 1 条，待提交" in delete_banner.inner_text(),
            )
            delete_link = delete_banner.locator("a.danger-btn")
            check(
                "提交删除生成 Issue 链接",
                delete_link.count() == 1 and "issues/new" in delete_link.get_attribute("href"),
            )
            check("删除 Issue 指向实际仓库", delete_link.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX), delete_link.get_attribute("href"))
            check("Issue 链接包含删除指令", "deleted-sync" in delete_link.get_attribute("href"))
            deleted_cache = page.evaluate(
                "JSON.parse(localStorage.getItem('agenthot:deleted-queue:v1') || 'null')"
            )
            check("删除队列写入本地存储", bool(deleted_cache) and len(deleted_cache) == 1)

            page.reload(wait_until="networkidle")
            page.wait_for_selector(".card")
            check("刷新后已删文章不出现", page.locator(".card").count() == before_delete - 1)
            check(
                "刷新后待提交删除保留",
                "已删除 1 条，待提交" in page.locator(".delete-banner").inner_text(),
            )
            page.locator(".delete-banner button").filter(has_text="撤销最近一条").click()
            page.wait_for_timeout(100)
            check("撤销删除恢复卡片", page.locator(".card").count() == before_delete)
            check("撤销后待提交清空", page.locator(".delete-banner").count() == 0)

            # 10. 同步设置：配置后直接调用 Worker，失败保留 Issue 兜底
            page_origin = base.rstrip("/")
            sync_requests = []
            sync_fail = {"count": 0}

            def handle_sync(route):
                req = route.request
                cors = {
                    "Access-Control-Allow-Origin": page_origin,
                    "Access-Control-Allow-Methods": "POST, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type, X-Sync-Key",
                }
                if req.method == "OPTIONS":
                    route.fulfill(status=204, headers=cors, body="")
                    return
                try:
                    body = req.post_data_json
                except Exception:
                    body = None
                sync_requests.append(
                    {
                        "method": req.method,
                        "url": req.url,
                        "headers": req.headers,
                        "body": body,
                    }
                )
                headers = {**cors, "Content-Type": "application/json"}
                if sync_fail["count"] > 0:
                    sync_fail["count"] -= 1
                    route.fulfill(status=500, headers=headers, body=json.dumps({"error": "模拟失败"}))
                else:
                    route.fulfill(
                        status=202,
                        headers=headers,
                        body=json.dumps({"ok": True, "accepted": True}),
                    )

            page.route("https://agenthot-sync.test/**", handle_sync)

            page.locator(".sync-settings-btn").click()
            page.wait_for_selector(".sync-dialog")
            check("同步设置显示未配置", "未配置" in page.locator(".sync-status").inner_text())
            page.locator('input[aria-label="Worker 地址"]').fill("https://agenthot-sync.test/")
            page.locator('input[aria-label="同步口令 SYNC_KEY"]').fill("test-sync-key-123")
            page.locator(".sync-dialog button").filter(has_text="保存设置").click()
            page.wait_for_timeout(150)
            check("同步设置对话框关闭", page.locator(".sync-dialog").count() == 0)
            sync_cfg = page.evaluate("JSON.parse(localStorage.getItem('agenthot:sync-config:v1') || 'null')")
            check(
                "同步设置写入本地存储",
                bool(sync_cfg)
                and sync_cfg.get("url") == "https://agenthot-sync.test"
                and sync_cfg.get("key") == "test-sync-key-123",
            )
            check("顶部显示同步已配置", "is-on" in (page.locator(".sync-settings-btn").get_attribute("class") or ""))
            page.locator(".sync-settings-btn").click()
            page.wait_for_selector(".sync-dialog")
            check("同步设置显示已配置", "已配置" in page.locator(".sync-status").inner_text())
            page.locator('.sync-dialog .icon-btn[aria-label="关闭同步设置"]').click()

            def find_unfavorited_index():
                cards = page.locator(".card")
                for idx in range(cards.count()):
                    label = cards.nth(idx).locator(".card-fav span").inner_text().strip()
                    if label == "收藏":
                        return idx
                return -1

            fav_index = find_unfavorited_index()
            check("找到未收藏卡片", fav_index >= 0)
            before_fav_count = int(page.locator(".header-stat").inner_text().split()[0])
            before_reqs = len(sync_requests)
            synced_favorite_url = page.locator(".card").nth(fav_index).locator(".card-title a").get_attribute("href")
            reading_before_favorite = page.locator(".card").count()
            page.locator(".card").nth(fav_index).locator(".card-fav").click()
            page.wait_for_timeout(400)
            new_reqs = sync_requests[before_reqs:]
            req = new_reqs[-1] if new_reqs else None
            check(
                "配置后收藏调用 POST /sync",
                len(new_reqs) == 1
                and req["method"] == "POST"
                and req["url"] == "https://agenthot-sync.test/sync",
            )
            check("POST /sync 携带口令头", bool(req) and req["headers"].get("x-sync-key") == "test-sync-key-123")
            check(
                "收藏请求体符合约定",
                bool(req)
                and req["body"].get("action") == "favorite_add"
                and len(req["body"].get("ids") or []) == 1
                and bool(re.fullmatch(r"[0-9a-f]{16}", req["body"]["ids"][0])),
            )
            check("收藏成功后待提交清零", "待提交 0 条" in page.locator(".pending-pill").inner_text())
            check(
                "收藏成功后移出阅览",
                page.locator(".card").count() == reading_before_favorite - 1
                and synced_favorite_url not in page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"),
            )
            after_fav_count = int(page.locator(".header-stat").inner_text().split()[0])
            check("收藏计数同步更新", after_fav_count == before_fav_count + 1)

            fail_index = find_unfavorited_index()
            check("找到失败测试卡片", fail_index >= 0)
            sync_fail["count"] = 1
            before_reqs = len(sync_requests)
            failed_favorite_url = page.locator(".card").nth(fail_index).locator(".card-title a").get_attribute("href")
            page.locator(".card").nth(fail_index).locator(".card-fav").click()
            page.wait_for_timeout(400)
            check("失败重试仍调用 POST /sync", len(sync_requests) == before_reqs + 1)
            check("同步失败保留待提交队列", "待提交 1 条" in page.locator(".pending-pill").inner_text())
            check("同步失败给出错误提示", "同步失败" in page.locator(".toast").inner_text())
            fallback_link = page.locator("a.primary-btn").filter(has_text="提交收藏")
            check(
                "同步失败仍可提交收藏 Issue",
                fallback_link.count() == 1
                and fallback_link.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX)
                and "favorites-sync" in fallback_link.get_attribute("href"),
            )
            check("失败的本机收藏仍移出阅览", failed_favorite_url not in page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"))
            page.locator(".nav .favorite-btn").click()
            page.wait_for_selector(".favorites-page")
            failed_shelf_card = page.locator(".favorite-item").filter(has=page.locator(f'.card-title a[href="{failed_favorite_url}"]'))
            check("失败收藏在书架明确待同步", failed_shelf_card.locator(".card-fav").inner_text().strip() == "待同步收藏")
            check("重试按钮明确重试任务", "重试" in failed_shelf_card.locator(".card-fav").get_attribute("title"))
            before_reqs = len(sync_requests)
            failed_shelf_card.locator(".card-fav").click()
            page.wait_for_timeout(400)
            retry_req = sync_requests[-1] if len(sync_requests) == before_reqs + 1 else None
            check(
                "失败后可重试并清空待提交",
                bool(retry_req)
                and retry_req["body"].get("action") == "favorite_add"
                and "待提交 0 条" in page.locator(".pending-pill").inner_text(),
            )

            shelf_fav_total = int(page.locator(".favorite-count").inner_text())
            page.locator(".nav .favorite-btn").click()
            page.wait_for_selector(".favorites-page")
            check("配置后书架计数一致", page.locator(".favorite-item").count() == shelf_fav_total)
            before_reqs = len(sync_requests)
            removed_favorite_url = page.locator(".favorite-grid .card .card-title a").first.get_attribute("href")
            page.locator(".favorite-grid .card .card-fav").first.click()
            page.wait_for_timeout(400)
            remove_req = sync_requests[-1] if len(sync_requests) == before_reqs + 1 else None
            check(
                "书架取消收藏调用 POST /sync",
                bool(remove_req) and remove_req["body"].get("action") == "favorite_remove",
            )
            check(
                "取消收藏后书架与计数更新",
                page.locator(".favorite-item").count() == shelf_fav_total - 1
                and int(page.locator(".header-stat").inner_text().split()[0]) == shelf_fav_total - 1
                and "待提交 0 条" in page.locator(".pending-pill").inner_text(),
            )
            sync_fail["count"] = 1
            failed_remove_url = page.locator(".favorite-grid .card-title a").first.get_attribute("href")
            before_reqs = len(sync_requests)
            page.locator(".favorite-grid .card-fav").first.click()
            page.wait_for_timeout(400)
            check("取消收藏失败保留待提交操作", len(sync_requests) == before_reqs + 1 and "待提交 1 条" in page.locator(".pending-pill").inner_text())
            page.locator(".nav-link").filter(has_text="阅览").click()
            page.wait_for_selector(".home")
            check("取消收藏后恢复到阅览", removed_favorite_url in page.locator(".card-title a").evaluate_all("els => els.map(el => el.href)"))
            failed_remove_card = page.locator(".card").filter(has=page.locator(f'.card-title a[href="{failed_remove_url}"]'))
            check("失败取消在阅览明确待同步", failed_remove_card.count() == 1 and failed_remove_card.locator(".card-fav").inner_text().strip() == "待同步取消")
            before_reqs = len(sync_requests)
            failed_remove_card.locator(".card-fav").click()
            page.wait_for_timeout(400)
            check("失败取消重试仍是取消而非收藏", len(sync_requests) == before_reqs + 1 and sync_requests[-1]["body"].get("action") == "favorite_remove" and "待提交 0 条" in page.locator(".pending-pill").inner_text())

            before_cards = page.locator(".card").count()
            before_reqs = len(sync_requests)
            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_selector(".confirm-dialog")
            page.locator(".confirm-dialog button").filter(has_text="确定").click()
            page.wait_for_timeout(400)
            delete_req = sync_requests[-1] if len(sync_requests) == before_reqs + 1 else None
            check(
                "配置后删除调用 POST /sync",
                bool(delete_req) and delete_req["body"].get("action") == "delete",
            )
            check(
                "删除成功后本地隐藏且无待提交条",
                page.locator(".card").count() == before_cards - 1
                and page.locator(".delete-banner").count() == 0,
            )
            delete_queue = page.evaluate(
                "JSON.parse(localStorage.getItem('agenthot:deleted-queue:v1') || '[]')"
            )
            check("删除成功后待删除队列清空", delete_queue == [])

            before_cards = page.locator(".card").count()
            sync_fail["count"] = 1
            before_reqs = len(sync_requests)
            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_selector(".confirm-dialog")
            page.locator(".confirm-dialog button").filter(has_text="确定").click()
            page.wait_for_timeout(400)
            check("删除失败请求已发出", len(sync_requests) == before_reqs + 1)
            failure_banner = page.locator(".delete-banner")
            check(
                "删除失败保留待提交删除",
                page.locator(".card").count() == before_cards - 1
                and failure_banner.count() == 1
                and "已删除 1 条，待提交" in failure_banner.inner_text(),
            )
            delete_fallback = failure_banner.locator("a.danger-btn")
            check(
                "删除失败仍可提交删除 Issue",
                delete_fallback.count() == 1
                and delete_fallback.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX)
                and "deleted-sync" in delete_fallback.get_attribute("href"),
            )
            check("删除失败给出错误提示", "同步失败" in page.locator(".toast").inner_text())
            failure_banner.locator("button").filter(has_text="撤销最近一条").click()
            page.wait_for_timeout(150)
            check(
                "撤销后恢复删除失败卡片",
                page.locator(".card").count() == before_cards
                and page.locator(".delete-banner").count() == 0,
            )

            page.locator(".sync-settings-btn").click()
            page.wait_for_selector(".sync-dialog")
            page.locator(".sync-dialog button").filter(has_text="清除设置").click()
            page.wait_for_timeout(150)
            check("清除同步设置后显示未配置", "未配置" in page.locator(".sync-status").inner_text())
            cleared_cfg = page.evaluate("localStorage.getItem('agenthot:sync-config:v1')")
            check("清除同步设置移除本地存储", cleared_cfg is None)
            page.locator('.sync-dialog .icon-btn[aria-label="关闭同步设置"]').click()
            page.wait_for_timeout(100)

            # 11. 贴链接页
            page.locator(".nav-link").filter(has_text="补录").click()
            page.wait_for_selector(".submit-page")
            check("贴链接页懒加载", any("SubmitPage" in url for url in requests))
            url_input = page.locator('.submit-card input[type="text"]').first
            url_input.fill("https://tech.meituan.com/2026/12/10/agent-eval.html")
            check("识别文章链接", "tech.meituan.com" in page.locator(".field-ok").first.inner_text())
            issue_anchor = page.locator("a.primary-btn").filter(has_text="打开 GitHub Issue")
            check("生成补录 Issue", issue_anchor.count() == 1 and "AGENTHOT_URL" in issue_anchor.get_attribute("href"))
            check("补录 Issue 指向实际仓库", issue_anchor.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX), issue_anchor.get_attribute("href"))
            check("可选信息默认收起", not page.locator(".optional-fields").get_attribute("open"))
            page.locator(".optional-fields summary").click()
            optional_inputs = page.locator(".optional-fields input")
            optional_inputs.nth(0).fill("标题" * 70)
            optional_inputs.nth(1).fill("美团技术团队")
            page.locator(".optional-fields textarea").fill("测试备注" * 150)
            check("可选标题保留120字限制", len(optional_inputs.nth(0).input_value()) == 120)
            check("备注保留500字限制", len(page.locator(".optional-fields textarea").input_value()) == 500)
            check("可选标题进入补录 Issue", "AGENTHOT_TITLE" in issue_anchor.get_attribute("href"))
            page.locator(".optional-fields summary").click()
            check("收起可选信息不丢失内容", len(optional_inputs.nth(0).input_value()) == 120)
            browser_context = page.context
            browser_context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base.rstrip("/"))
            page.locator(".submit-actions button").filter(has_text="复制 Issue 链接").click()
            page.wait_for_function("document.querySelector('.toast')?.textContent === 'Issue 链接已复制'")
            check("补录链接可复制", page.evaluate("navigator.clipboard.readText()") == issue_anchor.get_attribute("href"))
            url_input.fill("https://mp.weixin.qq.com/s/abcdefg")
            check("微信单篇提示", any("只对这一条链接" in text for text in page.locator(".field-ok").all_inner_texts()))
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator(".optional-fields summary").click()
            optional_inputs.nth(0).fill("手机补录测试")
            page.locator(".optional-fields textarea").fill("手机长备注测试" * 80)
            page.locator(".optional-fields summary").click()
            check("手机可选信息能填写和收起", not page.locator(".optional-fields").get_attribute("open") and optional_inputs.nth(0).input_value() == "手机补录测试")
            check("手机补录无横向溢出", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{base}#/submit", wait_until="networkidle")
            page.wait_for_selector(".submit-page")
            check("补录页面可直接访问", page.evaluate("location.hash") == "#/submit")

            # 12. 旧主题页链接兼容
            page.locator(".nav-link").filter(has_text="阅览").click()
            page.wait_for_selector(".card")
            check("主题页导航入口已移除", page.locator(".nav-link").filter(has_text="主题").count() == 0)
            page.goto(f"{base}#/topics", wait_until="networkidle")
            page.wait_for_selector(".card")
            check("旧 #/topics 链接重定向首页", page.evaluate("window.location.hash") in ("#/", ""))
            check("主题页组件已移除", page.locator(".topics-page").count() == 0)
            page.goto(f"{base}topics/", wait_until="networkidle")
            page.wait_for_selector(".card")
            check("旧 /topics 路径重定向首页", page.evaluate("window.location.hash") in ("#/", ""))

            check("未触发浏览器原生弹窗", not native_dialogs, "; ".join(native_dialogs[:3]))
            unexpected_errors = [msg for msg in console_errors if "status of 500" not in msg]
            check("无浏览器控制台错误", not unexpected_errors, "; ".join(unexpected_errors[:3]))

            loading_page = browser.new_page(viewport={"width": 390, "height": 844})
            held_index_requests = []
            loading_page.route("**/data/articles-index.json*", lambda route: held_index_requests.append(route))
            loading_page.goto(base, wait_until="domcontentloaded")
            loading_page.wait_for_selector(".state-panel")
            check("加载状态有明确文字", "正在加载文章索引" in loading_page.locator(".state-panel").inner_text())
            index_rows = json.loads((dist / "data" / "articles-index.json").read_text(encoding="utf-8"))
            for row in index_rows:
                row["favorite"] = False
            for route in held_index_requests:
                route.fulfill(status=200, content_type="application/json", body=json.dumps(index_rows))
            loading_page.wait_for_selector(".card")
            check("加载完成后显示文章", loading_page.locator(".card").count() == all_agent_total)
            loading_page.locator(".nav .favorite-btn").click()
            loading_page.wait_for_selector(".shelf-empty")
            check("空书架有明确说明", "书架还空着" in loading_page.locator(".shelf-empty").inner_text())
            loading_page.locator(".shelf-empty button").click()
            loading_page.wait_for_selector(".home .card")
            check("空书架可返回阅览", loading_page.locator(".home .card").count() == all_agent_total)
            loading_page.close()

            error_page = browser.new_page()
            error_page.route("**/data/articles-index.json*", lambda route: route.abort())
            error_page.goto(base, wait_until="networkidle")
            error_page.wait_for_selector(".state-panel--error")
            check("数据失败显示错误状态", "数据加载失败" in error_page.locator(".state-panel--error").inner_text())
            error_page.close()

            browser.close()
    finally:
        httpd.shutdown()

    if FAILURES:
        print(f"\n{len(FAILURES)} 项失败：{', '.join(FAILURES)}")
        sys.exit(1)
    print("\n全部功能点击检查通过。")


if __name__ == "__main__":
    main()
