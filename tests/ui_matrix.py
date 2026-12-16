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
    visible_total = sum(1 for row in articles if row.get("is_agent") is not False)
    visible_articles = [row for row in articles if row.get("is_agent") is not False]
    sample_title = next(row["title"] for row in visible_articles if len(row.get("title") or "") > 12)
    favorite_total = sum(1 for row in articles if row.get("favorite") is True)

    httpd = serve(dist, args.port)
    base = f"http://127.0.0.1:{args.port}/"
    requests = []
    console_errors = []

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("request", lambda req: requests.append(req.url))
            page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
            page.on("pageerror", lambda err: console_errors.append(str(err)))

            # 1. 首屏只取索引
            page.goto(base, wait_until="networkidle")
            page.wait_for_selector(".card")
            page.wait_for_timeout(2200)

            data_requests = [url for url in requests if "/data/" in url]
            check("首页渲染文章卡片", page.locator(".card").count() == visible_total, f"{page.locator('.card').count()}/{visible_total}")
            check("首次加载不请求完整 articles.json", not any("data/articles.json" in url for url in data_requests))
            check("首次加载请求文章索引", any("articles-index.json" in url for url in data_requests))
            check("详情文件按需加载", any("articles-details.json" in url for url in data_requests))
            check("详情加载后出现章节大纲", page.locator(".card-outline").count() > 0)

            index_cache = page.evaluate("JSON.parse(localStorage.getItem('agenthot:articles-index:v1') || 'null')")
            details_cache = page.evaluate("JSON.parse(localStorage.getItem('agenthot:articles-details:v1') || 'null')")
            check("文章索引写入本地缓存", bool(index_cache) and len(index_cache.get("rows", [])) == index_total)
            check("文章详情写入本地缓存", bool(details_cache) and len(details_cache.get("rows", [])) == index_total)

            # 2. 公司筛选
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
                topic_chips.first.click()
                check("主题筛选可取消", result_count(page) == full_count)
            else:
                check("主题筛选生效", False, "没有主题 chip")

            # 5. 收藏按钮 -> 待提交 -> 提交收藏链接
            first_card = page.locator(".card").first
            first_card.locator(".card-fav").click()
            check("收藏进入待提交", "待提交 1 条" in page.locator(".pending-pill").inner_text())
            submit_link = page.locator("a.primary-btn").filter(has_text="提交收藏")
            check("提交收藏生成 Issue 链接", submit_link.count() == 1 and "issues/new" in submit_link.get_attribute("href"))
            check("收藏 Issue 指向实际仓库", submit_link.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX), submit_link.get_attribute("href"))
            check("Issue 链接包含收藏指令", "favorites-sync" in submit_link.get_attribute("href"))

            # 6. 刷新后待提交队列仍在
            page.reload(wait_until="networkidle")
            page.wait_for_selector(".card")
            check("刷新后待提交队列保留", "待提交 1 条" in page.locator(".pending-pill").inner_text())
            page.locator(".card").first.locator(".card-fav").click()
            check("可移出待提交", "待提交 0 条" in page.locator(".pending-pill").inner_text())

            # 7. 右上角收藏按钮打开我的收藏抽屉
            check("我的筛选栏已移除", page.locator(".filter-row").filter(has_text="我的").count() == 0)
            check("收藏按钮旁数量为收藏量", f"{favorite_total} 篇" in page.locator(".header-stat").inner_text())
            check(
                "公司/主题筛选无横向溢出",
                page.locator(".filter-row .chip-scroll").evaluate_all(
                    "els => els.every((el) => el.scrollWidth <= el.clientWidth + 1)"
                ),
            )
            page.locator(".header-actions .favorite-btn").click()
            page.wait_for_selector(".drawer")
            check("收藏抽屉懒加载", any("FavoritesDrawer" in url for url in requests))
            check("我的收藏抽屉标题", page.locator(".drawer h2").inner_text().strip() == "我的收藏")
            check("我的收藏抽屉条数", page.locator(".favorite-item").count() == favorite_total)
            if favorite_total:
                first_fav_href = page.locator(".favorite-item-title").first.get_attribute("href")
                check("收藏条目链接原文", bool(first_fav_href and first_fav_href.startswith("http")))
            page.locator('.drawer .icon-btn[aria-label="关闭我的收藏"]').click()
            check("收藏抽屉关闭", page.locator(".drawer").count() == 0)

            # 8. 章节大纲展开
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

            # 9. 永久删除 -> 待提交 -> 撤销
            before_delete = page.locator(".card").count()
            page.once("dialog", lambda dialog: dialog.dismiss())
            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_timeout(100)
            check(
                "取消确认不删除",
                page.locator(".card").count() == before_delete and page.locator(".delete-banner").count() == 0,
            )

            page.once("dialog", lambda dialog: dialog.accept())
            page.locator(".card").first.locator(".card-del").click()
            page.wait_for_timeout(100)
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

            # 10. 贴链接页
            page.locator(".nav-link").filter(has_text="贴链接").click()
            page.wait_for_selector(".submit-page")
            check("贴链接页懒加载", any("SubmitPage" in url for url in requests))
            url_input = page.locator('.submit-card input[type="text"]').first
            url_input.fill("https://tech.meituan.com/2026/12/10/agent-eval.html")
            check("识别文章链接", "tech.meituan.com" in page.locator(".field-ok").first.inner_text())
            issue_anchor = page.locator("a.primary-btn").filter(has_text="打开 GitHub Issue")
            check("生成补录 Issue", issue_anchor.count() == 1 and "AGENTHOT_URL" in issue_anchor.get_attribute("href"))
            check("补录 Issue 指向实际仓库", issue_anchor.get_attribute("href").startswith(EXPECTED_ISSUE_PREFIX), issue_anchor.get_attribute("href"))
            url_input.fill("https://mp.weixin.qq.com/s/abcdefg")
            check("微信单篇提示", any("只对这一条链接" in text for text in page.locator(".field-ok").all_inner_texts()))

            # 11. 旧主题页链接兼容
            page.locator(".nav-link").filter(has_text="文章流").click()
            page.wait_for_selector(".card")
            check("主题页导航入口已移除", page.locator(".nav-link").filter(has_text="主题").count() == 0)
            page.goto(f"{base}#/topics", wait_until="networkidle")
            page.wait_for_selector(".card")
            check("旧 #/topics 链接重定向首页", page.evaluate("window.location.hash") in ("#/", ""))
            check("主题页组件已移除", page.locator(".topics-page").count() == 0)
            page.goto(f"{base}topics/", wait_until="networkidle")
            page.wait_for_selector(".card")
            check("旧 /topics 路径重定向首页", page.evaluate("window.location.hash") in ("#/", ""))

            check("无浏览器控制台错误", not console_errors, "; ".join(console_errors[:3]))

            browser.close()
    finally:
        httpd.shutdown()

    if FAILURES:
        print(f"\n{len(FAILURES)} 项失败：{', '.join(FAILURES)}")
        sys.exit(1)
    print("\n全部功能点击检查通过。")


if __name__ == "__main__":
    main()
