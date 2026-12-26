# -*- coding: utf-8 -*-
"""从飞书多维表格迁移存量数据到本地 SQLite。

策略（按已确认口径）：
- 只迁文字 / 数值 / 日期 / 选项 / 关联；附件不下载二进制，仅存元数据（file_token/name/size）。
- lookup / formula 派生字段先存快照值；素材数、消费合计在本地按关联关系重算。
- 幂等：按 record_id upsert，可重复执行。
"""
import json
import os

from .db import get_db, jdump, jload, ROOT, load_config
from . import feishu_client

SEED_DIR = os.path.join(ROOT, "data", "seed")


# ---------- 值规范化 ----------

def as_text(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v.strip() or None
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        parts = []
        for seg in v:
            if isinstance(seg, dict):
                parts.append(str(seg.get("text") or seg.get("name") or ""))
            else:
                parts.append(str(seg))
        return " ".join(p for p in parts if p).strip() or None
    return str(v)


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            if isinstance(x, dict):
                out.append(str(x.get("text") or x.get("name") or x.get("id") or ""))
            else:
                out.append(str(x))
        return [x for x in out if x]
    if isinstance(v, str):
        return [v] if v.strip() else []
    return [str(v)]


def as_single(v):
    lst = as_list(v)
    return lst[0] if lst else None


def as_num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_attachments(v):
    out = []
    for att in as_list(v):
        # 附件在 JSON 模式下是 dict；as_list 已兜底成字符串，这里优先用原始 dict
        pass
    if isinstance(v, list):
        for att in v:
            if isinstance(att, dict):
                out.append({
                    "file_token": att.get("file_token"),
                    "name": att.get("name"),
                    "size": att.get("size"),
                    "local_path": None,
                })
    return out


def as_links(v):
    links = []
    if isinstance(v, list):
        for x in v:
            if isinstance(x, dict) and x.get("id"):
                links.append(x["id"])
            elif isinstance(x, str):
                links.append(x)
    return links


# ---------- 迁移 ----------

def migrate_fonts(conn):
    rows = feishu_client.list_records("fonts")
    dirty = {x["record_id"] for x in conn.execute("SELECT record_id FROM fonts WHERE dirty=1")}
    for r in rows:
        if r["record_id"] in dirty:
            continue  # 本地有未回写改动，不被飞书侧覆盖
        conn.execute(
            """
            INSERT INTO fonts (
                record_id, font_name, file_name, font_files, preview_images, payment_vouchers,
                purchase_time, source_url, license_scope, in_use, price, copyright_status,
                used_project, tags, purchase_detail, source, scope_note, remark, expire_date,
                category, langs, updated_at
            ) VALUES (
                :record_id, :font_name, :file_name, :font_files, :preview_images, :payment_vouchers,
                :purchase_time, :source_url, :license_scope, :in_use, :price, :copyright_status,
                :used_project, :tags, :purchase_detail, :source, :scope_note, :remark, :expire_date,
                :category, :langs, datetime('now','localtime')
            )
            ON CONFLICT(record_id) DO UPDATE SET
                font_name=excluded.font_name, file_name=excluded.file_name,
                font_files=excluded.font_files, preview_images=excluded.preview_images,
                payment_vouchers=excluded.payment_vouchers, purchase_time=excluded.purchase_time,
                source_url=excluded.source_url, license_scope=excluded.license_scope,
                in_use=excluded.in_use, price=excluded.price, copyright_status=excluded.copyright_status,
                used_project=excluded.used_project, tags=excluded.tags, purchase_detail=excluded.purchase_detail,
                source=excluded.source, scope_note=excluded.scope_note, remark=excluded.remark,
                expire_date=excluded.expire_date, category=excluded.category, langs=excluded.langs,
                updated_at=excluded.updated_at
            """,
            {
                "record_id": r["record_id"],
                "font_name": as_text(r.get("字体名称")),
                "file_name": as_text(r.get("文件名")),
                "font_files": jdump(as_attachments(r.get("字体文件"))),
                "preview_images": jdump(as_attachments(r.get("预览图"))),
                "payment_vouchers": jdump(as_attachments(r.get("支付凭证"))),
                "purchase_time": as_text(r.get("购买时间")),
                "source_url": as_text(r.get("来源网址")),
                "license_scope": jdump(as_list(r.get("授权范围"))),
                "in_use": as_single(r.get("是否使用")),
                "price": as_num(r.get("价格(元)")),
                "copyright_status": as_text(r.get("版权状态")),
                "used_project": as_text(r.get("使用项目")),
                "tags": jdump(as_list(r.get("标签"))),
                "purchase_detail": as_text(r.get("购买详情")),
                "source": jdump(as_list(r.get("来源"))),
                "scope_note": as_text(r.get("范围说明")),
                "remark": as_text(r.get("备注")),
                "expire_date": as_text(r.get("到期日期")),
                "category": as_single(r.get("分类")),
                "langs": jdump(as_list(r.get("支持语种"))),
            },
        )
    conn.commit()
    return len(rows)


def migrate_materials(conn):
    rows = feishu_client.list_records("materials")
    dirty = {x["record_id"] for x in conn.execute("SELECT record_id FROM materials WHERE dirty=1")}
    links = []
    for r in rows:
        if r["record_id"] in dirty:
            continue  # 本地有未回写改动，不被飞书侧覆盖
        conn.execute(
            """
            INSERT INTO materials (
                record_id, material_name, end_time, price, remark, purchase_time, images, tags, styles,
                netdisk_link, license_scope, shop, order_no, pay_method, payment_vouchers, updated_at
            ) VALUES (
                :record_id, :material_name, :end_time, :price, :remark, :purchase_time, :images, :tags, :styles,
                :netdisk_link, :license_scope, :shop, :order_no, :pay_method, :payment_vouchers,
                datetime('now','localtime')
            )
            ON CONFLICT(record_id) DO UPDATE SET
                material_name=excluded.material_name, end_time=excluded.end_time, price=excluded.price,
                remark=excluded.remark, purchase_time=excluded.purchase_time, images=excluded.images,
                tags=excluded.tags, styles=excluded.styles, netdisk_link=excluded.netdisk_link,
                license_scope=excluded.license_scope, shop=excluded.shop, order_no=excluded.order_no,
                pay_method=excluded.pay_method, payment_vouchers=excluded.payment_vouchers, updated_at=excluded.updated_at
            """,
            {
                "record_id": r["record_id"],
                "material_name": as_text(r.get("素材名称")),
                "end_time": as_text(r.get("结束时间")),
                "price": as_num(r.get("价格(元)")),
                "remark": as_text(r.get("备注")),
                "purchase_time": as_text(r.get("购买时间")),
                "images": jdump(as_attachments(r.get("宣图"))),
                "tags": jdump(as_list(r.get("元素标签"))),
                "styles": jdump(as_list(r.get("风格标签"))),
                "netdisk_link": as_text(r.get("网盘链接")),
                "license_scope": as_single(r.get("授权范围")),
                "shop": as_single(r.get("店铺")),
                "order_no": as_text(r.get("订单号")),
                "pay_method": jdump(as_list(r.get("支付方式"))),
                "payment_vouchers": jdump(as_attachments(r.get("支付凭证"))),
            },
        )
        for shop_id in as_links(r.get("登记店铺")):
            links.append((shop_id, r["record_id"]))
    conn.commit()
    return rows, links


def migrate_shops(conn, material_links):
    rows = feishu_client.list_records("shops")
    shop_links = []
    for r in rows:
        conn.execute(
            """
            INSERT INTO shops (
                record_id, shop_name, register_date, contact_platform, avatar, remark,
                requirement_files, address, contact, status, total_consumed, material_count, updated_at
            ) VALUES (
                :record_id, :shop_name, :register_date, :contact_platform, :avatar, :remark,
                :requirement_files, :address, :contact, :status, :total_consumed, :material_count,
                datetime('now','localtime')
            )
            ON CONFLICT(record_id) DO UPDATE SET
                shop_name=excluded.shop_name, register_date=excluded.register_date,
                contact_platform=excluded.contact_platform, avatar=excluded.avatar, remark=excluded.remark,
                requirement_files=excluded.requirement_files, address=excluded.address, contact=excluded.contact,
                status=excluded.status, total_consumed=excluded.total_consumed,
                material_count=excluded.material_count, updated_at=excluded.updated_at
            """,
            {
                "record_id": r["record_id"],
                "shop_name": as_text(r.get("店铺名")),
                "register_date": as_text(r.get("登记日期")),
                "contact_platform": as_text(r.get("联系平台")),
                "avatar": jdump(as_attachments(r.get("店铺头像"))),
                "remark": as_text(r.get("备注")),
                "requirement_files": jdump(as_attachments(r.get("使用要求"))),
                "address": as_text(r.get("地址")),
                "contact": as_text(r.get("联系人")),
                "status": as_text(r.get("登记状态")),
                "total_consumed": as_text(r.get("消费合计")),
                "material_count": None,  # 本地重算
            },
        )
        for mat_id in as_links(r.get("素材")):
            shop_links.append((r["record_id"], mat_id))
    conn.commit()
    return rows, shop_links


def rebuild_links(conn, material_links, shop_links):
    conn.execute("DELETE FROM shop_materials")
    pairs = set(material_links) | set(shop_links)
    conn.executemany(
        "INSERT OR IGNORE INTO shop_materials (shop_record_id, material_record_id) VALUES (?, ?)",
        list(pairs),
    )
    conn.commit()
    return len(pairs)


def recompute_derived(conn):
    """按关联关系重算每个店铺的素材数与消费合计。"""
    shops = conn.execute("SELECT record_id FROM shops").fetchall()
    for s in shops:
        sid = s["record_id"]
        mats = conn.execute(
            "SELECT m.price FROM shop_materials sm JOIN materials m ON m.record_id = sm.material_record_id "
            "WHERE sm.shop_record_id = ?", (sid,)).fetchall()
        count = len(mats)
        total = round(sum((m["price"] or 0) for m in mats), 2)
        conn.execute(
            "UPDATE shops SET material_count=?, total_consumed=? WHERE record_id=?",
            (count, str(total), sid),
        )
    conn.commit()


def import_tag_dict(conn):
    """导入元素/风格/字体种子词表；同时把存量已用选项补进字典。"""
    for seed_name, category in [
        ("element_tags.json", "元素标签"),
        ("style_tags.json", "风格标签"),
        ("font_tags.json", "标签"),
    ]:
        seed = os.path.join(SEED_DIR, seed_name)
        if os.path.exists(seed):
            data = json.load(open(seed, encoding="utf-8"))
            for opt in data.get("options", []):
                conn.execute(
                    "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, ?, ?)",
                    (opt["name"], category, "seed"),
                )
    for row in conn.execute("SELECT tags, styles FROM materials"):
        for t in jload(row["tags"], []):
            conn.execute(
                "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, ?, ?)",
                (t, "元素标签", "existing"),
            )
        for t in jload(row["styles"], []):
            conn.execute(
                "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, ?, ?)",
                (t, "风格标签", "existing"),
            )
    for row in conn.execute("SELECT langs FROM fonts"):
        for t in jload(row["langs"], []):
            conn.execute(
                "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, ?, ?)",
                (t, "支持语种", "existing"),
            )
    for row in conn.execute("SELECT tags FROM fonts"):
        for t in jload(row["tags"], []):
            conn.execute(
                "INSERT OR IGNORE INTO tag_dict (tag, category, source) VALUES (?, ?, ?)",
                (t, "标签", "existing"),
            )
    conn.commit()


def migrate_all():
    conn = get_db()
    n_fonts = migrate_fonts(conn)
    mat_rows, mat_links = migrate_materials(conn)
    shop_rows, shop_links = migrate_shops(conn, mat_links)
    n_links = rebuild_links(conn, mat_links, shop_links)
    recompute_derived(conn)
    import_tag_dict(conn)
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('last_migrate', datetime('now','localtime')) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
    )
    conn.commit()
    conn.close()
    return {
        "fonts": n_fonts,
        "materials": len(mat_rows),
        "shops": len(shop_rows),
        "links": n_links,
    }


if __name__ == "__main__":
    print("迁移结果:", migrate_all())
