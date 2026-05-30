"""大语言模型翻译器。

默认使用 DeepSeek V4 Flash（OpenAI 兼容 API）。
可扩展支持其他 LLM 提供商，通过 config.json 的 llm_translation.providers 配置。

设计理念：
  - 大块翻译（比 DeepL 更大的 chunk），保持段落上下文连贯
  - 每个 chunk 带翻译上下文提示，跨 chunk 术语一致性
  - 学术翻译专用 prompt，强调准确性和学术语气
"""

import json
import logging
import time
from pathlib import Path
from typing import Optional

import requests

from translators.base import Translator

log = logging.getLogger(__name__)


# ---------- 默认配置 ----------

_llm_config = {
    "default_provider": "deepseek",
    "providers": {
        "deepseek": {
            "api_key": "",
            "base_url": "https://api.deepseek.com",
            "model": "deepseek-chat",
            "max_chunk_size": 50000,
            "temperature": 0.3,
            "top_p": 0.9,
        },
    },
    "target_lang": "中文",
    "source_lang": "",
}


def load_config(config: dict):
    """从 pipeline config 加载 LLM 翻译配置。"""
    llm = config.get("llm_translation", {})
    # 覆盖 default_provider
    if "default_provider" in llm:
        _llm_config["default_provider"] = llm["default_provider"]
    # 覆盖 target/source
    for key in ("target_lang", "source_lang"):
        if key in llm:
            _llm_config[key] = llm[key]
    # 合并 providers
    providers = llm.get("providers", {})
    for provider_id, pcfg in providers.items():
        if provider_id not in _llm_config["providers"]:
            _llm_config["providers"][provider_id] = {}
        _llm_config["providers"][provider_id].update(pcfg)


# ============================================================
#  默认翻译 prompt
# ============================================================

DEFAULT_SYSTEM_PROMPT = """你是一位专业译者，精通英文到中文的新闻政论翻译。请严格遵循以下四维准则（来自知名译者Terry的翻译教学材料）：

## 四维翻译准则

### 1. 表达精准 — 在具体语境中选最精准的译法
- 同一个英文词在不同语境中可能有不同译法，按上下文选择最贴切的
- 专业术语、人名、地名、数字、日期必须精确
- 例： "old guard" 在政论语境中译为"政坛老手"而非"卫兵"
- 例： "trustworthiness and dependability" 译为"可信赖性和稳定性"而非"可信度和可靠性"

### 2. 表达生动 — 使用富有感染力的中文表达
- 善用成语、四字格、有画面感的表达，准确传达原文情绪
- 例： "playing hardball" → "硬怼"（比"耍狠"更精准生动）
- 例： "earning its share of limelight" → "博眼球也不遑多让"
- 例： "in the vicinity of its hegemony" → "近在咫尺的其霸权区域内"
- 例： "live in reasonable abundance" → "享有合理的富足生活"

### 3. 可读性 — 调整语序使中文通顺
- 英文长从句、同位语需调整语序，适当分句
- 英文俗语不直译，找中文相应表达替代
- 例： "The gloves are indeed off" → "无法再温良恭俭让了"（而非"情况确实不可逆转了"）
- 例： "spitting in Beijing's face" → "对北京方面的公然挑衅"（而非"在北京的脸上吐痰"）
- 例： 长句重组："At a time when...but Biden has to press ahead because he has no choice" → "在……但拜登因别无选择只能硬推之际"

### 4. 逻辑性 — 把握并体现语句间的逻辑关系
- 即使原文没有明确连接词，也要把隐含逻辑在译文中体现出来
- 善用"则是"、"使得"、"却"等词来强化逻辑
- 例： "(forever, in the case of Twitter)" → "（推特则是永远关闭）" — 加入"则是"强调其典型性
- 例： "This change of fortunes is drastic and Britain is losing its cool" → "命运改变之剧烈，使得英国无法冷静以对" — 用"使得"体现因果

## 格式要求
- 段落之间保留空行分隔
- 引文/引号内容保留原文引号格式，翻译其中文字
- 数字、年份、百分比等保留原格式
- 人名首次出现时提供中文译名+（英文原名），后续只需中文译名
- 不要添加原文没有的解释性内容
- 同一术语在全文中保持译法一致

请翻译以下英文原文为中文。"""


