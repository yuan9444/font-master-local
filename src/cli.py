# -*- coding: utf-8 -*-
"""命令行入口。

用法：
  python -m src.cli migrate                 # 从飞书迁移存量文字数据到 SQLite
  python -m src.cli lang-detect [--limit N]# 检测未标语种的字体（本地离线）
  python -m src.cli tag [--limit N] [--dry]# 视觉模型给未打标签素材回填元素标签
  python -m src.cli list materials|fonts|shops [--q 关键词]
  python -m src.cli show <record_id>
"""
import argparse
import json
import os

from .db import get_db, jload
from . import migrate, lang_detect, sync_push, local_edit


def _cmd_migrate(_args):
    print("迁移结果:", json.dumps(migrate.migrate_all(), ensure_ascii=False))


def _cmd_lang_detect(args):
    print("语种检测:", json.dumps(lang_detect.detect_pending(limit=args.limit, force=args.force), ensure_ascii=False, indent=2))


def _cmd_tag(args):
    from .tagger.material_tagger import tag_materials
    print("标签回填:", json.dumps(tag_materials(limit=args.limit, dry_run=args.dry), ensure_ascii=False, indent=2))


def _cmd_font_tag(args):
    from .tagger.font_tagger import tag_fonts
    print("字体标签回填:", json.dumps(tag_fonts(limit=args.limit, dry_run=args.dry, force=args.force), ensure_ascii=False, indent=2))


def _cmd_cleanup(_args):
    from .tagger.material_tagger import cleanup_generic_tags
    print("泛称清理:", json.dumps(cleanup_generic_tags(), ensure_ascii=False, indent=2))


def _cmd_push(_args):
    print("回写结果:", json.dumps(sync_push.push_all(), ensure_ascii=False))


def _cmd_tag_set(args):
    tags = [t for t in args.tags.split(",") if t.strip()]
    print("本地更新:", json.dumps(local_edit.set_material_tags(args.record_id, tags), ensure_ascii=False))


def _cmd_style_set(args):
    styles = [t for t in args.styles.split(",") if t.strip()]
    print("本地更新:", json.dumps(local_edit.set_material_styles(args.record_id, styles), ensure_ascii=False))


def _cmd_lang_set(args):
    langs = [t for t in args.langs.split(",") if t.strip()]
    print("本地更新:", json.dumps(local_edit.set_font_langs(args.record_id, langs), ensure_ascii=False))


def _cmd_font_tag_set(args):
    styles = [t for t in args.styles.split(",") if t.strip()]
    print("本地更新:", json.dumps(local_edit.set_font_tags(args.record_id, styles), ensure_ascii=False))


def _cmd_list(args):
    conn = get_db()
    table = {"materials": "materials", "fonts": "fonts", "shops": "shops"}[args.table]
    q = (args.q or "").strip()
    like = f"%{q}%"
    if table == "materials":
        sql = "SELECT record_id, material_name, shop, price, tags, styles FROM materials"
        where = " WHERE material_name LIKE ?" if q else ""
        rows = conn.execute(sql + where, (like,) if q else ()).fetchall()
    elif table == "fonts":
        sql = "SELECT record_id, font_name, price, langs, category FROM fonts"
        where = " WHERE font_name LIKE ?" if q else ""
        rows = conn.execute(sql + where, (like,) if q else ()).fetchall()
    else:
        sql = "SELECT record_id, shop_name, material_count, total_consumed, status FROM shops"
        where = " WHERE shop_name LIKE ?" if q else ""
        rows = conn.execute(sql + where, (like,) if q else ()).fetchall()
    for r in rows:
        print(json.dumps(dict(r), ensure_ascii=False))
    print(f"共 {len(rows)} 条")
    conn.close()


def _cmd_show(args):
    conn = get_db()
    rid = args.record_id
    for table, name_field in [("materials", "素材名称"), ("fonts", "字体名称"), ("shops", "店铺名")]:
        row = conn.execute(f"SELECT * FROM {table} WHERE record_id=?", (rid,)).fetchone()
        if row:
            d = dict(row)
            print(f"[{table}] {rid}")
            for k, v in d.items():
                if k in ("images", "font_files", "preview_images", "payment_vouchers",
                         "avatar", "requirement_files"):
                    atts = jload(v, [])
                    if atts:
                        print(f"  {k}:")
                        for a in atts:
                            path = a.get("local_path") or "（未缓存，需要时下载）"
                            print(f"    - {a.get('name')} | {path}")
                    else:
                        print(f"  {k}: 无")
                else:
                    print(f"  {k}: {v}")
            break
    else:
        print("未找到记录:", rid)
    conn.close()


def main():
    p = argparse.ArgumentParser(prog="assets-manager")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("migrate").set_defaults(func=_cmd_migrate)

    pd = sub.add_parser("lang-detect")
    pd.add_argument("--limit", type=int, default=None)
    pd.add_argument("--force", action="store_true", help="已有语种值的也强制重扫")
    pd.set_defaults(func=_cmd_lang_detect)

    pt = sub.add_parser("tag")
    pt.add_argument("--limit", type=int, default=None)
    pt.add_argument("--dry", action="store_true")
    pt.set_defaults(func=_cmd_tag)

    pft = sub.add_parser("font-tag")
    pft.add_argument("--limit", type=int, default=None)
    pft.add_argument("--dry", action="store_true")
    pft.add_argument("--force", action="store_true", help="已有风格词也重新看图补漏（并集补充，不删旧标签）")
    pft.set_defaults(func=_cmd_font_tag)

    sub.add_parser("cleanup").set_defaults(func=_cmd_cleanup)

    pl = sub.add_parser("list")
    pl.add_argument("table", choices=["materials", "fonts", "shops"])
    pl.add_argument("--q", default=None)
    pl.set_defaults(func=_cmd_list)

    ps = sub.add_parser("show")
    ps.add_argument("record_id")
    ps.set_defaults(func=_cmd_show)

    pp = sub.add_parser("push")
    pp.set_defaults(func=_cmd_push)

    ptg = sub.add_parser("tag-set")
    ptg.add_argument("record_id")
    ptg.add_argument("--tags", required=True, help="逗号分隔的元素标签")
    ptg.set_defaults(func=_cmd_tag_set)

    psy = sub.add_parser("style-set")
    psy.add_argument("record_id")
    psy.add_argument("--styles", required=True, help="逗号分隔的风格标签")
    psy.set_defaults(func=_cmd_style_set)

    plg = sub.add_parser("lang-set")
    plg.add_argument("record_id")
    plg.add_argument("--langs", required=True, help="逗号分隔的语种")
    plg.set_defaults(func=_cmd_lang_set)

    pft = sub.add_parser("font-tag-set")
    pft.add_argument("record_id")
    pft.add_argument("--styles", required=True, help="逗号分隔的字体风格标签（语种词自动保留）")
    pft.set_defaults(func=_cmd_font_tag_set)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
