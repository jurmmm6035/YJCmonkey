// ---------- 備份檔格式與檔案輸出 ----------
import { Capacitor } from "@capacitor/core";

const BACKUP_APP = "YJCmonkey";

export function buildBackup({ db, dbVersion, saved, history, samples }) {
  return {
    app: BACKUP_APP,
    type: "backup",
    formatVersion: 1,
    exportedAt: Date.now(),
    data: {
      "reagent-db": db,
      "reagent-db-version": dbVersion,
      "saved-reactions": saved,
      "calc-history": history,
      "sample-compounds": samples,
    },
  };
}

export function isBackup(obj) {
  return !!obj && obj.app === BACKUP_APP && obj.type === "backup" && !!obj.data && typeof obj.data === "object";
}

/** 整理備份內容，壞掉的項目直接略過，避免還原後畫面當掉 */
export function readBackup(obj) {
  const list = (key) => (Array.isArray(obj.data[key]) ? obj.data[key] : []).filter((x) => x && typeof x === "object");
  const reactions = (key) => list(key)
    .filter((e) => e.id && Array.isArray(e.rows))
    .map((e) => ({ ...e, name: String(e.name || "未命名"), savedAt: Number(e.savedAt) || 0, rows: e.rows.filter((r) => r && typeof r === "object") }));
  return {
    exportedAt: Number(obj.exportedAt) || null,
    dbVersion: obj.data["reagent-db-version"] || null,
    db: list("reagent-db").filter((d) => d.name && Number(d.mw) > 0),
    saved: reactions("saved-reactions"),
    history: reactions("calc-history"),
    samples: list("sample-compounds").filter((s) => s.code && s.name && Number(s.mw) > 0),
  };
}

/** 範本／自動紀錄：用 id 合併，兩邊都有時留下較新的那一筆 */
export function mergeById(local, incoming) {
  const map = new Map(local.map((e) => [e.id, e]));
  for (const e of incoming) {
    const cur = map.get(e.id);
    if (!cur || (e.savedAt || 0) > (cur.savedAt || 0)) map.set(e.id, e);
  }
  return [...map.values()];
}

function isIOS() {
  return /iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

/**
 * 把文字存成檔案。回傳 true = 已交給系統，false = 使用者取消。
 * - Android App：WebView 不能直接下載，改成寫入暫存檔再開分享選單
 * - iPhone／iPad：開分享選單，可選「儲存到檔案」
 * - 其他瀏覽器：直接下載
 */
export async function saveTextFile(filename, text, mime) {
  if (Capacitor.isNativePlatform()) {
    const [{ Filesystem, Directory, Encoding }, { Share }] = await Promise.all([
      import("@capacitor/filesystem"), import("@capacitor/share"),
    ]);
    const { uri } = await Filesystem.writeFile({ path: filename, data: text, directory: Directory.Cache, encoding: Encoding.UTF8 });
    try {
      await Share.share({ title: filename, files: [uri] });
      return true;
    } catch (e) {
      if (/cancel/i.test(String(e && e.message))) return false;
      throw e;
    }
  }
  const file = new File([text], filename, { type: mime });
  if (isIOS() && navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file] });
      return true;
    } catch (e) {
      if (e && e.name === "AbortError") return false;
      throw e;
    }
  }
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
  return true;
}
