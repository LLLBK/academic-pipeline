"""DeepL 翻译器。从 pipeline.py 中提取并模块化。"""

import json
import logging
import time
from pathlib import Path
from typing import Optional

import requests

from translators.base import Translator

log = logging.getLogger(__name__)


# ---------- 默认配置（由 load_config 覆盖） ----------

_deepl_config = {
    "api_key": "",
    "base_url": "https://api.deepl.com",
    "target_lang": "ZH",
    "source_lang": "",
    "formality": "default",
    "max_chunk_size": 100000,
}


def load_config(config: dict):
    """从 pipeline config 加载 DeepL 配置。"""
    dl = config.get("deepl", {})
    _deepl_config.update({
        "api_key": dl.get("api_key", _deepl_config["api_key"]),
        "base_url": dl.get("base_url", _deepl_config["base_url"]),
        "target_lang": dl.get("target_lang", _deepl_config["target_lang"]),
        "source_lang": dl.get("source_lang", _deepl_config["source_lang"]),
        "formality": dl.get("formality", _deepl_config["formality"]),
        "max_chunk_size": dl.get("max_chunk_size", _deepl_config["max_chunk_size"]),
    })


# ============================================================
#  DeepL Translator
# ============================================================

class DeepLTranslator(Translator):
    """DeepL API 翻译器。"""

    id = "deepl"

    def __init__(self, **overrides):
        """
        参数：
            **overrides: 临时覆盖配置键（api_key, target_lang 等）
        """
        self.cfg = dict(_deepl_config)
        self.cfg.update(overrides)
        self._translated_dir: Optional[Path] = None

    # ---- 公有接口 ----

    @property
    def name(self) -> str:
        return f"DeepL ({self.cfg['target_lang']})"

    def set_output_dir(self, d: Path):
        self._translated_dir = d

    def translate(self, filepath: Path,
                  target_lang: str = "",
                  source_lang: str = "",
                  formality: str = "") -> Optional[Path]:
        """翻译文件。

        参数：
            filepath: 清洗后的文本文件
            target_lang: 覆盖目标语言
            source_lang: 覆盖源语言（留空 = 自动检测）
            formality: 覆盖正式度
        """
        if not self.cfg["api_key"]:
            log.error("DeepL API key 未配置，请在 config.json 中设置 deepl.api_key")
            return None

        target = target_lang or self.cfg["target_lang"]
        source = source_lang or self.cfg["source_lang"]
        formality_val = formality or self.cfg["formality"]
        max_chunk = self.cfg["max_chunk_size"]

        text = filepath.read_text(encoding="utf-8")
        log.info(f"[DeepL] 翻译: {filepath.name} ({len(text)} chars → {target})")

        chunks = _split_into_chunks(text, max_chunk)
        log.info(f"[DeepL] 拆分为 {len(chunks)} 块")

        base = self.cfg["base_url"].rstrip("/")
        url = f"{base}/v2/translate"
        headers = {
            "Authorization": f"DeepL-Auth-Key {self.cfg['api_key']}",
            "Content-Type": "application/json",
        }

        translated_parts = []
        for i, chunk in enumerate(chunks):
            payload = {"text": [chunk], "target_lang": target}
            if source:
                payload["source_lang"] = source.upper()
            if formality_val and formality_val != "default":
                payload["formality"] = formality_val

            for attempt in range(3):
                try:
                    resp = requests.post(url, json=payload, headers=headers, timeout=120)
                    resp.raise_for_status()
                    data = resp.json()
                    translated = data.get("translations", [{}])[0].get("text", "")
                    translated_parts.append(translated)
                    log.info(f"  块 {i+1}/{len(chunks)} ✅ ({len(chunk)}→{len(translated)} chars)")
                    break
                except Exception as e:
                    log.warning(f"  块 {i+1}/{len(chunks)} 第{attempt+1}次失败: {e}")
                    if attempt < 2:
                        time.sleep(2 ** attempt)
                    else:
                        log.error(f"  块 {i+1}/{len(chunks)} 翻译失败，跳过")
                        translated_parts.append(f"[翻译失败: 块 {i+1}]")
                        break

        result = "\n\n".join(translated_parts)
        out_path = self._output_path(filepath, target)
        out_path.write_text(result, encoding="utf-8")
        log.info(f"[DeepL] 翻译完成: {out_path} ({len(result)} chars)")
        return out_path

    # ---- 内部方法 ----

    def _output_path(self, filepath: Path, target_lang: str) -> Path:
        lang_suffix = target_lang.lower()
        stem = filepath.stem
        out_name = f"{stem}_{lang_suffix}.txt"
        if self._translated_dir:
            return self._translated_dir / out_name
        return filepath.parent / out_name


# ============================================================
#  工具函数（外部也可用）
# ============================================================

def _split_into_chunks(text: str, max_chars: int = 100000) -> list:
    """按段落拆分文本，每块不超过 max_chars 字符。"""
    paragraphs = text.split("\n\n")
    chunks = []
    current = []
    current_len = 0
    for para in paragraphs:
        para_len = len(para) + 2  # +2 for \n\n
        if current_len + para_len > max_chars and current:
            chunks.append("\n\n".join(current))
            current = []
            current_len = 0
        current.append(para)
        current_len += para_len
    if current:
        chunks.append("\n\n".join(current))
    return chunks
