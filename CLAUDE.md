# 反應計算器（YJCmonkey）

實驗室用的反應計量計算 App：輸入試劑、當量和一列的用量，算出每個試劑要秤多少 mg 或抽多少 µL。
使用者是有機化學博士生（YJC Lab, NYCU），平常在實驗台上用手機操作。

- **GitHub**：https://github.com/jurmmm6035/YJCmonkey（push 到 `main` 會自動部署）
- **網頁版（PWA）**：https://jurmmm6035.github.io/YJCmonkey/ （iPhone 用 Safari「加入主畫面」）
- **Android**：用 Capacitor 包成 APK，在使用者的 Windows 電腦上用 Android Studio 建置

## 溝通與風格

- 跟使用者對話用**繁體中文**；App 介面文字、程式註解、commit 訊息也用繁體中文
- 使用者不是工程師：解釋時講結果和影響，少講實作細節；要他動手的步驟寫清楚到可以照做
- 介面以手機為主（最大寬度 430px），觸控目標要夠大，主色 `ACCENT = #185FA5`、體積結果用 `#0f766e`
- 化學計算正確性最重要：改到計算的地方，用實際數字驗算（見下方「計算規則」）

## 指令

```bash
npm install
npm run dev                         # 本機開發，http://localhost:5173
npm run build                       # 產生 dist/
npx vite preview --port 4173        # 預覽 build 結果（測試用）
python scripts/e2e_test.py          # 端對端測試，需先 build + preview，並安裝 playwright
python scripts/e2e_safety_test.py   # 其他功能的測試（六組平行跑，可和上一支同時跑）
python scripts/update_reagent_db.py 新藥冊.xlsx --label 2027YJC --replace 2026YJC
```

沒下載 playwright 的 chromium 時，先設環境變數 `E2E_CHANNEL=chrome`，測試會改用電腦上的 Chrome。

**Android APK**（`android/` 在 .gitignore，不在 repo 裡）：
`npm run build` → `npx cap sync` → `npx cap open android` → Android Studio 裡 Build → Build APK(s)。
第一次在新的資料夾要先 `npx cap add android`。

## 部署流程

1. 改完先 `npm run build`，再跑 `scripts/e2e_test.py` 和 `scripts/e2e_safety_test.py`，全部通過才 commit
2. push 到 `main` → GitHub Actions（`.github/workflows/deploy.yml`）自動 build 並部署到 Pages，約 40 秒
3. 確認 Actions 跑成功（`gh run list -L 1`，或到 repo 的 Actions 頁面）
4. 手機上的 PWA 會在重開一兩次後換成新版；Android 要重新 build APK 才會更新

## 檔案結構

```
src/
  App.jsx                    主程式，全部 UI 和邏輯都在這（約 1800 行，單一檔案）
  storage.js                 window.storage 的替代品，用 localStorage，key 前綴 "reaction-calc:"
  inputParsing.js            數字解析 toNumber()、當量、CSV 讀寫
  backup.js                  備份檔格式、合併、存檔（下載／iPhone 分享／Android 外掛）
  chemAliases.js             化學式／縮寫搜尋對照表（K2CO3、dppf、TBAF…約 190 筆）+ filterReagents()（搜尋並依相關程度排序）
  default-reagent-db.json    內建藥冊（三個實驗室合併，約 2300 筆）
  main.jsx, index.css
scripts/
  update_reagent_db.py       用新藥冊 xlsx 更新 default-reagent-db.json
  e2e_test.py                Playwright 端對端測試（22 項）
  e2e_safety_test.py         輸入防呆、匯入匯出、備份、搜尋、體積基準、溶劑與產率、選單位置、存回藥冊測試（109 項）
vite.config.js               base 由 VITE_BASE_PATH 決定（Actions 會設成 /YJCmonkey/）
capacitor.config.json        appId com.yjclab.reactioncalculator
```

`README.md` 是最早從 Claude Artifact 轉出來時寫的 Android 建置說明，部分內容已過時（例如「從 Artifact 複製 jsx」那段）。

### App.jsx 的組成（由上到下）

