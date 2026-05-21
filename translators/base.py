"""翻译器抽象基类。所有翻译引擎使用统一接口。"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional


class Translator(ABC):
    """翻译器基类。

    所有翻译引擎（DeepL、LLM、其他）实现此接口。
    注册方式：在子类中设置 class_id，或通过 register() 注册。
    """

    # 翻译器标识名（小写），子类覆写
    id: str = ""

    @abstractmethod
    def translate(self, filepath: Path, **kwargs) -> Optional[Path]:
        """翻译文件，返回输出路径或 None。

        参数：
            filepath: 源文件路径（清洗后的文本文件）
            **kwargs: 引擎特定参数

        返回：
            翻译结果文件路径，失败时返回 None
        """
        ...

    def __init_subclass__(cls, **kwargs):
        """自动注册子类。"""
        super().__init_subclass__(**kwargs)
        # 如果子类设置了 id（非空字符串），自动注册
        if cls.id:
            _registry[cls.id] = cls


# ---------- 注册表 ----------

_registry: dict[str, type[Translator]] = {}


def register(id: str, translator_cls: type[Translator]):
    """手动注册翻译器。"""
    _registry[id] = translator_cls


def get(id: str) -> type[Translator]:
    """按 id 获取翻译器类。"""
    if id not in _registry:
        available = ", ".join(sorted(_registry))
        raise KeyError(f"未知翻译器 '{id}'，可用：{available}")
    return _registry[id]


def list_available() -> list[str]:
    """列出所有已注册翻译器。"""
    return sorted(_registry)


# ---------- 公共工具函数 ----------

def ensure_dirs(base_dir: Path, translated_dir_name: str = "translated") -> Path:
    """确保输出目录存在。"""
    d = base_dir / translated_dir_name
    d.mkdir(parents=True, exist_ok=True)
    return d
