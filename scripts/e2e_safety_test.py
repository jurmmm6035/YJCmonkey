#!/usr/bin/env python3
"""輸入防呆、匯入匯出、備份還原、搜尋排序、體積基準、溶劑與產率的端對端測試。

用法跟 e2e_test.py 一樣（先 build + preview），兩支互不影響，可以同時跑：
    python scripts/e2e_safety_test.py [網址，預設 http://localhost:4173/] [組別]
沒指定組別時，七組（input / csv / backup / device / search / features / savedb）會同時跑。
"""
import json, os, re, subprocess, sys, tempfile
from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:4173/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLED = json.load(open(os.path.join(ROOT, "src", "default-reagent-db.json"), encoding="utf-8"))
TMP = tempfile.mkdtemp(prefix="yjc-e2e-")
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
GROUPS = ["input", "csv", "backup", "device", "search", "features", "savedb"]
results, errors = [], []

if len(sys.argv) < 3:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    procs = [subprocess.Popen([sys.executable, __file__, URL, g], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env) for g in GROUPS]
    outs = [q.communicate()[0].decode("utf-8").replace("\r\n", "\n") for q in procs]
    for g, out in zip(GROUPS, outs):
        print(f"--- {g}\n{out.rstrip()}")
    ok = all(q.returncode == 0 for q in procs)
    print("全部通過" if ok else "有測試沒通過")
    sys.exit(0 if ok else 1)
GROUP = sys.argv[2]


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail != "" and not cond else ""))


def stored(page, key):
    return page.evaluate("(k) => JSON.parse(localStorage.getItem('reaction-calc:' + k))", key)


def fresh(ctx):
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.evaluate("localStorage.clear()")
    page.reload()
    page.wait_for_function("localStorage.getItem('reaction-calc:reagent-db') !== null")
    return page