# ============================================================
#  LLM Translator
# ============================================================

class LLMTranslator(Translator):
    """大语言模型翻译器（OpenAI 兼容 API）。"""

    id = "llm"

    def __init__(self, provider: str = "", **overrides):
        """
        参数：
            provider: 提供商名称（如 "deepseek"），默认使用配置中的 default_provider
            **overrides: 临时覆盖配置
        """
        self.cfg = dict(_llm_config)
        # 合并 overrides（高层级覆写）
        if provider:
            self.cfg["default_provider"] = provider
        # provider-specific overrides
        prov_overrides = {k: v for k, v in overrides.items() if k not in ("target_lang", "source_lang")}
        if prov_overrides:
            prov = self.cfg["default_provider"]
            if prov not in self.cfg["providers"]:
                self.cfg["providers"][prov] = {}
            self.cfg["providers"][prov].update(prov_overrides)
        for key in ("target_lang", "source_lang"):
            if key in overrides:
                self.cfg[key] = overrides[key]

        self._translated_dir: Optional[Path] = None

    # ---- 公有接口 ----

    @property
    def name(self) -> str:
        prov = self.cfg["default_provider"]
        model = self.cfg["providers"].get(prov, {}).get("model", "?")
        return f"LLM ({prov}/{model} → {self.cfg['target_lang']})"

    def set_output_dir(self, d: Path):
        self._translated_dir = d

    def translate(self, filepath: Path,
                  target_lang: str = "",
                  source_lang: str = "",
                  custom_prompt: str = "") -> Optional[Path]:
        """翻译文件。

        参数：
            filepath: 清洗后的文本文件
            target_lang: 覆盖目标语言描述（如 "中文"、"日语"）
            source_lang: 覆盖源语言描述（留空 = 原文语言）
            custom_prompt: 替换默认系统 prompt
        """
        target = target_lang or self.cfg["target_lang"]
        source = source_lang or self.cfg["source_lang"]
        system_prompt = custom_prompt or DEFAULT_SYSTEM_PROMPT

        # 构建源语言描述
        source_desc = f"原文{source} " if source else ""

        text = filepath.read_text(encoding="utf-8")
        log.info(f"[LLM翻译] 翻译: {filepath.name} ({len(text)} chars → {target})")

        prov = self.cfg["default_provider"]
        pcfg = self.cfg["providers"].get(prov, {})
        max_chunk = pcfg.get("max_chunk_size", 50000)
        model = pcfg.get("model", "deepseek-chat")
        temperature = pcfg.get("temperature", 0.3)
        top_p = pcfg.get("top_p", 0.9)

        chunks = _llm_split_into_chunks(text, max_chunk)
        log.info(f"[LLM翻译] 拆分为 {len(chunks)} 块（{model}）")

        # 获取 API 端点
        api_key = pcfg.get("api_key", "")
        base_url = pcfg.get("base_url", "https://api.deepseek.com")
        url = f"{base_url.rstrip('/')}/v1/chat/completions"

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        translated_parts = []
        # 缓存已翻译的术语，用于跨 chunk 术语一致性提示
        translation_context = ""

        for i, chunk in enumerate(chunks):
            chunk_prompt = self._build_chunk_prompt(
                system_prompt, chunk, i, len(chunks),
                target, source_desc, translation_context
            )

            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": chunk_prompt},
                ],
                "temperature": temperature,
                "top_p": top_p,
                "max_tokens": self._estimate_max_tokens(chunk),
            }

            for attempt in range(3):
                try:
                    resp = requests.post(url, json=payload, headers=headers, timeout=300)
                    resp.raise_for_status()
                    data = resp.json()
                    translated = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                    if not translated:
                        raise ValueError("返回内容为空")

                    translated_parts.append(translated)
                    log.info(f"  块 {i+1}/{len(chunks)} ✅ ({len(chunk)}→{len(translated)} chars)")

                    # 从翻译结果中提取术语用于下一块
                    translation_context = self._extract_terms(translated)
                    break

                except Exception as e:
                    log.warning(f"  块 {i+1}/{len(chunks)} 第{attempt+1}次失败: {e}")
                    if attempt < 2:
                        wait = 2 ** (attempt + 1)
                        log.info(f"  等待 {wait}s 后重试...")
                        time.sleep(wait)
                    else:
                        log.error(f"  块 {i+1}/{len(chunks)} 翻译失败，保存原文占位")
                        translated_parts.append(f"\n\n[原文块 {i+1} 翻译失败，原文保留]\n\n{chunk}\n\n")
                        break

        result = "\n\n".join(translated_parts)
        out_path = self._output_path(filepath, target)
        out_path.write_text(result, encoding="utf-8")
        log.info(f"[LLM翻译] 翻译完成: {out_path} ({len(result)} chars)")
        return out_path

    # ---- 内部方法 ----

    def _output_path(self, filepath: Path, target_lang: str) -> Path:
        """生成输出文件路径。"""
        lang = (target_lang or self.cfg["target_lang"] or "zh").lower().replace(" ", "_")
        stem = filepath.stem
        out_name = f"{stem}_{lang}_llm.txt"
        if self._translated_dir:
            return self._translated_dir / out_name
        return filepath.parent / out_name

    def _build_chunk_prompt(self, system_prompt: str, chunk: str,
                            chunk_index: int, total_chunks: int,
                            target_lang: str, source_desc: str,
                            prev_context: str) -> str:
        """构建当前块的翻译 prompt（含上下文）。"""
        parts = [system_prompt]
        parts.append(f"\n\n## 当前翻译任务信息\n")
        parts.append(f"- 目标语言: {target_lang}")
        parts.append(f"- {source_desc}翻译进度: 第 {chunk_index + 1}/{total_chunks} 块")
        if chunk_index > 0:
            parts.append(f"- 注意：这是连续翻译的第 {chunk_index + 1} 块，请保持与已译部分的风格和术语一致")
        if prev_context:
            parts.append(f"\n## 已译部分中出现的关键术语（请保持译法一致）\n{prev_context}")
        parts.append(f"\n## 待翻译原文（块 {chunk_index + 1}/{total_chunks}）\n\n{chunk}")
        return "\n".join(parts)

    def _extract_terms(self, translated_text: str) -> str:
        """从已翻译文本中提取术语供下一块参考。
        简单提取策略：取最后 500 字符中的人名/术语线索。
        """
        # 简洁实现：取最后 300 字符
        tail = translated_text[-300:] if len(translated_text) > 300 else translated_text
        return f"[前一块末尾上下文]\n{tail}"

    def _estimate_max_tokens(self, chunk: str) -> int:
        """估算输出所需 token 数（中文字符 ≈ 1 token）。"""
        return min(int(len(chunk) * 1.3) + 1024, 65536)


# ============================================================
#  段落分块（保留段落完整性）
# ============================================================

def _llm_split_into_chunks(text: str, max_chars: int = 50000) -> list:
    """按段落拆分文本，每块不超过 max_chars 字符。

    与 DeepL 的分块函数同名但策略略有不同：
    - max_chars 更大（默认 50000 vs 100000）
    - 更适合 LLM 的上下文窗口
    """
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

    # 如果一段文字本身超过 max_chars（极少见），强制拆分
    final_chunks = []
    for ch in chunks:
        if len(ch) > max_chars:
            # 按行拆分
            lines = ch.split("\n")
            sub = []
            sub_len = 0
            for line in lines:
                line_len = len(line) + 1
                if sub_len + line_len > max_chars and sub:
                    final_chunks.append("\n".join(sub))
                    sub = []
                    sub_len = 0
                sub.append(line)
                sub_len += line_len
            if sub:
                final_chunks.append("\n".join(sub))
        else:
            final_chunks.append(ch)

    return final_chunks
