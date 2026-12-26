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