- 常數：`ACCENT`、`HISTORY_LIMIT`（自動紀錄上限 200）、`UNDO_LIMIT`（50）、`AUTO_LOG_DELAY`（1500 ms）
- 格式化與計算 helper：`computeVolumeUL`、`purityFactor`、`computeBaseMmol`、`computeReaction`、`rowWarnings`、`resultChips`
- 內建藥冊版本與合併：`BUNDLED_DB_VERSION`、`BUNDLED_DB_LABEL`、`MANAGED_LABELS`、`migrateReagentDb()`
- `ReactionCalculator` 主元件：三個頁籤「計算／紀錄／資料庫」，底部導覽列，toast 提示條
- 子元件：`SuffixInput`、`ResultChip`、`DbEntryFields`、`Collapsible`、`ActionButton`、`SwipeToDeleteRow`、`ReagentPicker`

## 資料（localStorage，key 前綴 `reaction-calc:`）

| key | 內容 |
|---|---|
| `reagent-db` | 試劑資料庫陣列：`{id, name, cas, mw, location, density, molarity, purity, userSet?}`；`userSet` 是使用者自己改過的欄位名稱，更新內建藥冊時以使用者的為準 |
| `reagent-db-version` | 已合併的內建藥冊版本（JSON 字串，例如 `"2026-11-YJC"`） |
| `saved-reactions` | 範本：`{id, name, savedAt, rows, extras}` |
| `calc-history` | 自動紀錄：`{id, name, autoName, savedAt, rows, extras}`，最多 200 筆 |
| `calc-draft` | 上次關掉 App 時正在算的內容，開啟時還原 |
| `sample-compounds` | 使用者記住的樣品化合物：`{code, name, mw}` |
| `last-backup` | 上次備份的時間（毫秒） |
| `recent-reagents` | 最近使用的試劑 `{name, cas, mw}`，最多 15 筆，顯示時回資料庫拿最新數值 |

計算列 row：`{id, name, cas, mw, scaleValue, scaleUnit(mmol|mg|g|µL|mL), equivInput, liquidMode(""|density|molarity), density, molarity, purity, sampleCode, source}`
（`source`：從清單選試劑時帶入的原始值，用來提醒「名稱改了但數值還是舊的」）

`extras`（溶劑與產物，舊資料沒有這欄，用 `normalizeExtras()` 補）：`{solventName, conc, productName, productMw, productEquiv, productSource, actualValue, actualUnit(mg|g)}`。存範本和載入時不帶實際重量（`withoutActual()`），避免算出錯的產率

**相容性**：使用者手機裡已經存了舊資料，新增欄位時要讓舊資料能讀（參考 `normalizeRow()` 補預設值），不要改 key 名稱或刪欄位。

## 計算規則

- **用量基準**：哪一列的「用量」有填，那一列就是基準。在某列輸入用量會自動清掉其他列的用量，原基準列當量空白時補成 1
- 基準列的當量可以改（不一定是 1），1 equiv 的 mmol = 基準列 mmol ÷ 基準列當量
- 當量欄可以填 `1.2` 或 `5%`（mol%）
- **純度**（wt%）：實際秤重 = 純物質重量 ÷ 純度。基準列用 mg/g 填時，mmol = 重量 × 純度 ÷ MW。溶液模式不套用純度
- **純液體**：體積(µL) = 實際秤重(mg) ÷ 密度(g/mL)
- **溶液**：體積(µL) = mmol ÷ 濃度(M) × 1000，不需要分子量
- **用體積當基準**（µL、mL）：溶液 mmol = 體積(mL) × 濃度；純液體 mmol = 體積(µL) × 密度 × 純度 ÷ MW；固體沒有密度，不給結果並提醒
- **溶劑**：體積(mL) = 1 equiv 的 mmol ÷ 反應濃度(M)，沒有扣掉試劑溶液本身的體積
- **產率**：理論產量(mg) = 1 equiv 的 mmol × 產物當量（預設 1）× 產物 MW；產率 = 實際 ÷ 理論，超過 100% 會提醒
- **看不懂的輸入不要猜**：使用者輸入的數字一律用 `toNumber()`，不要用 `parseFloat`（會把 `1,000` 讀成 1）。千分位和全形可以，`1,5` 這種分不清的回傳 NaN，畫面顯示「—」和紅字提醒
- 純度 ≤ 0 或 > 100 不給結果；純度 ≤ 1 照算，但會問是不是要填 ×100（0.6 → 60%）
- 驗算範例（e2e 測試裡也有）：受質 0.5 mmol；NaH（MW 24、60%）2 equiv → 40 mg；n-BuLi 2.5 M、1.1 equiv → 220 µL

