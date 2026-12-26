# -*- coding: utf-8 -*-
"""SQLite 连接、建表与配置加载。

数据库文件位于 data/ 目录，附件二进制不入库：
- 文字 / 数值 / 日期 / 选项 / 关联 直接落 SQLite；
- 附件只存元数据（file_token / name / size），图片按需缓存到 assets/cache 后回填 local_path。
"""
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
DB_PATH = os.path.join(DATA_DIR, "assets.db")

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS fonts (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  record_id       TEXT UNIQUE NOT NULL,
  font_name       TEXT,          -- 字体名称
  file_name       TEXT,          -- 文件名
  font_files      TEXT,          -- JSON: 字体文件附件 [{file_token,name,size,local_path}]
  preview_images  TEXT,          -- JSON: 预览图附件
  payment_vouchers TEXT,         -- JSON: 支付凭证附件
  purchase_time   TEXT,
  source_url      TEXT,
  license_scope   TEXT,          -- JSON 多选 授权范围
  in_use          TEXT,          -- 单选 是否使用
  price           REAL,
  copyright_status TEXT,
  used_project    TEXT,
  tags            TEXT,          -- JSON 多选 标签
  purchase_detail TEXT,
  source          TEXT,          -- JSON 多选 来源
  scope_note      TEXT,
  remark          TEXT,
  expire_date     TEXT,
  category        TEXT,          -- 单选 分类
  langs           TEXT,          -- JSON 多选 支持语种
  dirty           INTEGER NOT NULL DEFAULT 0,  -- 本地改动未回写飞书
  created_at      TEXT DEFAULT (datetime('now','localtime')),
  updated_at      TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS materials (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  record_id         TEXT UNIQUE NOT NULL,
  material_name    TEXT,
  end_time          TEXT,
  price             REAL,
  remark            TEXT,
  purchase_time     TEXT,
  images            TEXT,        -- JSON 宣图附件
  tags              TEXT,        -- JSON 多选 元素标签
  styles            TEXT,        -- JSON 多选 风格标签
  netdisk_link      TEXT,
  license_scope     TEXT,
  shop              TEXT,        -- 单选 店铺
  order_no          TEXT,
  pay_method        TEXT,        -- JSON 多选 支付方式
  payment_vouchers TEXT,        -- JSON 支付凭证附件
  dirty            INTEGER NOT NULL DEFAULT 0,  -- 本地改动未回写飞书
  created_at        TEXT DEFAULT (datetime('now','localtime')),
  updated_at        TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS shops (
  id                INTEGER PRIMARY KEY AUTOINCREMENT,
  record_id         TEXT UNIQUE NOT NULL,
  shop_name         TEXT,
  register_date     TEXT,
  contact_platform  TEXT,
  avatar            TEXT,        -- JSON 店铺头像
  remark            TEXT,
  requirement_files TEXT,        -- JSON 使用要求附件
  address           TEXT,
  contact           TEXT,
  status            TEXT,        -- formula 登记状态（快照，可重算）
  total_consumed    TEXT,        -- lookup 消费合计（快照，可重算）
  material_count    INTEGER,     -- lookup 素材数（快照，可重算）
  created_at        TEXT DEFAULT (datetime('now','localtime')),
  updated_at        TEXT DEFAULT (datetime('now','localtime'))
);

CREATE TABLE IF NOT EXISTS shop_materials (
  shop_record_id     TEXT NOT NULL,
  material_record_id TEXT NOT NULL,
  PRIMARY KEY (shop_record_id, material_record_id)
);

CREATE TABLE IF NOT EXISTS tag_dict (
  tag      TEXT NOT NULL,
  category TEXT NOT NULL,
  source   TEXT,
  PRIMARY KEY (tag, category)
);

CREATE TABLE IF NOT EXISTS meta (
  key   TEXT PRIMARY KEY,
  value TEXT
);
"""


def load_config() -> dict:
    """读取本地配置；优先 config.json，缺失时回退 config.example.json。"""
    local = os.path.join(ROOT, "config.json")
    example = os.path.join(ROOT, "config.example.json")
    path = local if os.path.exists(local) else example
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _ensure_columns(conn: sqlite3.Connection):
    """老库补列：新增列在已存在的表上用 ALTER TABLE 兜底。"""
    for table, col in [("fonts", "dirty"), ("materials", "dirty"), ("materials", "styles")]:
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
        if col not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
    conn.commit()


def get_db() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _ensure_columns(conn)
    return conn


def jdump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def jload(text, default):
    if not text:
        return default
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return default
