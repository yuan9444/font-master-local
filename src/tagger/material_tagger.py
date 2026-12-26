# -*- coding: utf-8 -*-
"""素材元素标签批量回填：读取未打标签且带图的素材，调视觉模型识别并回填。"""
import json
import os

from ..db import get_db, jdump, jload, load_config, ROOT
from .. import feishu_client
from .doubao_vision import DoubaoVisionProvider


def _candidates(conn) -> list[str]:
    rows = conn.execute("SELECT tag FROM tag_dict WHERE category='元素标签' ORDER BY tag").fetchall()
    return [r["tag"] for r in rows]


def _first_image(images: list[dict]):
    return images[0] if images else None


def tag_materials(limit: int | None = None, dry_run: bool = False) -> dict:
    cfg = load_config()
    cache_dir = os.path.join(ROOT, cfg["cache_dir"])
    allow_new = cfg.get("allow_new_tags", False)
    provider = None  # 懒加载：真正调用模型前再初始化，便于无 Key 时预检

    conn = get_db()
    candidates = _candidates(conn)
    rows = conn.execute("SELECT record_id, material_name, images, tags FROM materials").fetchall()
    pending = []
    skipped_no_image = 0
    for r in rows:
        if jload(r["tags"], []):
            continue
        images = jload(r["images"], [])
        if not images:
            skipped_no_image += 1
            continue
        pending.append(r)
    if limit:
        pending = pending[:limit]

    result = {"tagged": 0, "skipped_no_image": skipped_no_image, "results": {}}
    for r in pending:
        images = jload(r["images"], [])
        att = _first_image(images)
        local = feishu_client.download_attachment(
            r["record_id"], att["file_token"], att["name"], "materials", cache_dir
        )
        # 回填缓存路径到元数据
        for im in images:
            if im.get("file_token") == att["file_token"]:
                im["local_path"] = local
        try:
            if provider is None:
                provider = DoubaoVisionProvider()
            tags = provider.recognize(local, candidates)
        except Exception as e:
            result["results"][r["record_id"]] = {"name": r["material_name"], "error": str(e)[:200]}
            continue

        if not allow_new:
            tags = [t for t in tags if t in candidates]
        else:
            for t in tags:
                if t not in candidates:
                    conn.execute(
                        "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, '元素标签', 'model')",
                        (t,),
                    )
                    candidates.append(t)

        if not dry_run:
            conn.execute(
                "UPDATE materials SET tags=?, images=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
                (jdump(tags), jdump(images), r["record_id"]),
            )
            conn.commit()
        result["tagged"] += 1
        result["results"][r["record_id"]] = {"name": r["material_name"], "tags": tags}

    conn.close()
    return result


if __name__ == "__main__":
    print("标签回填结果:", json.dumps(tag_materials(), ensure_ascii=False, indent=2))