## 介面行為（使用者確認過的設計）

- **單一儲存鍵**：名稱跟目前載入的範本相同就「更新」，改了名稱就另存新範本，撞到別的同名範本會先問要不要覆蓋
- **輸入框字級**：所有輸入框都用 `text-base`（16px），再小 iPhone 的 Safari 會自動放大畫面。試劑選單用 absolute 接在輸入框上下，不要改回 fixed（放大或捲動時會跑位）
- **自動記錄**：有用量基準 + 至少兩個有名字的試劑時，停止輸入 1.5 秒自動記錄；App 切到背景時立即記錄。同一次計算只更新同一筆紀錄。⋯ 選單的「固定這筆紀錄」會讓之後的修改另開新的一筆
- **回上一步**：名稱旁的 ↶ 按鈕；同一個欄位連續打字只算一步。刪除、清除、載入、切換基準之後，toast 也有「復原」
- 結果數字點一下複製；輸入框內有單位後綴（g/mol、equiv）
- 「純度・液體」展開區：藥品位置、狀態（固體／純液體／溶液）、純度、存回藥冊、記住為樣品化合物
- **存回藥冊**：密度／濃度／純度跟藥冊不同時才出現，按了才存（不要改成自動存：不同瓶濃度可能不同）。每種只記一個，蓋掉舊值前先問；存密度會清掉濃度，反之亦然。只認從清單選的試劑（`findDbEntry`）
- 紀錄頁合併範本與自動紀錄，用「全部／範本／自動紀錄」篩選；資料庫頁搜尋在最上方
- **備份／還原**（資料庫頁最下面）：一個 .json 檔包含範本、自動紀錄、樣品、試劑資料庫。還原是合併，不刪現有資料；範本和紀錄留較新的，試劑和樣品以備份為準
- 試劑欄沒打字時顯示「最近使用」；資料庫頁一次畫 60 筆，捲到底自動接著顯示
- 產物可以「記住」成樣品化合物（`sample-compounds`，名稱當代號），下一步反應直接搜尋帶入
- 產物實際重量可以在紀錄頁補填（通常隔天才秤）
- 目前以 iPhone 為主，Android APK 先不處理
- 向左滑動刪除試劑列（只支援觸控，使用者說電腦版先不用做）

## 更新內建藥冊

使用者會給新的藥冊 xlsx（第一個工作表、沒有標題列：A 名稱、B 位置、C 分子式、D 分子量、E CAS、H 純度/濃度）。

1. `python scripts/update_reagent_db.py 新藥冊.xlsx --label <新標籤> --replace <被取代的舊標籤>`
   （目前鄭家藥冊標籤是 `2026YJC`；許家 `2023HSU`、YKW `2025YKW` 沒有變）
2. 看輸出和 `reagent-update-report.json`：分子量衝突（conflicts）、跳過的列（skipped）、刪除的試劑（removed），有疑問的列出來問使用者
3. 改 `App.jsx`：`BUNDLED_DB_VERSION` 換新值、`BUNDLED_DB_LABEL` 換顯示名稱、新標籤加進 `MANAGED_LABELS`
4. build、跑 e2e 測試、commit、push。報告檔不要 commit

腳本裡的規則（2026/12 決定的，改之前先問使用者）：

- H 欄的**純度不匯入**：這欄意思不一致（例如 Pd(OAc)₂ 寫 0.475 是 Pd 含量），自動套用會把秤重算錯
- H 欄的**濃度**只在同一個 CAS 每一瓶都是同濃度、且其他實驗室沒有這個 CAS 時才帶入（避免固體被當成溶液）
- 分子量新舊不一致時用分子式判斷；`FIX_FORMULA` / `FIX_MW` / `FIX_MW_NAME` 是人工確認過的修正
- 已安裝的手機合併新版時（`migrateReagentDb`）：保留使用者填過的密度／濃度／純度、手動新增的試劑、非 `MANAGED_LABELS` 的位置

## 待辦與已知問題

- 舊藥冊遺留：使用者曾把 NaH 的 0.6 暫填在密度欄，已請他改填純度 60
- 試劑列只支援觸控滑動刪除，電腦瀏覽器無法刪除（使用者說先不用處理）