def write(name, data):
    path = os.path.join(TMP, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def upload(page, path):
    page.locator('input[type="file"]').set_input_files(path)
    page.wait_for_timeout(500)


def tab(page, name):
    page.locator(f"button:has-text('{name}')").last.click()
    page.wait_for_timeout(200)


def panel(page, title):
    page.locator(f"button:has-text('{title}')").first.click()
    page.wait_for_timeout(100)


def slim(db):
    f = ["name", "cas", "mw", "location", "density", "molarity", "purity"]
    return sorted([str(d.get(k) or "").strip() for k in f] for d in db)


with sync_playwright() as p:
    # 沒下載 playwright 的 chromium 時，可設 E2E_CHANNEL=chrome 改用電腦上的 Chrome
    browser = p.chromium.launch(channel=os.environ.get("E2E_CHANNEL") or None)
    phone = {"viewport": {"width": 390, "height": 844}, "has_touch": True}

    if GROUP == "input":
        page = fresh(browser.new_context(**phone))

        names = page.locator('input[placeholder="名稱/代號/CAS"]')
        scales = page.locator('input[placeholder="用量"]')
        mws = page.locator('input[placeholder="分子量"]')
        equiv = lambda i: page.locator('input[placeholder="當量（預設 1）"], input[placeholder="當量或 mol%"]').nth(i)
        row = lambda i: page.locator("div.space-y-2 > div").nth(i)
        text = lambda i: row(i).inner_text()

        # ---------- 1. 數字輸入 ----------
        names.nth(0).fill("Substrate A"); page.mouse.click(5, 5)
        mws.nth(0).fill("200")
        mws.nth(1).fill("100")
        row(0).locator("select").first.select_option("mg")
        scales.nth(0).fill("1,000")
        check("用量 1,000 mg、MW 200 → 5 mmol", "5 mmol" in text(0), text(0))
        equiv(1).fill("5％")
        check("全形 5％ 當成 5 mol% → 25 mg", "25 mg" in text(1), text(1))
        equiv(1).fill("１.２")
        check("全形數字 １.２ equiv → 600 mg", "600 mg" in text(1), text(1))
        equiv(1).fill("1,5")
        check("當量 1,5 不猜，顯示提醒且沒有結果", "無法計算" in text(1) and not re.search(r"\d\s*mg", text(1)), text(1))
        equiv(1).fill("1")
        scales.nth(0).fill("1,5")
        check("用量 1,5 不猜，顯示提醒", "用量「1,5」無法計算" in text(0) and "500 mg" not in text(1), text(0))
        scales.nth(0).fill("0")
        check("打到一半的 0 不跳提醒", "無法計算" not in text(0), text(0))
        scales.nth(0).fill("100")                                    # 100 mg / 200 = 0.5 mmol
        equiv(0).fill("abc")
        check("基準列當量看不懂時整個反應不算", "無法計算" in text(0) and "50 mg" not in text(1), text(1))
        equiv(0).fill("")

        # ---------- 2. 純度 ----------
        names.nth(1).fill("NaH"); page.wait_for_timeout(300)
        page.locator("button:has-text('Sodium hydride')").first.dispatch_event("mousedown")
        equiv(1).fill("2")
        row(1).locator("button:has-text('純度・液體')").click()
        purity = page.locator('input[placeholder="100"]').first
        purity.fill("0.6")
        check("純度 0.6 會問是不是 60%", "是不是要填 60%" in text(1), text(1))
        row(1).locator("button:has-text('改成 60%')").click()
        check("按「改成 60%」→ NaH 40 mg", purity.input_value() == "60" and "40 mg" in text(1) and "是不是" not in text(1), text(1))
        purity.fill("600")
        check("純度 600 顯示提醒、不給結果", "不合理" in text(1) and "24 mg" not in text(1), text(1))
        purity.fill("60")

        # ---------- 3. 改名後殘留的舊數值 ----------
        check("剛選好試劑時沒有殘留提醒", "還是「" not in text(1), text(1))
        names.nth(1).fill("My new base"); page.mouse.click(5, 5); page.wait_for_timeout(100)
        check("改名後提醒分子量還是舊的", "分子量還是「Sodium hydride」的數值" in text(1), text(1))
        row(1).locator("button:has-text('沿用')").click()
        check("按「沿用」提醒消失、數值保留", "還是「" not in text(1) and mws.nth(1).input_value() == "24")
        page.locator('button[aria-label="回上一步"]').click()
        row(1).get_by_role("button", name="清掉", exact=True).click()
        check("按「清掉」分子量清空、當量保留", mws.nth(1).input_value() == "" and equiv(1).input_value() == "2")
        page.locator("button:has-text('復原')").click()
        check("「清掉」可以復原", mws.nth(1).input_value() == "24", mws.nth(1).input_value())
        mws.nth(1).fill("55")
        check("自己填新分子量後提醒消失", "還是「" not in text(1), text(1))

    if GROUP == "csv":
        page = fresh(browser.new_context(**phone))
        # ---------- 4. 藥冊 CSV 匯出再匯入 ----------
        tab(page, "資料庫")
        panel(page, "藥冊匯入／匯出")
        with page.expect_download() as dl:
            page.locator("button:has-text('匯出 CSV')").click()
        csv_path = os.path.join(TMP, "db.csv")
        dl.value.save_as(csv_path)
        before = stored(page, "reagent-db")
        upload(page, csv_path)
        after = stored(page, "reagent-db")
        check(f"匯出再匯入：新增 0、更新 {len(BUNDLED)}", f"新增 0 筆，更新 {len(BUNDLED)} 筆" in page.inner_text("body") and "略過" not in page.inner_text("body"))
        check("匯出再匯入後每一筆都一樣", slim(before) == slim(after))
        tricky = 'name,cas,mw,location\r\n"2,4-""X"" acid",111-11-1,"1,234.5",LAB-1\r\nbad row,,abc,\r\n'
        upload(page, write("tricky.csv", tricky.encode("utf-8")))
        hit = [d for d in stored(page, "reagent-db") if d["cas"] == "111-11-1"]
        check("名稱含逗號和引號、分子量含千分位", hit and hit[0]["name"] == '2,4-"X" acid' and hit[0]["mw"] == 1234.5, hit)
        check("壞掉的列會略過並說明", "略過 1 筆" in page.inner_text("body"))
        page.locator("button:has-text('復原')").click(); page.wait_for_timeout(200)
        check("匯入可以復原", len(stored(page, "reagent-db")) == len(BUNDLED))
        upload(page, write("big5.csv", "名稱,分子量,位置\n測試試劑,123,櫃子一\n".encode("big5")))
        check("Excel 的 Big5 CSV 不會亂碼", any(d["name"] == "測試試劑" and d["location"] == "櫃子一" for d in stored(page, "reagent-db")))

    if GROUP == "backup":
        page = fresh(browser.new_context(**phone))
        # ---------- 5. 備份 → 新手機還原 ----------
        # 準備資料：一個算得出來的反應、一個手動匯入的試劑
        upload(page, write("mine.json", json.dumps([{"name": "測試試劑", "mw": 123}]).encode("utf-8")))
        names = page.locator('input[placeholder="名稱/代號/CAS"]')
        names.nth(0).fill("A"); page.mouse.click(5, 5)
        names.nth(1).fill("B"); page.mouse.click(5, 5)
        page.locator('input[placeholder="用量"]').nth(0).fill("0.5")
        page.locator('input[placeholder="反應名稱（選填）"]').fill("Backup test")
        page.locator("button:has-text('儲存')").first.click()
        samples = [{"code": "CS-01", "name": "my compound", "mw": 321.4}]
        page.wait_for_timeout(1800)
        page.evaluate("""(s) => { const k = 'reaction-calc:'; localStorage.setItem(k + 'sample-compounds', JSON.stringify(s));
            const db = JSON.parse(localStorage.getItem(k + 'reagent-db')); db.find((d) => d.cas === '7646-69-7').purity = '60';
            localStorage.setItem(k + 'reagent-db', JSON.stringify(db)); }""", samples)
        page.reload(); page.wait_for_timeout(700)
        tab(page, "資料庫"); panel(page, "備份／還原")
        check("一開始顯示還沒備份過", "還沒有備份過" in page.inner_text("body"))
        with page.expect_download() as dl:
            page.locator("button:has-text('備份全部資料')").click()
        bk = os.path.join(TMP, "backup.json")
        dl.value.save_as(bk)
        check("備份後顯示上次備份時間", "上次備份" in page.inner_text("body"))
        src = {k: stored(page, k) for k in ["saved-reactions", "calc-history", "reagent-db"]}
        check("備份前有範本和紀錄可比對", len(src["saved-reactions"]) == 1 and len(src["calc-history"]) >= 1)

        new = fresh(browser.new_context(**phone))
        new.evaluate("""() => { const k = 'reaction-calc:'; localStorage.setItem(k + 'saved-reactions', JSON.stringify([{id: 'local1', name: 'Local only', savedAt: 5, rows: []}]));
            const db = JSON.parse(localStorage.getItem(k + 'reagent-db')); db.push({id: 'loc', name: 'Local reagent', cas: '', mw: 50, location: ''});
            localStorage.setItem(k + 'reagent-db', JSON.stringify(db)); }""")
        new.reload(); new.wait_for_timeout(700)
        tab(new, "資料庫"); panel(new, "備份／還原")
        n0 = len(stored(new, "reagent-db"))
        upload(new, bk)
        check("選檔後先顯示內容、還沒動資料", "範本 1" in new.inner_text("body") and len(stored(new, "saved-reactions")) == 1)
        new.locator("button:has-text('確定還原')").click(); new.wait_for_timeout(400)
        saved = stored(new, "saved-reactions")
        check("還原範本且保留手機原有的", {s["name"] for s in saved} == {"Local only", "Backup test"}, saved)
        check("還原自動紀錄", stored(new, "calc-history") == src["calc-history"])
        check("還原樣品化合物", stored(new, "sample-compounds") == samples)
        db = stored(new, "reagent-db")
        check("還原試劑純度與手動新增的試劑", any(d["cas"] == "7646-69-7" and d["purity"] == "60" for d in db) and any(d["name"] == "測試試劑" for d in db))
        check("還原後試劑沒有重複、本機試劑還在", len(db) == len(src["reagent-db"]) + 1 and any(d["name"] == "Local reagent" for d in db), len(db))
        new.locator("button:has-text('復原')").click(); new.wait_for_timeout(300)
        check("還原可以復原", len(stored(new, "saved-reactions")) == 1 and len(stored(new, "reagent-db")) == n0)

        # 舊藥冊版本的備份：分子量要用新版內建的，使用者填的純度要留下
        old = json.load(open(bk, encoding="utf-8"))
        old["data"]["reagent-db-version"] = "old-version"
        for d in old["data"]["reagent-db"]:
            if d["cas"] == "7646-69-7":
                d["mw"] = 999
        upload(new, write("old.json", json.dumps(old).encode("utf-8")))
        new.locator("button:has-text('確定還原')").click(); new.wait_for_timeout(400)
        nah = [d for d in stored(new, "reagent-db") if d["cas"] == "7646-69-7"]
        check("舊版備份不會蓋掉新版藥冊的分子量", len(nah) == 1 and nah[0]["mw"] == 24 and nah[0]["purity"] == "60", nah)

        with new.expect_file_chooser() as fc:
            new.locator("button:has-text('從備份檔還原')").click()
        count = len(stored(new, "reagent-db"))
        fc.value.set_files(write("notbackup.json", b'[{"name":"zzz","mw":1}]')); new.wait_for_timeout(300)
        check("還原時選錯檔案會拒絕", "這不是反應計算器的備份檔" in new.inner_text("body") and len(stored(new, "reagent-db")) == count)

    if GROUP == "device":
        # ---------- 6. iPhone 走分享選單（模擬）、空間不足 ----------
        ios_ctx = browser.new_context(user_agent=IPHONE, **phone)
        ios_ctx.add_init_script("""navigator.canShare = () => true;
            navigator.share = async (d) => { if (window.__cancel) throw new DOMException('x', 'AbortError'); window.__shared = [d.files[0].name, d.files[0].size]; };""")
        ios = fresh(ios_ctx)
        tab(ios, "資料庫"); panel(ios, "備份／還原")
        ios.evaluate("window.__cancel = true")
        ios.locator("button:has-text('備份全部資料')").click(); ios.wait_for_timeout(300)
        check("iPhone 取消分享不會說已備份", "還沒有備份過" in ios.inner_text("body") and "已匯出" not in ios.inner_text("body"))
        ios.evaluate("window.__cancel = false")
        ios.locator("button:has-text('備份全部資料')").click(); ios.wait_for_timeout(300)
        shared = ios.evaluate("window.__shared")
        check("iPhone 用分享選單送出備份檔", shared and shared[0].endswith(".json") and shared[1] > 100000, shared)
        ios.evaluate("() => { Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); }; }")
        tab(ios, "計算")
        ios.locator('input[placeholder="反應名稱（選填）"]').fill("Quota")
        ios.locator("button:has-text('儲存')").first.click(); ios.wait_for_timeout(300)
        check("手機空間不足時會提醒儲存失敗", "儲存失敗" in ios.inner_text("body"))

    if GROUP == "search":
        page = fresh(browser.new_context(**phone))
        names = page.locator('input[placeholder="名稱/代號/CAS"]')
        options = page.locator("div[data-menu=reagent] button")
        body = lambda: page.inner_text("body")

        def first(q):
            names.nth(0).fill(q); page.wait_for_timeout(120)
            return options.first.locator("span").first.inner_text() if options.count() else ""

        names.nth(0).click(); page.wait_for_timeout(100)
        check("第一次使用、沒打字時提示可以搜尋", "輸入名稱、化學式或 CAS 搜尋" in body() and options.count() == 0)
        for q, want in [("aniline", "aniline"), ("NaH", "sodium hydride"), ("K2CO3", "potassium carbonate"), ("TEA", "triethylamine, 99%"),
                        ("THF", "tetrahydrofuran"), ("PPh3", "triphenylphosphine"), ("KI", "potassium iodide"), ("lithium", "lithium"), ("7646-69-7", "sodium hydride")]:
            got = first(q)
            check(f"打 {q} 第一筆是 {want}", got.lower() == want, got)

        # 選單要黏著輸入框、不被試劑列裁掉（iPhone 放大或捲動時曾經跑掉）
        GAP = """() => { const m = document.querySelector('[data-menu=reagent]'), r = m.getBoundingClientRect(),
            i = m.parentElement.querySelector('input').getBoundingClientRect(), hit = document.elementFromPoint(r.left + 20, r.bottom - 8);
            return [Math.round(r.top >= i.bottom ? r.top - i.bottom : i.top - r.bottom), Math.round(r.left - i.left), Math.round(r.width - i.width), Math.round(r.height), m.contains(hit)]; }"""
        page.mouse.click(5, 5)
        names.nth(1).fill("benz"); page.wait_for_timeout(150)
        before = page.evaluate(GAP)
        check("選單接在輸入框正下方、沒有被裁掉", before[:3] == [4, 0, 0] and before[3] > 200 and before[4], before)
        page.evaluate("document.querySelector('[data-scroll-area]').scrollTop = 60"); page.wait_for_timeout(100)
        check("捲動後選單還是跟著輸入框", page.evaluate(GAP)[:3] == [4, 0, 0], page.evaluate(GAP))
        page.evaluate("document.querySelector('[data-scroll-area]').scrollTop = 0")
        cdp = page.context.new_cdp_session(page)
        cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 1.4}); page.wait_for_timeout(200)
        scale = page.evaluate("visualViewport.scale")
        check("畫面放大後選單還是跟著輸入框", scale > 1.3 and page.evaluate(GAP)[:3] == [4, 0, 0], [scale, page.evaluate(GAP)])
        cdp.send("Emulation.setPageScaleFactor", {"pageScaleFactor": 1}); page.wait_for_timeout(100)
        names.nth(1).fill(""); page.mouse.click(5, 5)

        # 小於 16px 的輸入框會讓 iPhone 自動放大畫面
        SMALL = "() => [...document.querySelectorAll('input:not([type=file]), select, textarea')].filter((e) => parseFloat(getComputedStyle(e).fontSize) < 16).map((e) => e.placeholder || e.ariaLabel)"
        page.locator("button:has-text('純度・液體')").first.click()
        small = page.evaluate(SMALL)
        page.locator("button:has-text('純度・液體')").first.click()
        for name in ("紀錄", "資料庫"):
            tab(page, name)
            if name == "資料庫":
                panel(page, "手動新增試劑")
            small += page.evaluate(SMALL)
        check("所有輸入框至少 16px（iPhone 不會自動放大）", small == [], small)
        tab(page, "計算")

        # 最近使用
        for q in ["aniline", "NaH"]:
            names.nth(0).fill(q); page.wait_for_timeout(120)
            options.first.dispatch_event("mousedown"); page.wait_for_timeout(100)
        names.nth(1).click(); page.wait_for_timeout(100)
        got = [options.nth(k).locator("span").first.inner_text() for k in range(options.count())]
        check("沒打字時顯示最近使用，新的在前", "最近使用" in body() and [g.lower() for g in got] == ["sodium hydride", "aniline"], got)
        page.evaluate("""() => { const k = 'reaction-calc:reagent-db'; const db = JSON.parse(localStorage.getItem(k));
            db.find((d) => d.cas === '7646-69-7').purity = '60'; localStorage.setItem(k, JSON.stringify(db)); }""")
        page.reload(); page.wait_for_timeout(700)
        names.nth(1).click(); page.wait_for_timeout(100)
        options.first.dispatch_event("mousedown"); page.wait_for_timeout(100)
        check("從最近使用選，會帶入資料庫最新的純度", "純度 60%" in page.locator("div.space-y-2 > div").nth(1).inner_text())

        # 資料庫長清單
        tab(page, "資料庫")
        box = page.locator("div.overflow-y-auto.space-y-1").first
        count = lambda: box.locator("> div").count()
        n1 = count()
        check("資料庫頁一開始只畫一部分", 60 <= n1 <= 180 and f"共 {len(BUNDLED)} 筆" in body(), n1)
        box.evaluate("(e) => { e.scrollTop = e.scrollHeight; }"); page.wait_for_timeout(300)
        check("往下捲會自動接著顯示", count() > n1, count())
        for _ in range(80):
            if count() >= len(BUNDLED): break
            box.evaluate("(e) => { e.scrollTop = e.scrollHeight; }"); page.wait_for_timeout(40)
        check("一路捲可以看到最後一筆", count() == len(BUNDLED) and BUNDLED[-1]["name"] in box.inner_text(), count())
        search = page.locator('input[placeholder^="搜尋名稱"]')
        search.fill("aniline"); page.wait_for_timeout(300)
        check("資料庫搜尋也把完全符合的排最前", box.locator("> div").first.inner_text().lower().startswith("aniline\n"), box.locator("> div").first.inner_text())
        loc = [d["name"] for d in BUNDLED if "2026yjc-a1-1" in d["location"].lower()]
        search.fill("2026YJC-A1-1"); page.wait_for_timeout(300)
        check("查位置時維持藥冊順序", f"共 {len(loc)} 筆" in body() and box.locator("> div").first.inner_text().startswith(loc[0]), loc[0])

        # 分子量修正會送到已安裝的手機
        page.evaluate("""() => { const k = 'reaction-calc:'; const db = JSON.parse(localStorage.getItem(k + 'reagent-db'));
            db.find((d) => d.cas === '76-03-9').mw = 114.02; db.find((d) => d.cas === '分裝').mw = 108.1;
            localStorage.setItem(k + 'reagent-db', JSON.stringify(db)); localStorage.setItem(k + 'reagent-db-version', '"2026-11-YJC"'); }""")
        page.reload(); page.wait_for_timeout(1200)
        by = {d["cas"]: d for d in stored(page, "reagent-db")}
        check("舊手機更新後兩筆分子量變正確", by["76-03-9"]["mw"] == 163.38 and by["分裝"]["mw"] == 245.864)
        check("更新後保留使用者填的純度", by["7646-69-7"]["purity"] == "60")

    if GROUP == "features":
        page = fresh(browser.new_context(**phone))
        names = page.locator('input[placeholder="名稱/代號/CAS"]')
        scales = page.locator('input[placeholder="用量"]')
        mws = page.locator('input[placeholder="分子量"]')
        equiv = lambda i: page.locator('input[placeholder="當量（預設 1）"], input[placeholder="當量或 mol%"]').nth(i)
        row = lambda i: page.locator("div.space-y-2 > div").nth(i)
        text = lambda i: row(i).inner_text()
        solvent, product = page.locator('[data-card="solvent"]'), page.locator('[data-card="product"]')

        # ---------- 用體積當基準 ----------
        names.nth(0).fill("Substrate A"); page.mouse.click(5, 5)
        mws.nth(0).fill("200"); equiv(0).fill("1")
        names.nth(1).fill("n-BuLi"); page.mouse.click(5, 5)
        row(1).locator("select").first.select_option("mL")
        scales.nth(1).fill("0.4")
        check("固體列用體積會提醒要密度或濃度", "要先選「純液體」填密度" in text(1) and not re.search(r"\d\s*mg", text(0)), text(1))
        row(1).locator("button:has-text('去填')").click()
        row(1).locator("button:has-text('溶液')").click()
        check("選了溶液但沒濃度會提醒", "還需要濃度" in text(1), text(1))
        row(1).locator('input[placeholder="濃度"]').fill("2.5")
        equiv(1).fill("2")
        # 0.4 mL × 2.5 M = 1 mmol = 2 equiv → 1 equiv 0.5 mmol → 受質 100 mg
        check("0.4 mL × 2.5 M = 1 mmol", "1 mmol" in text(1), text(1))
        check("2 equiv 時受質 = 100 mg", "100 mg" in text(0), text(0))
        row(1).locator("select").first.select_option("µL"); scales.nth(1).fill("400")
        check("400 µL 結果相同", "1 mmol" in text(1) and "100 mg" in text(0), text(1))
        row(1).locator("button:has-text('純液體')").click()
        row(1).locator('input[placeholder="密度"]').fill("0.726"); mws.nth(1).fill("101.19")
        scales.nth(1).fill("139.4"); equiv(1).fill("1")
        # 139.4 µL × 0.726 = 101.2044 mg ÷ 101.19 = 1.0001 mmol
        check("純液體 139.4 µL Et3N → 101.2 mg、1.0001 mmol", "101.2 mg" in text(1) and "1.0001 mmol" in text(1), text(1))
        page.locator('input[placeholder="100"]').first.fill("50")
        check("純液體 50% 純度 → 0.5001 mmol", "0.5001 mmol" in text(1), text(1))

        # ---------- 溶劑、產物 ----------
        check("還沒填時不顯示數字", "—" in solvent.inner_text() and "—" in product.inner_text())
        scales.nth(0).fill("0.5")
        solvent.locator("input").nth(0).fill("THF")
        conc = solvent.locator('input[placeholder="反應濃度"]')
        conc.fill("0.1")
        check("0.5 mmol、0.1 M → 5 mL", "5 mL" in solvent.inner_text().split("\n"), solvent.inner_text())
        conc.fill("1")
        check("0.5 mmol、1 M → 500 µL", "500 µL" in solvent.inner_text(), solvent.inner_text())
        conc.fill("0,1")
        check("濃度看不懂會提醒", "無法計算" in solvent.inner_text())
        conc.fill("0.2")
        equiv(0).fill("2")
        # 基準列 0.5 mmol 是 2 equiv → 1 equiv = 0.25 mmol → 0.2 M 要 1.25 mL
        check("基準列不是 1 equiv 時用 1 equiv 算溶劑", "1.25 mL" in solvent.inner_text(), solvent.inner_text())
        equiv(0).fill("1")

        pname = product.locator('input[placeholder="產物名稱/代號"]')
        page.evaluate("document.querySelector('.flex-1.overflow-y-auto').scrollTop = 9999")
        pname.fill("benz"); page.wait_for_timeout(200)
        drop, field = page.locator("div[data-menu=reagent]").bounding_box(), pname.bounding_box()
        check("頁面底部的搜尋清單往上開、不會超出畫面", drop["y"] >= 0 and drop["height"] > 150 and drop["y"] + drop["height"] <= field["y"], [drop, field])
        page.locator("div[data-menu=reagent] button").first.dispatch_event("mousedown")
        check("產物可以從清單帶入分子量", product.locator('input[placeholder="產物分子量"]').input_value() != "")
        pname.fill("Product P"); page.mouse.click(5, 5)
        check("產物改名後提醒分子量還是舊的", "分子量還是「" in product.inner_text(), product.inner_text())
        remember = product.locator("button:has-text('記住這個產物')")
        check("分子量還是舊的時候不能記住", remember.is_disabled())
        product.locator('input[placeholder="產物分子量"]').fill("300")
        check("理論產量 0.5 mmol × 300 = 150 mg", "150 mg" in product.inner_text(), product.inner_text())
        remember.click(); page.wait_for_timeout(100)
        check("記住產物", stored(page, "sample-compounds") == [{"code": "Product P", "name": "Product P", "mw": 300}] and "已記住" in product.inner_text())
        pmw = product.locator('input[placeholder="產物分子量"]')
        pmw.fill("310"); remember.click()
        check("同名但分子量不同會先問", "要改成新的分子量嗎" in product.inner_text() and stored(page, "sample-compounds")[0]["mw"] == 300)
        product.locator("button:has-text('覆蓋')").click(); page.wait_for_timeout(100)
        check("覆蓋後只有一筆、分子量更新", [c["mw"] for c in stored(page, "sample-compounds")] == [310])
        pmw.fill("300"); remember.click(); product.locator("button:has-text('覆蓋')").click()
        actual = product.locator('input[placeholder="實際重量"]')
        actual.fill("120")
        check("120 mg → 產率 80%", "80%" in product.inner_text().split("\n"), product.inner_text())
        product.locator("select").select_option("g"); actual.fill("0.12")
        check("0.12 g → 產率 80%", "80%" in product.inner_text().split("\n"), product.inner_text())
        product.locator('input[placeholder="當量（預設 1）"]').fill("0.5")
        check("產物 0.5 equiv → 75 mg，產率 160% 會提醒", "75 mg" in product.inner_text() and "超過 100%" in product.inner_text(), product.inner_text())
        page.locator('button[aria-label="回上一步"]').click()
        check("回上一步可以還原產物欄位", "150 mg" in product.inner_text(), product.inner_text())

        # ---------- 保存與載入 ----------
        page.locator('input[placeholder="反應名稱（選填）"]').fill("Yield run")
        page.locator("button:has-text('儲存')").first.click()
        page.wait_for_timeout(1800)
        page.reload(); page.wait_for_timeout(700)
        check("重開 App 還原溶劑與產率", "2.5 mL" in solvent.inner_text() and "80%" in product.inner_text(), product.inner_text())
        check("範本不存實際重量", stored(page, "saved-reactions")[0]["extras"]["actualValue"] == "" and stored(page, "saved-reactions")[0]["extras"]["conc"] == "0.2")
        page.locator('button[aria-label="更多動作"]').click()
        page.locator("button:has-text('新的計算')").click()
        check("新的計算會清掉溶劑與產物", conc.input_value() == "" and pname.input_value() == "")
        names.nth(0).fill("Product P"); page.wait_for_timeout(150)
        page.locator("div[data-menu=reagent] button").first.dispatch_event("mousedown"); page.wait_for_timeout(100)
        check("下一個反應可以搜尋記住的產物當原料", mws.nth(0).input_value() == "300", mws.nth(0).input_value())
        tab(page, "紀錄")
        page.locator("button:has-text('自動紀錄 1')").click()
        page.locator("button:has-text('Yield run')").first.click(); page.wait_for_timeout(100)
        rec = page.inner_text("body")
        check("紀錄頁看得到溶劑與產率", "THF · 0.2 M · 2.5 mL" in rec and "產率 80%" in rec, rec)
        page.locator('input[aria-label="補填實際重量"]').fill("0.09")
        check("紀錄頁可以補填產物重量", "產率 60%" in page.inner_text("body") and stored(page, "calc-history")[0]["extras"]["actualValue"] == "0.09")
        page.locator("button:has-text('載入到計算頁')").click(); page.wait_for_timeout(200)
        check("載入後保留濃度與產物、不帶舊的重量", conc.input_value() == "0.2" and pname.input_value() == "Product P" and actual.input_value() == "")

        # 舊版資料（沒有 extras）
        page.evaluate("""() => localStorage.setItem('reaction-calc:saved-reactions', JSON.stringify([{id: 'o', name: 'Old one', savedAt: 9,
            rows: [{id: 'a', name: 'X', mw: '100', scaleValue: '1', scaleUnit: 'mmol'}, {id: 'b', name: 'Y', mw: '50', equivInput: '2'}]}]))""")
        page.reload(); page.wait_for_timeout(700)
        tab(page, "紀錄")
        page.locator("button:has-text('Old one')").first.click()
        page.locator("button:has-text('載入到計算頁')").click(); page.wait_for_timeout(200)
        check("舊版範本照常載入", "100 mg" in text(1) and conc.input_value() == "", text(1))

    if GROUP == "savedb":
        page = fresh(browser.new_context(**phone))
        names = page.locator('input[placeholder="名稱/代號/CAS"]')
        row = lambda i: page.locator("div.space-y-2 > div").nth(i)
        more = lambda i: row(i).locator("button:has(svg.lucide-sliders-horizontal), button:has-text('純度・液體')").first
        save, loc = page.locator("[data-part=save-db]"), page.locator("[data-part=location]")
        toast = lambda label: page.locator(f"button:has-text('{label}')").last.click()

        def pick(i, q):
            names.nth(i).fill(q); page.wait_for_timeout(150)
            page.locator("div[data-menu=reagent] button").first.dispatch_event("mousedown"); page.wait_for_timeout(100)

        def entry(cas):
            return next(d for d in stored(page, "reagent-db") if d["cas"] == cas)

        def fill(label, v):
            row(0).locator(f'input[placeholder="{label}"]').fill(v); page.wait_for_timeout(50)

        # ---------- 位置 ----------
        pick(0, "aniline"); more(0).click(); page.wait_for_timeout(100)
        want = [p for p in next(d for d in BUNDLED if d["cas"] == "62-53-3")["location"].split("、")]
        check("展開區列出藥冊裡的所有位置", loc.inner_text().split("\n")[1:] == want, [loc.inner_text(), want])
        check("沒改數字時不出現存回藥冊", save.count() == 0)

        # ---------- 存密度與純度 ----------
        row(0).locator("button:has-text('純液體')").click()
        fill("密度", "1.02")
        check("填了密度出現存回藥冊、還沒存", "密度 1.02 g/mL" in save.inner_text() and not entry("62-53-3").get("density"))
        fill("100", "600")
        check("不合理的純度不能存", "純度" not in save.inner_text(), save.inner_text())
        fill("100", "0.6")
        check("純度 0.6 改好之前不能存", "純度" not in save.inner_text(), save.inner_text())
        fill("100", "100")
        check("純度 100 等於沒填，不用存", "純度" not in save.inner_text(), save.inner_text())
        fill("100", "98%"); fill("密度", "1,5")
        check("看不懂的密度不能存、純度可以", "密度" not in save.inner_text() and "純度 98%" in save.inner_text(), save.inner_text())
        fill("密度", "1.02")
        save.locator("button").click(); page.wait_for_timeout(100)
        e = entry("62-53-3")
        check("存進藥冊、按鈕消失", (e["density"], e["purity"]) == ("1.02", "98") and save.count() == 0, e)
        pick(1, "aniline")
        check("下次選同一個試劑自動帶入", "密度 1.02" in row(1).inner_text() and "純度 98%" in row(1).inner_text(), row(1).inner_text())

        # ---------- 蓋掉舊值先問、復原 ----------
        fill("密度", "1.05")
        save.locator("button").click(); page.wait_for_timeout(50)
        check("要蓋掉舊數字時先問", "藥冊原本是密度 1.02 g/mL，要改成密度 1.05 g/mL嗎" in save.inner_text() and entry("62-53-3")["density"] == "1.02", save.inner_text())
        save.locator("button:has-text('取消')").click()
        check("取消不會存", entry("62-53-3")["density"] == "1.02" and "存回藥冊" in save.inner_text())
        save.locator("button").click(); fill("密度", "1.06")
        check("問到一半改數字要重新問", "存回藥冊" in save.inner_text(), save.inner_text())
        save.locator("button").click(); save.locator("button:has-text('改成新的')").click(); page.wait_for_timeout(100)
        check("確認後才蓋掉", entry("62-53-3")["density"] == "1.06")
        toast("復原"); page.wait_for_timeout(100)
        check("存回藥冊可以復原", entry("62-53-3")["density"] == "1.02")

        # ---------- 純液體改成溶液 ----------
        row(0).locator("button:has-text('溶液')").click(); fill("濃度", "2.5")
        save.locator("button").click(); save.locator("button:has-text('改成新的')").click(); page.wait_for_timeout(100)
        e = entry("62-53-3")
        pick(1, "aniline")
        check("改存濃度會清掉密度，下次帶入溶液", (e["density"], e["molarity"]) == ("", "2.5") and "2.5 M" in row(1).inner_text(), [e, row(1).inner_text()])

        # ---------- 不是藥冊試劑 ----------
        names.nth(0).fill("Compound X"); page.mouse.click(5, 5); fill("濃度", "3")
        check("名稱改掉後不能存、不顯示位置", save.count() == 0 and loc.count() == 0)

        # ---------- 內建藥冊更新後保留使用者存的濃度 ----------
        pick(0, "14092-04-7"); fill("濃度", "0.7")
        save.locator("button").click(); save.locator("button:has-text('改成新的')").click(); page.wait_for_timeout(100)
        page.evaluate("localStorage.setItem('reaction-calc:reagent-db-version', JSON.stringify('old'))")
        page.reload(); page.wait_for_timeout(700)
        check("更新內建藥冊後保留存過的數字", entry("14092-04-7")["molarity"] == "0.7" and (entry("62-53-3")["density"], entry("62-53-3")["molarity"], entry("62-53-3")["purity"]) == ("", "2.5", "98"), entry("14092-04-7"))

    browser.close()

print("頁面錯誤：", errors or "無")
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) and not errors else 1)
