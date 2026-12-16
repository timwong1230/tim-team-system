"""End-to-end check against the local synthetic demo only; writes one example."""

import os
import shutil
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def main():
    url = f"http://127.0.0.1:{int(os.getenv('M2_DEMO_PORT', '3020'))}/"
    password = os.environ["M2_DEMO_PASSWORD"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
        context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        page = context.new_page()
        page.set_default_timeout(10000)
        errors = []
        context.on("weberror", lambda error: errors.append(error.error))

        def button(label):
            return page.get_by_role("button", name=label, exact=True)

        def login(user):
            page.locator("input[name=username]").fill(user)
            page.locator("input[name=password]").fill(password)
            button("登入工作台").click()
            expect(page.get_by_role("heading", name=f"你好，{user}")).to_be_visible()

        page.goto(url)
        staging = os.getenv("M2_EXPECT_STAGING") == "1"
        if staging:
            expect(page.get_by_text("測試版 · 只用", exact=False)).to_be_visible()
            expect(page.get_by_role("link")).to_have_count(0)
        login("Tim")
        if staging:
            expect(page.get_by_text("只用模擬資料", exact=False)).to_be_visible()
            expect(page.get_by_role("link", name="原版工具與報表")).to_have_count(0)
        dock = page.get_by_role("navigation", name="手機選單")
        expect(dock).to_be_visible()
        assert dock.evaluate("el => el.getBoundingClientRect().bottom === window.innerHeight")
        button("新增客戶").click()
        name = f"模擬客戶 {uuid4().hex[:8]}"
        page.get_by_placeholder("客戶或準增員姓名").fill(name)
        button("按年繳保費試算 FYC").click()
        page.locator("input[name=premium_crisis_20]").fill("10000")
        button("計算預計 FYC").click()
        button("套用 FYC $5,500").click()
        expect(page.locator("input[name=fyc]")).to_have_value("5500")
        button("建立客戶").click()
        expect(page.get_by_text("已新增客戶")).to_be_visible()
        button("編輯").click()
        page.locator("textarea[name=coverage]").fill("模擬保障")
        button("儲存修改").click()
        expect(page.get_by_text("已更新個案資料")).to_be_visible()
        page.get_by_role("main").get_by_role("button", name="打卡", exact=True).click()
        page.get_by_label("跟進結果").select_option(label="見面 (1分)")
        page.locator("input[name=next_action]").fill("約下次會面")
        button("確認打卡").click()
        expect(page.get_by_text("已記錄跟進結果")).to_be_visible()
        page.reload()
        button("客戶中心").click()
        page.get_by_role("searchbox").fill(name)
        page.get_by_text(name, exact=True).click()
        for text in ["模擬保障", "+1 分", "約下次會面", "危疾應援保 20pay $10,000"]:
            expect(page.get_by_text(text, exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

        # The full menu must fit on a phone without exposing leader-only controls.
        drawer = page.get_by_role("dialog", name="更多功能")
        button("更多").click()
        expect(drawer.get_by_role("button", name="帳戶管理")).to_have_count(0)
        expect(drawer.get_by_role("button", name="業績報告同步")).to_have_count(0)
        for label in ("準客戶名單", "龍虎榜", "計劃書", "季度優惠", "常用表格", "招募工具", "每日新聞"):
            expect(drawer.get_by_role("button", name=label, exact=True)).to_be_attached()
        drawer.get_by_role("button", name="個人設定").click()
        expect(page.get_by_role("heading", name="個人設定")).to_be_visible()
        expect(page.get_by_text("加到手機主畫面")).to_be_visible()
        button("我的主頁").click()
        page.get_by_role("navigation", name="常用功能").get_by_role("button", name="客戶工具").click()
        expect(page.get_by_role("heading", name="客戶工具")).to_be_visible()
        expect(page.locator(".hub button")).to_have_count(6)

        other = context.new_page()
        other.goto(url)
        expect(other.get_by_text("今日行動中心")).to_be_visible()
        button("更多").click()
        button("登出").click()
        expect(other.get_by_role("button", name="登入工作台")).to_be_visible()
        page.set_viewport_size({"width": 1440, "height": 950})
        login("Manager")
        button("團隊總覽").click()
        expect(page.get_by_role("heading", name="Tim", level=2)).to_be_visible()
        expect(page.get_by_text(name)).to_have_count(0)
        button("帳戶管理").click()
        expect(page.get_by_text("現有帳戶", exact=False)).to_be_visible()
        button("系統狀態").click()
        expect(page.get_by_text("PostgreSQL 已連線")).to_be_visible()
        if staging:
            expect(page.get_by_text("測試版 · 外部服務已停用")).to_be_visible()
        button("登出").click()
        expect(button("登入工作台")).to_be_visible()
        assert not errors, errors


if __name__ == "__main__":
    main()
