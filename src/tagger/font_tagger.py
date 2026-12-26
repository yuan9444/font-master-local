# -*- coding: utf-8 -*-
"""字体风格标签回填：看预览图，由视觉模型判断字形骨架与风格气质，并入 fonts.tags。

口径：
- 语种词（中文 / 英文 / 日文 / 韩文等）归「支持语种」列，本模块识别出的风格词并入「标签」；
  合并时现有语种词与已有风格词原样保留，不清出。
- 本地有未回写改动（dirty=1）的记录不覆盖；无预览图的字体跳过。
"""
import os
import time

from ..db import get_db, jdump, jload, load_config, ROOT
from .. import feishu_client
from .doubao_vision import DoubaoVisionProvider

# 现有标签里属于语种的词：模型不打、合并时原样保留
LANG_WORDS = {
    "简体中文", "繁体中文", "日文", "韩文", "英文", "俄文", "法文", "德文", "中文",
}


def _candidates(conn) -> list[str]:
    rows = conn.execute("SELECT tag FROM tag_dict WHERE category='标签' ORDER BY tag").fetchall()
    return [r["tag"] for r in rows]


def _dedup(seq: list[str]) -> list[str]:
    return list(dict.fromkeys([x for x in seq if x.strip()]))


def _split_lang(tags: list[str]):
    """把现有标签拆成语种词与风格词两组。"""
    langs = [t for t in tags if t in LANG_WORDS]
    styles = [t for t in tags if t not in LANG_WORDS]
    return langs, styles


def tag_fonts(limit: int | None = None, dry_run: bool = False, force: bool = False) -> dict:
    cfg = load_config()
    cache_dir = os.path.join(ROOT, cfg["cache_dir"])
    allow_new = cfg.get("allow_new_tags", False)
    provider = None  # 懒加载：真正调用模型前再初始化，便于无 Key 时预检

    conn = get_db()
    cand = _candidates(conn)
    rows = conn.execute(
        "SELECT record_id, font_name, preview_images, tags, dirty FROM fonts"
    ).fetchall()

    pending = []
    skipped_no_image = 0
    for r in rows:
        if r["dirty"]:
            continue
        prev = jload(r["preview_images"], [])
        if not prev:
            skipped_no_image += 1
            continue
        existing = jload(r["tags"], [])
        _, existing_styles = _split_lang(existing)
        if not force and existing_styles:
            continue  # 已有风格词，不重打
        pending.append(r)
    if limit:
        pending = pending[:limit]

    result = {"tagged": 0, "skipped_no_image": skipped_no_image, "results": {}}
    for r in pending:
        time.sleep(0.8)  # 控制请求频率，避免连续下载触发限流 / token 连锁过期
        prev = jload(r["preview_images"], [])
        try:
            att = prev[0]
            local = feishu_client.download_attachment(
                r["record_id"], att["file_token"], att["name"], "fonts", cache_dir
            )
            # 回填缓存路径到元数据
            for im in prev:
                if im.get("file_token") == att["file_token"]:
                    im["local_path"] = local
            if provider is None:
                provider = DoubaoVisionProvider()
            new_styles = provider.recognize_font(local, cand)
        except Exception as e:
            result["results"][r["record_id"]] = {"name": r["font_name"], "error": str(e)[:200]}
            continue

        if allow_new:
            for t in new_styles:
                if t not in cand:
                    conn.execute(
                        "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, '标签', 'model')",
                        (t,),
                    )
                    cand.append(t)
        else:
            new_styles = [t for t in new_styles if t in cand]

        existing = jload(r["tags"], [])
        keep_lang, keep_styles = _split_lang(existing)
        # force 全量重打：风格词以模型本次判定为准（旧不准标签一并纠正）；
        # 非 force：仅补空缺，保留已有风格词。语种词始终保留。
        old_styles = [] if force else keep_styles
        merged = _dedup(keep_lang + old_styles + new_styles)

        if not dry_run:
            conn.execute(
                "UPDATE fonts SET tags=?, preview_images=?, dirty=1, "
                "updated_at=datetime('now','localtime') WHERE record_id=?",
                (jdump(merged), jdump(prev), r["record_id"]),
            )
            conn.commit()
        result["tagged"] += 1
        result["results"][r["record_id"]] = {"name": r["font_name"], "tags": merged}

    conn.close()
    return result


if __name__ == "__main__":
    import json
    print("字体标签回填:", json.dumps(tag_fonts(), ensure_ascii=False, indent=2))
