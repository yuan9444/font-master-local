# -*- coding: utf-8 -*-
"""火山方舟豆包视觉模型 Provider（OpenAI 兼容接口，标准库 urllib 实现）。"""
import base64
import json
import os
import re
import time
import urllib.request
import urllib.error
from io import BytesIO

from PIL import Image

from ..db import load_config
from .base import VisionProvider

MAX_SIDE = 1024          # 送模型前图片长边上限
JPEG_QUALITY = 85
MAX_ATTEMPTS = 2         # 超时/网络失败重试次数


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
        """读图，压缩到长边上限并转 JPEG，返回 base64 data URL，降低上传体积与 token。"""
        img = Image.open(image_path)
        img = img.convert("RGB")
        long = max(img.size)
        if long > MAX_SIDE:
            ratio = MAX_SIDE / long
            img = img.resize(
                (round(img.size[0] * ratio), round(img.size[1] * ratio)),
                Image.LANCZOS,
            )
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=JPEG_QUALITY)
        b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
        return f"data:image/jpeg;base64,{b64}"

    @staticmethod
    def _parse_result(text: str) -> dict:
        """解析模型返回，返回 {"elements": [...], "styles": [...]}；兼容纯数组旧格式。"""
        if not text:
            return {"elements": [], "styles": []}
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
                elements = [str(x).strip() for x in data.get("elements", []) if str(x).strip()]
                styles = [str(x).strip() for x in data.get("styles", []) if str(x).strip()]
                return {"elements": elements, "styles": styles}
            except json.JSONDecodeError:
                pass
        m = re.search(r"\[.*?\]", text, re.S)
        if m:
            try:
                return {"elements": [str(x).strip() for x in json.loads(m.group(0)) if str(x).strip()], "styles": []}
            except json.JSONDecodeError:
                return {"elements": [], "styles": []}
        return {"elements": [], "styles": []}

    @staticmethod
    def _parse_tags(text: str) -> list[str]:
        """解析模型返回的单组标签列表；兼容 {"tags":[...]} 与纯数组。"""
        if not text:
            return []
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                data = json.loads(m.group(0))
                for key in ("tags", "styles", "elements"):
                    if isinstance(data.get(key), list):
                        return [str(x).strip() for x in data[key] if str(x).strip()]
            except json.JSONDecodeError:
                pass
        m = re.search(r"\[.*?\]", text, re.S)
        if m:
            try:
                return [str(x).strip() for x in json.loads(m.group(0)) if str(x).strip()]
            except json.JSONDecodeError:
                pass
        return []

    def recognize_font(self, image_path: str, candidates: list[str]) -> list[str]:
        """看字体样张截图，返回字形骨架 / 风格气质标签。"""
        if not os.path.exists(image_path):
            raise FileNotFoundError(image_path)
        cand = "、".join(candidates)
        prompt = (
            "你是字体风格标注助手。观察这张字体样张截图（通常上方是一行样张字符、下方是字符网格），"
            "判断字形骨架与风格气质，只能从候选里挑选，不要编造近义词，没有合适的就留空数组。\n"
            "可从字形结构（无衬线体/衬线体/圆体/手写体/书法体/笔刷体/像素体/卡通体等）与气质观感"
            "（可爱/优雅/复古/现代/清新/装饰/圆润等）两方面判断，挑最贴切的 1~4 个，宁缺毋滥。\n"
            f"候选：{cand}\n"
            '只输出一个 JSON 对象，格式 {"tags":[...]}，不要输出解释或其他内容。'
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

        last_err = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                with urllib.request.urlopen(req, timeout=150) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                content = payload["choices"][0]["message"]["content"]
                return self._parse_tags(content)
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
                last_err = e
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(2)
        raise last_err

    def recognize(self, image_path: str, element_candidates: list[str],
                  style_candidates: list[str]) -> dict:
        if not os.path.exists(image_path):
            raise FileNotFoundError(image_path)
        ele_cand = "、".join(element_candidates)
        sty_cand = "、".join(style_candidates)
        prompt = (
            "你是素材标签标注助手。观察这张图片，分两类打标签，都只能从候选里挑选，不要编造近义词，没有合适的就留空数组。\n"
            "1) elements 元素标签：画面里出现的具体物件、角色/动物、食物饮品、装饰物件，挑最贴切的 1~6 个。\n"
            "   优先标注最具体的品类：能识别出子类（如四叶草、樱花、玫瑰、兔子、草莓）时，就不要只打泛称（如花、动物、水果）。\n"
            "2) styles 风格标签：素材的题材场景、氛围情绪、画风表现，挑最贴切的 1~5 个，宁缺毋滥。\n"
            f"元素候选：{ele_cand}\n"
            f"风格候选：{sty_cand}\n"
            '只输出一个 JSON 对象，格式 {"elements":[...],"styles":[...]}，不要输出解释或其他内容。'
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

        last_err = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                with urllib.request.urlopen(req, timeout=150) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                content = payload["choices"][0]["message"]["content"]
                return self._parse_result(content)
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
                last_err = e
                if attempt < MAX_ATTEMPTS - 1:
                    time.sleep(2)
        raise last_err
