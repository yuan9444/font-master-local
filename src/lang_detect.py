# -*- coding: utf-8 -*-
"""本地离线语种检测：解析字体 cmap 字符集，判定支持语种。

口径沿用历史脚本（detect_new.py）：按各语种样本字符覆盖率 + 区间判定。
合法选项（与飞书字段一致）：简体中文、繁体中文、日文、韩文、英文、俄文、法文、德文。
本模块不联网；字体文件按需从飞书缓存到本地后读取。
"""
import os
import zipfile

from fontTools.ttLib import TTCollection, TTFont

from .db import get_db, jload, load_config, ROOT
from . import feishu_client

LATIN_LOWER = "abcdefghijklmnopqrstuvwxyz"
LATIN_UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
HIRA = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん"
KATA = "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲン"
CYR = "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдежзиклмнопрстуфхцчшщъыьэюя"
SIMP = "们这国书对会来说东车马龙见话实现学习开关门问时过还进远处离"
TRAD = "們這國書對會來說東車馬龍見話實現學習開關門問時過還進遠處離"
# 注：法文/德文与拉丁字母高度重叠，本地 cmap 无法可靠区分，留人工标注，不做自动判定。

FONT_EXTS = (".ttf", ".otf", ".ttc")
VALID_LANGS = ["简体中文", "繁体中文", "日文", "韩文", "英文", "俄文", "法文", "德文"]


def cmap_chars(path: str) -> set:
    chars = set()
    try:
        if path.lower().endswith(".ttc"):
            coll = TTCollection(path)
            for font in coll.fonts:
                for t in font["cmap"].tables:
                    chars.update(t.cmap.keys())
        else:
            font = TTFont(path, fontNumber=0)
            for t in font["cmap"].tables:
                chars.update(t.cmap.keys())
    except Exception as e:  # 单文件读失败不影响其他字体
        print(f"[warn] 读取字体失败 {path}: {e}")
    return chars


def _coverage(chars: set, sample: str) -> float:
    if not sample:
        return 0.0
    return sum(1 for c in sample if ord(c) in chars) / len(sample)


def _cnt_range(chars: set, lo: int, hi: int) -> int:
    return sum(1 for c in chars if lo <= c <= hi)


# 附加语种的绝对字符数下限；且需达到主体语种字符量的占比，避免附带字形被误判
MIN_CHAR = 30
BODY_RATIO = 0.15


def detect_langs(chars: set) -> list[str]:
    ja = _cnt_range(chars, 0x3040, 0x309F) + _cnt_range(chars, 0x30A0, 0x30FF)
    ko = _cnt_range(chars, 0xAC00, 0xD7AF) + _cnt_range(chars, 0x1100, 0x11FF)
    ru = _cnt_range(chars, 0x0400, 0x04FF)
    zh = _cnt_range(chars, 0x4E00, 0x9FFF)
    body = max(ja, ko, ru, zh, 1)

    langs = []
    if _coverage(chars, LATIN_LOWER) >= 0.8 and _coverage(chars, LATIN_UPPER) >= 0.8:
        langs.append("英文")

    def dominant(n: int) -> bool:
        return n >= MIN_CHAR and n >= BODY_RATIO * body

    if dominant(ko):
        langs.append("韩文")
    if dominant(ja):
        langs.append("日文")
    if dominant(ru):
        langs.append("俄文")
    if zh >= MIN_CHAR:
        if _coverage(chars, SIMP) >= 0.5:
            langs.append("简体中文")
        if _coverage(chars, TRAD) >= 0.5:
            langs.append("繁体中文")
    # 按固定合法顺序输出
    return [l for l in VALID_LANGS if l in langs]


def _collect_fonts(cache_dir: str) -> list[str]:
    fonts = []
    for root, _, names in os.walk(cache_dir):
        if "__MACOSX" in root:
            continue
        for n in names:
            if n.startswith("._"):
                continue
            if n.lower().endswith(FONT_EXTS):
                fonts.append(os.path.join(root, n))
    return sorted(set(fonts))


def _ensure_local(attachments: list[dict], record_id: str, cache_dir: str) -> str:
    """下载记录附件到缓存；解压 zip；返回该记录缓存目录。"""
    rec_dir = os.path.join(cache_dir, "fonts", record_id)
    os.makedirs(rec_dir, exist_ok=True)
    for att in attachments:
        token = att.get("file_token")
        name = att.get("name")
        if not token or not name:
            continue
        local = os.path.join(rec_dir, name)
        if not os.path.exists(local):
            feishu_client.download_attachment(record_id, token, name, "fonts", cache_dir)
        if name.lower().endswith(".zip") and os.path.exists(local):
            try:
                with zipfile.ZipFile(local) as z:
                    z.extractall(rec_dir)
            except Exception as e:
                print(f"[warn] 解压失败 {name}: {e}")
    return rec_dir


def detect_record(conn, record_id: str, force: bool = False) -> list[str]:
    """检测单条字体记录并回填 langs；返回判定语种。本地有未回写改动时不覆盖。"""
    row = conn.execute("SELECT font_files, langs, dirty FROM fonts WHERE record_id=?", (record_id,)).fetchone()
    if not row:
        return []
    if row["dirty"]:
        return jload(row["langs"], [])
    attachments = jload(row["font_files"], [])
    if not attachments:
        return []

    cfg = load_config()
    cache_dir = os.path.join(ROOT, cfg["cache_dir"])
    rec_dir = _ensure_local(attachments, record_id, cache_dir)
    fonts = _collect_fonts(rec_dir)
    if not fonts:
        return []

    chars = set()
    for fp in fonts:
        chars |= cmap_chars(fp)
    langs = detect_langs(chars)
    if langs:
        conn.execute(
            "UPDATE fonts SET langs=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
            (__import__("json").dumps(langs, ensure_ascii=False), record_id),
        )
    else:
        conn.execute(
            "UPDATE fonts SET langs=?, updated_at=datetime('now','localtime') WHERE record_id=?",
            (__import__("json").dumps(langs, ensure_ascii=False), record_id),
        )
    conn.commit()
    return langs


def detect_pending(limit: int | None = None, force: bool = False) -> dict:
    """检测语种：默认只跑 langs 为空的记录；force=True 时连已有值的一起重扫（本地未回写改动除外）。"""
    conn = get_db()
    rows = conn.execute(
        "SELECT record_id, font_name, langs, dirty FROM fonts WHERE font_files IS NOT NULL AND font_files != '[]'"
    ).fetchall()
    pending = []
    for r in rows:
        if r["dirty"]:
            continue
        langs = jload(r["langs"], [])
        if not force and langs:
            continue
        pending.append(r)
    if limit:
        pending = pending[:limit]
    done = {}
    for r in pending:
        langs = detect_record(conn, r["record_id"], force=force)
        done[r["record_id"]] = {"name": r["font_name"], "langs": langs}
    conn.close()
    return {"detected": len(done), "results": done}


if __name__ == "__main__":
    print("语种检测结果:", detect_pending())
