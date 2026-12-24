// ---------- 數字與 CSV 解析 ----------
// 原則：看不懂的輸入一律回傳 NaN / null，讓畫面提醒使用者，不要猜一個數字拿去算。

// 全形轉半形（５％ → 5%、１．２ → 1.2），中文句號當小數點
function normalizeText(raw) {
  if (raw === null || raw === undefined) return "";
  return String(raw).normalize("NFKC").replace(/。/g, ".").trim();
}

/**
 * 嚴格的數字解析。parseFloat 會把 "1,000" 讀成 1、"1.2.3" 讀成 1.2，在秤藥時很危險。
 * - "1,000"、"12,500.5" 視為千分位
 * - "1,5"、"0,500" 這種分不出是小數點還是千分位的，回傳 NaN
 * - unit：允許出現在結尾的單位（RegExp），例如純度欄的 "60%"
 */
export function toNumber(raw, unit = null) {
  let s = normalizeText(raw);
  if (unit) s = s.replace(unit, "").trim();
  if (/^[1-9]\d{0,2}(,\d{3})+(\.\d*)?$/.test(s)) s = s.replace(/,/g, "");
  if (!/^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(s)) return NaN;
  return Number(s);
}

export const UNIT = {
  mw: /g\s*\/\s*mol$/i,
  purity: /%$/,
  density: /g\s*\/\s*ml$/i,
  molarity: /m$/i,
  equiv: /(equiv|eq)\.?$/i,
};

export function parseEquivInput(raw) {
  const s = normalizeText(raw);
  if (s === "") return null;
  const isPercent = s.endsWith("%");
  const n = isPercent ? toNumber(s, /(mol)?\s*%$/i) : toNumber(s, UNIT.equiv);
  if (isNaN(n) || n < 0) return null;
  return { equiv: isPercent ? n / 100 : n, isPercent, display: s };
}

export function isPercentText(raw) {
  return normalizeText(raw).includes("%");
}

// 解析整份 CSV：支援引號內的逗號、換行，以及 "" 代表的引號。
// 引號欄位中間落單的引號（後面不是逗號／換行）當成一般字元。
function parseCsv(text) {
  const src = String(text).replace(/^\uFEFF/, "");
  const rows = [];
  let row = [], cell = "", quoted = false;
  const endCell = () => { row.push(cell.trim()); cell = ""; };
  const endRow = () => { endCell(); if (row.some((c) => c !== "")) rows.push(row); row = []; };
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (quoted) {
      if (ch !== '"') { cell += ch; continue; }
      const next = src[i + 1];
      if (next === '"') { cell += '"'; i++; }
      else if (next === undefined || next === "," || next === "\n" || next === "\r") quoted = false;
      else cell += '"';
    } else if (ch === '"' && cell.trim() === "") { quoted = true; cell = ""; }
    else if (ch === ",") endCell();
    else if (ch === "\n") endRow();
    else if (ch !== "\r") cell += ch;
  }
  if (cell !== "" || row.length > 0) endRow();
  return rows;
}

/** 藥冊 CSV → { rows, skipped }；沒有名稱或分子量不是正數的列會略過並計數 */
export function csvToRows(text) {
  const table = parseCsv(text);
  if (table.length === 0) return { rows: [], skipped: 0 };
  const header = table[0].map((h) => h.toLowerCase());
  const find = (...keys) => header.findIndex((h) => keys.some((k) => h.includes(k)));
  const nameIdx = find("name", "名稱", "試劑");
  const idx = {
    cas: find("cas"),
    location: find("location", "位置"),
    density: find("density", "密度"),
    molarity: find("molarity", "concentration", "濃度"),
    purity: find("purity", "純度"),
  };
  const mwIdx = find("mw", "分子量");
  const rows = [];
  let skipped = 0;
  for (const cols of table.slice(1)) {
    const name = cols[nameIdx >= 0 ? nameIdx : 0];
    const mw = toNumber(cols[mwIdx >= 0 ? mwIdx : cols.length - 1], UNIT.mw);
    if (!name || !(mw > 0)) { skipped++; continue; }
    const item = { name, mw };
    for (const [field, i] of Object.entries(idx)) item[field] = (i >= 0 && cols[i]) || "";
    rows.push(item);
  }
  return { rows, skipped };
}

const CSV_FIELDS = ["name", "cas", "mw", "location", "density", "molarity", "purity"];

export function rowsToCsv(list) {
  const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  // 開頭的 BOM 讓 Excel 用 UTF-8 開啟，中文才不會變亂碼
  return "\uFEFF" + [CSV_FIELDS.join(","), ...list.map((d) => CSV_FIELDS.map((f) => cell(d[f])).join(","))].join("\r\n");
}

/** 讀文字檔：先當 UTF-8，不是的話用 Big5（繁中 Excel 存的 CSV 常是 Big5） */
export async function readTextFile(file) {
  const buf = await file.arrayBuffer();
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(buf);
  } catch (e) {
    return new TextDecoder("big5").decode(buf);
  }
}
