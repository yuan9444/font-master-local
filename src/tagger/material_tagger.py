# -*- coding: utf-8 -*-
"""素材标签批量回填：读取未打全标签且带图的素材，调视觉模型同时识别元素标签与风格标签。"""
import json
import os

from ..db import get_db, jdump, jload, load_config, ROOT
from .. import feishu_client
from .doubao_vision import DoubaoVisionProvider


def _candidates(conn, category: str) -> list[str]:
    rows = conn.execute(
        "SELECT tag FROM tag_dict WHERE category=? ORDER BY tag", (category,)
    ).fetchall()
    return [r["tag"] for r in rows]


def _first_image(images: list[dict]):
    return images[0] if images else None


def _dedup(seq: list[str]) -> list[str]:
    return list(dict.fromkeys([x for x in seq if x.strip()]))


# 泛称 → 其细类标签；当最终标签里出现任一细类时，剔除对应的泛称
GENERIC_TO_SUB = {
    "花": frozenset({"四叶草", "樱花", "玫瑰", "百合", "郁金香", "向日葵", "牵牛花", "雏菊"}),
    "水果": frozenset({"草莓", "苹果", "蜜瓜", "樱桃", "葡萄", "西瓜", "栗子", "橘子"}),
    "甜点": frozenset({"蛋糕", "布丁", "饼干", "马卡龙", "巧克力", "冰淇淋", "糖果", "可颂", "面包", "团子"}),
    "零食": frozenset({"饼干", "薯条", "坚果", "糖果"}),
}


def _drop_generic(tags: list[str]) -> list[str]:
    """存在细类时剔除被替代的泛称标签。"""
    tags = list(tags)
    for generic, subs in GENERIC_TO_SUB.items():
        if generic in tags and any(s in tags for s in subs):
            tags.remove(generic)
    return tags


def cleanup_generic_tags(conn=None) -> dict:
    """离线清理存量元素标签中的泛称（不调模型）；被细类覆盖的泛称剔除并置脏。"""
    own = conn is None
    if own:
        conn = get_db()
    rows = conn.execute("SELECT record_id, material_name, tags FROM materials").fetchall()
    changed = {}
    for r in rows:
        old = jload(r["tags"], [])
        new = _dedup(_drop_generic(old))
        if new != old:
            conn.execute(
                "UPDATE materials SET tags=?, dirty=1, updated_at=datetime('now','localtime') WHERE record_id=?",
                (jdump(new), r["record_id"]),
            )
            changed[r["record_id"]] = {"name": r["material_name"], "removed": sorted(set(old) - set(new))}
    conn.commit()
    if own:
        conn.close()
    return {"cleaned": len(changed), "results": changed}



def tag_materials(limit: int | None = None, dry_run: bool = False) -> dict:
    cfg = load_config()
    cache_dir = os.path.join(ROOT, cfg["cache_dir"])
    allow_new = cfg.get("allow_new_tags", False)
    provider = None  # 懒加载：真正调用模型前再初始化，便于无 Key 时预检

    conn = get_db()
    ele_cand = _candidates(conn, "元素标签")
    sty_cand = _candidates(conn, "风格标签")
    rows = conn.execute(
        "SELECT record_id, material_name, images, tags, styles FROM materials"
    ).fetchall()

    pending = []
    skipped_no_image = 0
    for r in rows:
        tags = jload(r["tags"], [])
        styles = jload(r["styles"], [])
        images = jload(r["images"], [])
        if not images:
            skipped_no_image += 1
            continue
        if not tags or not styles:
            pending.append(r)
    if limit:
        pending = pending[:limit]

    result = {"tagged": 0, "skipped_no_image": skipped_no_image, "results": {}}
    for r in pending:
        images = jload(r["images"], [])
        try:
            att = _first_image(images)
            local = feishu_client.download_attachment(
                r["record_id"], att["file_token"], att["name"], "materials", cache_dir
            )
            # 回填缓存路径到元数据
            for im in images:
                if im.get("file_token") == att["file_token"]:
                    im["local_path"] = local
            if provider is None:
                provider = DoubaoVisionProvider()
            tags_result = provider.recognize(local, ele_cand, sty_cand)
        except Exception as e:
            result["results"][r["record_id"]] = {"name": r["material_name"], "error": str(e)[:200]}
            continue

        new_ele = tags_result.get("elements", [])
        new_sty = tags_result.get("styles", [])

        if allow_new:
            for t in new_ele:
                if t not in ele_cand:
                    conn.execute(
                        "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, '元素标签', 'model')",
                        (t,),
                    )
                    ele_cand.append(t)
            for t in new_sty:
                if t not in sty_cand:
                    conn.execute(
                        "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, '风格标签', 'model')",
                        (t,),
                    )
                    sty_cand.append(t)
        else:
            new_ele = [t for t in new_ele if t in ele_cand]
            new_sty = [t for t in new_sty if t in sty_cand]

        tags = _dedup(_drop_generic(jload(r["tags"], []) + new_ele))
        styles = _dedup(jload(r["styles"], []) + new_sty)

        if not dry_run:
            conn.execute(
                "UPDATE materials SET tags=?, styles=?, images=?, dirty=1, "
                "updated_at=datetime('now','localtime') WHERE record_id=?",
                (jdump(tags), jdump(styles), jdump(images), r["record_id"]),
            )
            conn.commit()
        result["tagged"] += 1
        result["results"][r["record_id"]] = {
            "name": r["material_name"], "tags": tags, "styles": styles,
        }

    conn.close()
    return result


if __name__ == "__main__":
    print("标签回填结果:", json.dumps(tag_materials(), ensure_ascii=False, indent=2))
