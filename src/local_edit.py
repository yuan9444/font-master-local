# -*- coding: utf-8 -*-
"""本地编辑：改素材标签 / 字体语种，标脏待回写飞书。"""
from .db import get_db, jdump, jload, load_config
from .lang_detect import VALID_LANGS


def _known_tags(conn) -> set:
    return {r["tag"] for r in conn.execute("SELECT tag FROM tag_dict WHERE category='元素标签'")}


def set_material_tags(record_id: str, tags: list[str]) -> dict:
    cfg = load_config()
    allow_new = cfg.get("allow_new_tags", False)
    conn = get_db()
    row = conn.execute("SELECT tags FROM materials WHERE record_id=?", (record_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError(f"素材不存在: {record_id}")
    known = _known_tags(conn)
    clean = [t.strip() for t in tags if t.strip()]
    if not allow_new:
        clean = [t for t in clean if t in known]
    else:
        for t in clean:
            if t not in known:
                conn.execute(
                    "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, '元素标签', 'local')",
                    (t,),
                )
                known.add(t)
    conn.execute(
        "UPDATE materials SET tags=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
        (jdump(clean), record_id),
    )
    conn.commit()
    conn.close()
    return {"record_id": record_id, "tags": clean}


def set_material_styles(record_id: str, styles: list[str]) -> dict:
    cfg = load_config()
    allow_new = cfg.get("allow_new_tags", False)
    conn = get_db()
    row = conn.execute("SELECT styles FROM materials WHERE record_id=?", (record_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError(f"素材不存在: {record_id}")
    known = {r["tag"] for r in conn.execute("SELECT tag FROM tag_dict WHERE category='风格标签'")}
    clean = [t.strip() for t in styles if t.strip()]
    if not allow_new:
        clean = [t for t in clean if t in known]
    else:
        for t in clean:
            if t not in known:
                conn.execute(
                    "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, '风格标签', 'local')",
                    (t,),
                )
                known.add(t)
    conn.execute(
        "UPDATE materials SET styles=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
        (jdump(clean), record_id),
    )
    conn.commit()
    conn.close()
    return {"record_id": record_id, "styles": clean}


def set_font_langs(record_id: str, langs: list[str]) -> dict:
    conn = get_db()
    row = conn.execute("SELECT langs FROM fonts WHERE record_id=?", (record_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError(f"字体不存在: {record_id}")
    clean = [l for l in {x.strip() for x in langs if x.strip()} if l in VALID_LANGS]
    unknown = [l for l in langs if l.strip() and l.strip() not in VALID_LANGS]
    conn.execute(
        "UPDATE fonts SET langs=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
        (jdump(clean), record_id),
    )
    conn.commit()
    conn.close()
    return {"record_id": record_id, "langs": clean, "skipped_unknown": unknown}


# 标签列里属于语种的词：手动编辑风格词时原样保留，不清出
_LANG_WORDS = {"简体中文", "繁体中文", "日文", "韩文", "英文", "俄文", "法文", "德文", "中文"}


def set_font_tags(record_id: str, styles: list[str]) -> dict:
    """手动修正字体风格标签；现有语种词保留，风格词按「标签」词表校验后置脏。"""
    conn = get_db()
    row = conn.execute("SELECT tags FROM fonts WHERE record_id=?", (record_id,)).fetchone()
    if not row:
        conn.close()
        raise KeyError(f"字体不存在: {record_id}")
    known = {r["tag"] for r in conn.execute("SELECT tag FROM tag_dict WHERE category='标签'")}
    existing = jload(row["tags"], [])
    keep_lang = [t for t in existing if t in _LANG_WORDS]
    clean = [t.strip() for t in styles if t.strip()]
    skipped = [t for t in clean if t not in known]
    clean = [t for t in clean if t in known]
    merged = list(dict.fromkeys(keep_lang + clean))
    conn.execute(
        "UPDATE fonts SET tags=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
        (jdump(merged), record_id),
    )
    conn.commit()
    conn.close()
    return {"record_id": record_id, "tags": merged, "skipped_unknown": skipped}
