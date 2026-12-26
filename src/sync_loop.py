# -*- coding: utf-8 -*-
"""定时半自动同步闭环：拉取飞书新数据 → 语种检测 → 素材看图打标 → 本地改动回写飞书。

单次模式：python -m src.sync_loop --once      供计划任务 / 定时调用，跑一次退出
常驻模式：python -m src.sync_loop            按 config.sync_interval 分钟循环
"""
import argparse
import json
import os
import time
from datetime import datetime

from . import migrate, lang_detect, sync_push
from .db import load_config, ROOT
from .tagger.material_tagger import tag_materials
from .tagger.font_tagger import tag_fonts

LOG_PATH = os.path.join(ROOT, "data", "sync.log")


def log(line: str):
    """同时输出到 stdout 并追加写入 data/sync.log。"""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    text = f"[{stamp}] {line}"
    print(text, flush=True)
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass


def sync_once() -> dict:
    """执行一轮完整增量闭环，单步失败不中断其他步骤。"""
    result = {}
    cfg = load_config()
    batch = cfg.get("tag_batch", 30)
    result["migrate"] = migrate.migrate_all()
    result["lang"] = lang_detect.detect_pending()
    try:
        result["tag"] = tag_materials(limit=batch)
    except Exception as e:  # 未配置 Key / 模型异常不阻断闭环
        result["tag"] = {"error": str(e)[:200]}
    try:
        result["font_tag"] = tag_fonts(limit=batch)
    except Exception as e:
        result["font_tag"] = {"error": str(e)[:200]}
    result["push"] = sync_push.push_all()
    return result


def run_loop(interval_min: float):
    while True:
        try:
            log(json.dumps(sync_once(), ensure_ascii=False))
        except Exception as e:
            log(f"[sync] 轮次失败: {e}")
        time.sleep(interval_min * 60)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--once", action="store_true", help="只跑一轮后退出")
    p.add_argument("--interval", type=float, default=None, help="循环间隔（分钟），默认读配置")
    args = p.parse_args()
    if args.once:
        log(json.dumps(sync_once(), ensure_ascii=False, indent=2))
    else:
        cfg = load_config()
        interval = args.interval or cfg.get("sync_interval", 15)
        log(f"[sync] 常驻启动，间隔 {interval} 分钟")
        run_loop(interval)
