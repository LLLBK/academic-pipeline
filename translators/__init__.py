"""翻译器模块 - 模块化的翻译引擎。

用法：
    from translators import get, list_available

    # 列出可用翻译器
    print(list_available())          # ['deepl', 'llm']

    # 按名称获取翻译器
    tr = get("llm")()
    result = tr.translate(filepath)
"""

from translators.base import Translator, register, get, list_available

# 加载内置翻译器（触发注册）
from translators import deepl    # noqa: F401
from translators import llm      # noqa: F401
