# -*- coding: utf-8 -*-
"""飞书多维表格读取封装：通过本机 lark-cli 拉取全量记录、按需下载附件到本地缓存。

说明：
- 仅在迁移 / 看图打标签 / 语种检测时调用；本机需保持豆包会话登录态（lark-cli 用用户身份）。
- 附件二进制不批量入库；download_attachment 按需落到 assets/cache，返回本地路径。
"""
import json
import os
import subprocess
import time

from .db import load_config

CFG = load_config()
BASE_TOKEN = CFG["base_token"]
TABLES = CFG["tables"]
LARK_CLI = CFG["lark_cli"]


def _run(args: list[str]) -> dict:
    """调用 lark-cli 并解析 JSON 信封。"""
    cmd = [LARK_CLI, "base"] + args
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError(f"lark-cli 调用失败: {proc.stderr[:400]}")
    if not proc.stdout.strip():
        raise RuntimeError("lark-cli 无输出")
    return json.loads(proc.stdout)


def list_records(table_key: str) -> list[dict]:
    """全量拉取一张表，返回 [{record_id, 字段名: 值}, ...]，自动分页。"""
    table_id = TABLES[table_key]
    rows: list[dict] = []
    offset = 0
    page = 200
    while True:
        env = _run([
            "+record-list",
            "--base-token", BASE_TOKEN,
            "--table-id", table_id,
            "--as", "user",
            "--format", "json",
            "--limit", str(page),
            "--offset", str(offset),
        ])
        data = env["data"]
        fields = data["fields"]
        body = data["data"]
        ids = data.get("record_id_list") or []
        for i, row in enumerate(body):
            rec = {"record_id": ids[i] if i < len(ids) else None}
            for j, name in enumerate(fields):
                rec[name] = row[j] if j < len(row) else None
            rows.append(rec)
        if not data.get("has_more") or len(body) < page:
            break
        offset += len(body)
    return rows


def batch_update(table_key: str, update_records: dict):
    """批量更新记录。update_records: {record_id: {字段名: CellValue}}。"""
    _run([
        "+record-batch-update",
        "--base-token", BASE_TOKEN,
        "--table-id", TABLES[table_key],
        "--as", "user",
        "--json", json.dumps({"update_records": update_records}, ensure_ascii=False),
    ])


def download_attachment(record_id: str, file_token: str, name: str,
                        table_key: str, cache_dir: str) -> str:
    """下载单个附件到缓存目录，返回本地绝对路径；已存在则复用。"""
    table_id = TABLES[table_key]
    out_dir = os.path.join(cache_dir, table_key, record_id)
    os.makedirs(out_dir, exist_ok=True)
    local = os.path.join(out_dir, name)
    if not os.path.exists(local):
        last_err = None
        for attempt in range(3):  # 瞬时 token 过期 / 接口解析错误重试
            try:
                _run([
                    "+record-download-attachment",
                    "--base-token", BASE_TOKEN,
                    "--table-id", table_id,
                    "--record-id", record_id,
                    "--file-token", file_token,
                    "--output", out_dir,
                    "--as", "user",
                ])
                break
            except Exception as e:
                last_err = e
                if attempt < 2:
                    time.sleep(1 + attempt)
                else:
                    raise
    return local
