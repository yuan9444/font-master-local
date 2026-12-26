# -*- coding: utf-8 -*-
"""视觉模型 Provider 抽象：便于在豆包 / 通义 / GLM 等之间替换。"""
from abc import ABC, abstractmethod


class VisionProvider(ABC):
    """输入一张本地图片路径 + 候选标签词表，返回识别出的标签列表。"""

    @abstractmethod
    def recognize(self, image_path: str, candidates: list[str]) -> list[str]:
        """返回候选词表内（或模型认可）的标签列表；失败应抛出异常。"""
        raise NotImplementedError
