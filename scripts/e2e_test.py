#!/usr/bin/env python3
"""反應計算器的端對端測試（手機尺寸瀏覽器，實際操作介面）。

用法（在 repo 根目錄）：
    npm run build
    npx vite preview --port 4173 --strictPort    # 另開一個終端機
    pip install playwright && python -m playwright install chromium
    python scripts/e2e_test.py [網址，預設 http://localhost:4173/]

全部通過會印出 "N/N passed" 並以 exit code 0 結束。
改到計算邏輯、儲存、資料庫合併時，請先跑這支再 commit。
"""
import json, os, subprocess, sys
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4173/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLED = json.load(open(os.path.join(ROOT, "src", "default-reagent-db.json"), encoding="utf-8"))
results, errors = [], []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))


def db_in_storage(page):
    return page.evaluate("JSON.parse(localStorage.getItem('reaction-calc:reagent-db'))")


with sync_playwright() as p:
    # 沒下載 playwright 的 chromium 時，可設 E2E_CHANNEL=chrome 改用電腦上的 Chrome
    browser = p.chromium.launch(channel=os.environ.get("E2E_CHANNEL") or None)
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True,
                              permissions=["clipboard-read", "clipboard-write"])
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.evaluate("localStorage.clear()")
    page.reload()
    page.wait_for_timeout(1000)

    # ---------- 1. 全新安裝：載入內建藥冊 ----------
    check("全新安裝會載入內建藥冊", len(db_in_storage(page)) == len(BUNDLED), len(db_in_storage(page)))

    names = page.locator('input[placeholder="名稱/代號/CAS"]')
    scales = page.locator('input[placeholder="用量"]')
    mws = page.locator('input[placeholder="分子量"]')
    equiv = lambda i: page.locator('input[placeholder="當量（預設 1）"], input[placeholder="當量或 mol%"]').nth(i)
    row = lambda i: page.locator("div.space-y-2 > div").nth(i)

    # ---------- 2. 計算：基準列 + 純度 + 溶液 ----------
    names.nth(0).fill("Substrate A"); page.mouse.click(5, 5)
    mws.nth(0).fill("200")
    scales.nth(0).fill("0.5")                                  # 0.5 mmol 基準

    names.nth(1).fill("NaH"); page.wait_for_timeout(300)       # 縮寫搜尋
    page.locator("button:has-text('Sodium hydride')").first.dispatch_event("mousedown")
    page.wait_for_timeout(200)
    check("縮寫 NaH 搜到 Sodium hydride（MW 24）", mws.nth(1).input_value() == "24", mws.nth(1).input_value())
    equiv(1).fill("2")
    row(1).locator("button:has-text('純度・液體')").click()
    page.locator('input[placeholder="100"]').first.fill("60")
    check("NaH 2 equiv、純度 60% → 40 mg", "40 mg" in row(1).inner_text(), row(1).inner_text()[:120])

    names.nth(2).fill("n-BuLi"); page.mouse.click(5, 5)
    equiv(2).fill("1.1")
    row(2).locator("button:has-text('純度・液體')").click()
    row(2).locator("button:has-text('溶液')").click()
    row(2).locator('input[placeholder="濃度"]').fill("2.5")
    check("n-BuLi 1.1 equiv、2.5 M → 220 µL", "220 µL" in row(2).inner_text(), row(2).inner_text()[:120])

    # ---------- 3. 自動記錄 ----------
    page.wait_for_timeout(2200)
    check("停止輸入後自動記錄", "已自動記錄" in page.inner_text("body"))

    # ---------- 4. 在別列輸入用量 → 自動切換基準 ----------
    row(1).locator("select").first.select_option("mg")          # 單位 mmol → mg
    scales.nth(1).fill("100"); page.wait_for_timeout(200)
    check("原基準列用量被清掉", scales.nth(0).input_value() == "")
    check("原基準列當量補成 1", equiv(0).input_value() == "1")
    # 100 mg × 60% ÷ 24 = 2.5 mmol = 2 equiv → 1 equiv = 1.25 mmol → 受質 250 mg
    check("換基準後受質 = 250 mg", "250 mg" in row(0).inner_text(), row(0).inner_text()[:120])
    page.locator("button:has-text('復原')").click(); page.wait_for_timeout(200)
    check("提示條「復原」能回到原基準", scales.nth(0).input_value() == "0.5")

    # ---------- 5. 回上一步、複製 ----------
    equiv(2).fill("1.5")
    page.locator('button[aria-label="回上一步"]').click()
    check("回上一步還原當量", equiv(2).input_value() == "1.1", equiv(2).input_value())
    row(1).locator("button:has-text('40 mg')").click(); page.wait_for_timeout(200)
    check("點結果複製到剪貼簿", page.evaluate("navigator.clipboard.readText()") == "40 mg")

    # ---------- 6. 儲存範本：同名更新 ----------
    page.locator('input[placeholder="反應名稱（選填）"]').fill("NaH alkylation")
    page.locator("button:has-text('儲存')").first.click(); page.wait_for_timeout(200)
    check("儲存範本", "已儲存範本" in page.inner_text("body"))
    equiv(1).fill("2.2")
    page.locator("button:has-text('更新')").first.click(); page.wait_for_timeout(200)
    check("同名再按變成更新", "已更新範本" in page.inner_text("body"))

    # ---------- 7. 紀錄頁、重開保留草稿 ----------
    page.wait_for_timeout(2000)
    page.locator("button:has-text('紀錄')").last.click(); page.wait_for_timeout(300)
    body = page.inner_text("body")
    check("紀錄頁有範本與自動紀錄", "範本 1" in body and "自動紀錄 1" in body, body[:200])
    page.reload(); page.wait_for_timeout(1000)
    check("重開 App 還原上次的計算", names.nth(0).input_value() == "Substrate A")

    # ---------- 8. 資料庫頁：搜尋在最上面 ----------
    page.locator("button:has-text('資料庫')").last.click(); page.wait_for_timeout(300)
    check("資料庫頁第一個輸入框是搜尋", "搜尋" in (page.locator("input").nth(1).get_attribute("placeholder") or ""))

    # ---------- 9. 舊版手機升級：合併新版內建藥冊 ----------
    old_local = [dict(d, id=f"x{i}", purity="") for i, d in enumerate(BUNDLED)]
    for d in old_local:
        if d["cas"] == "7646-69-7":
            d["purity"] = "60"                                  # 使用者自己填的純度
    old_local.append({"id": "mine", "name": "My custom ligand", "cas": "", "mw": 350.5, "location": ""})
    old_local.append({"id": "mine2", "name": "Lab B reagent", "cas": "999-99-9", "mw": 100, "location": "LABB-shelf1"})
    page.evaluate("""(l) => { localStorage.clear();
        localStorage.setItem('reaction-calc:reagent-db', JSON.stringify(l));
        localStorage.setItem('reaction-calc:reagent-db-version', JSON.stringify('old-version')); }""", old_local)
    page.reload(); page.wait_for_timeout(1500)
    check("版本不同會跳出「內建藥冊已更新」", "內建藥冊已更新" in page.inner_text("body"))
    db = db_in_storage(page)
    by = {d["cas"]: d for d in db if d.get("cas")}
    check("合併後筆數 = 內建 + 2 筆自訂", len(db) == len(BUNDLED) + 2, len(db))
    check("保留使用者填的純度", by["7646-69-7"].get("purity") == "60")
    check("保留手動新增的試劑", any(d["name"] == "My custom ligand" for d in db))
    check("保留自己匯入的位置標籤", by.get("999-99-9", {}).get("location") == "LABB-shelf1")
    page.reload(); page.wait_for_timeout(1200)
    check("同版本不會重複合併", "內建藥冊已更新" not in page.inner_text("body"))

    browser.close()

print("頁面錯誤：", errors or "無")
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) and not errors else 1)
