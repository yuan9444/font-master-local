# -*- coding: utf-8 -*-
"""火山方舟豆包视觉模型 Provider（OpenAI 兼容接口，标准库 urllib 实现）。"""
import base64
import json
import mimetypes
import os
import re
import urllib.request

from ..db import load_config
from .base import VisionProvider


class DoubaoVisionProvider(VisionProvider):
    def __init__(self):
        cfg = load_config()
        ark = cfg["ark"]
        self.api_key = ark["api_key"]
        self.endpoint = ark["endpoint"]
        self.model = ark["model"]
        self.max_tokens = ark.get("max_tokens", 300)
        if not self.api_key or self.api_key.startswith("在此填"):
            raise RuntimeError("未配置火山方舟 API Key：请在 config.json 的 ark.api_key 填写")

    @staticmethod
    def _data_url(image_path: str) -> str:
        mime, _ = mimetypes.guess_type(image_path)
        mime = mime or "image/jpeg"
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")
        return f"data:{mime};base64,{b64}"

    @staticmethod
    def _parse_tags(text: str) -> list[str]:
        if not text:
            return []
        m = re.search(r"\[.*?\]", text, re.S)
        if not m:
            return []
        try:
            data = json.loads(m.group(0))
            return [str(x).strip() for x in data if str(x).strip()]
        except json.JSONDecodeError:
            return []

    def recognize(self, image_path: str, candidates: list[str]) -> list[str]:
        if not os.path.exists(image_path):
            raise FileNotFoundError(image_path)
        cand = "、".join(candidates)
        prompt = (
            "你是素材标签标注助手。观察这张图片，从下面候选标签里挑选确实出现的元素标签，"
            "可多选，覆盖题材风格、场景、角色/动物、物件装饰、食物饮品；只选候选内有的，不要编造近义词。\n"
            f"候选标签：{cand}\n"
            "只输出一个 JSON 字符串数组，例如 [\"小猫\",\"蛋糕\"]，不要输出解释或其他内容。"
        )
        body = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "temperature": 0.1,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": self._data_url(image_path)}},
                ],
            }],
        }
        req = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        content = payload["choices"][0]["message"]["content"]
        return self._parse_tags(content)
