# -*- coding: utf-8 -*-
"""本地改动回写飞书：把本地标脏的记录按字段映射批量写回，成功后清脏标记。"""
from .db import get_db, jload
from . import feishu_client

# 本地列 -> (飞书字段名, 类型)；类型: multi/single/text/number
MATERIAL_FIELDS = {
    "tags": ("元素标签", "multi"),
    "styles": ("风格标签", "multi"),
    "remark": ("备注", "text"),
    "price": ("价格(元)", "number"),
    "order_no": ("订单号", "text"),
    "netdisk_link": ("网盘链接", "text"),
    "license_scope": ("授权范围", "single"),
    "shop": ("店铺", "single"),
    "pay_method": ("支付方式", "multi"),
    "material_name": ("素材名称", "text"),
}

FONT_FIELDS = {
    "langs": ("支持语种", "multi"),
    "remark": ("备注", "text"),
    "price": ("价格(元)", "number"),
    "font_name": ("字体名称", "text"),
    "category": ("分类", "single"),
    "in_use": ("是否使用", "single"),
    "license_scope": ("授权范围", "multi"),
    "tags": ("标签", "multi"),
    "source": ("来源", "multi"),
}


def _cell(row, col, kind):
    val = row[col]
    if kind in ("multi", "single"):
        return jload(val, [])
    if kind == "number":
        return None if val is None else float(val)
    return val


def _build(row, mapping) -> dict:
    body = {}
    for col, (field, kind) in mapping.items():
        cell = _cell(row, col, kind)
        if kind == "text" and not cell:
            continue
        if kind == "number" and cell is None:
            continue
        if kind in ("multi", "single") and not cell:
            continue
        body[field] = cell
    return body


def _push_table(conn, table: str, mapping: dict, table_key: str) -> int:
    rows = conn.execute(f"SELECT * FROM {table} WHERE dirty=1").fetchall()
    if not rows:
        return 0
    updates = {}
    for r in rows:
        body = _build(r, mapping)
        if body:
            updates[r["record_id"]] = body

    items = list(updates.items())
    for i in range(0, len(items), 200):  # 批量上限 200
        batch = dict(items[i:i + 200])
        feishu_client.batch_update(table_key, batch)

    for r in rows:
        conn.execute(
            f"UPDATE {table} SET dirty=0, updated_at=datetime('now','localtime') WHERE record_id=?",
            (r["record_id"],),
        )
    conn.commit()
    return len(rows)


def push_all() -> dict:
    conn = get_db()
    try:
        n_font = _push_table(conn, "fonts", FONT_FIELDS, "fonts")
        n_mat = _push_table(conn, "materials", MATERIAL_FIELDS, "materials")
    finally:
        conn.close()
    return {"pushed_fonts": n_font, "pushed_materials": n_mat}


if __name__ == "__main__":
    print("回写结果:", push_all())
