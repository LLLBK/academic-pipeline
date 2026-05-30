#!/usr/bin/env python3
"""
学术工作流自动化 Pipeline
功能：下载 → 转换 → 清洗 → AI分析
配置读取 config.json（与脚本同目录）
"""

import argparse
import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# 模块化翻译器
from translators import get, list_available
from translators.deepl import load_config as load_deepl_config
from translators.llm import load_config as load_llm_config

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

# ========== 加载配置 ==========
_SCRIPT_DIR = Path(__file__).parent
_config_path = _SCRIPT_DIR / "config.json"
if _config_path.exists():
    with open(_config_path) as _f:
        _cfg = json.load(_f)
else:
    _cfg = {}

# 路径
BASE_DIR = Path(_cfg.get("paths", {}).get("base_dir", str(_SCRIPT_DIR)))
DOWNLOAD_DIR = Path(_cfg.get("paths", {}).get("download_dir", str(BASE_DIR / "downloads")))
CONVERTED_DIR = Path(_cfg.get("paths", {}).get("converted_dir", str(BASE_DIR / "converted")))
CLEANED_DIR = Path(_cfg.get("paths", {}).get("cleaned_dir", str(BASE_DIR / "cleaned")))
TRANSLATED_DIR = Path(_cfg.get("paths", {}).get("translated_dir", str(BASE_DIR / "translated")))

# API 凭证
ANNAS_SECRET = _cfg.get("annas", {}).get("secret", "")
ANNAS_BASE = _cfg.get("annas", {}).get("base_url", "https://annas-archive.org")
SCHUB_DOMAIN = _cfg.get("scihub", {}).get("domain", "https://scihub2024.vercel.app")
DATALAB_API_KEY = _cfg.get("datalab", {}).get("api_key", "")
DATALAB_CONVERT_URL = _cfg.get("datalab", {}).get("convert_url", "https://www.datalab.to/api/v1/convert")
GEMINI_API_KEY = _cfg.get("gemini", {}).get("api_key", "")
GEMINI_MODEL = _cfg.get("gemini", {}).get("model", "models/gemini-2.5-pro-preview-03-25")
DEEPSEEK_API_KEY = _cfg.get("deepseek", {}).get("api_key", "") or os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = _cfg.get("deepseek", {}).get("base_url", "") or os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = _cfg.get("deepseek", {}).get("model", "deepseek-chat")
DEEPL_API_KEY = _cfg.get("deepl", {}).get("api_key", "")
DEEPL_BASE_URL = _cfg.get("deepl", {}).get("base_url", "https://api.deepl.com")
DEEPL_TARGET_LANG = _cfg.get("deepl", {}).get("target_lang", "ZH")
DEEPL_SOURCE_LANG = _cfg.get("deepl", {}).get("source_lang", "")
DEEPL_FORMALITY = _cfg.get("deepl", {}).get("formality", "default")
DEEPL_MAX_CHUNK = _cfg.get("deepl", {}).get("max_chunk_size", 100000)

# ---- 将配置注入模块化翻译器 ----
load_deepl_config(_cfg)
load_llm_config(_cfg)


def _ensure_dirs():
    """懒创建目录（避免 import 时扫描 Downloads 目录）。"""
    for d in [DOWNLOAD_DIR, CONVERTED_DIR, CLEANED_DIR, TRANSLATED_DIR]:
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass


# ============================================================
#  下载模块
# ============================================================

def download_from_scihub(doi: str) -> Path | None:
    """从 Sci-Hub 下载论文 PDF。"""
    _ensure_dirs()
    log.info(f"Sci-Hub 下载: {doi}")
    filename = doi.replace("/", "_") + ".pdf"
    filepath = DOWNLOAD_DIR / filename
    if filepath.exists():
        log.info(f"文件已存在: {filepath}")
        return filepath

    url = f"{SCHUB_DOMAIN}/{doi}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        resp = requests.get(url, headers=headers, timeout=30)
        resp.raise_for_status()

        if resp.headers.get("Content-Type", "").startswith("application/pdf"):
            filepath.write_bytes(resp.content)
            log.info(f"下载完成(直接PDF): {filepath}")
            return filepath

        soup = BeautifulSoup(resp.text, "html.parser")
        pdf_url = None

        for iframe in soup.find_all("iframe", id="pdf"):
            src = iframe.get("src", "")
            if src:
                pdf_url = src if src.startswith("http") else f"{SCHUB_DOMAIN}{src}"
                break

        if not pdf_url:
            for embed in soup.find_all("embed", type="application/pdf"):
                src = embed.get("src", "")
                if src:
                    pdf_url = src if src.startswith("http") else f"{SCHUB_DOMAIN}{src}"
                    break

        if not pdf_url:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if ".pdf" in href.lower():
                    pdf_url = href if href.startswith("http") else f"{SCHUB_DOMAIN}{href}"
                    break

        if pdf_url:
            pdf_resp = requests.get(pdf_url, headers=headers, timeout=60)
            pdf_resp.raise_for_status()
            filepath.write_bytes(pdf_resp.content)
            log.info(f"下载完成: {filepath} ({len(pdf_resp.content)} bytes)")
            return filepath

        log.warning("未找到 PDF 链接，保存 HTML")
        html_path = filepath.with_suffix(".html")
        html_path.write_text(resp.text)
        return None

    except Exception as e:
        log.error(f"Sci-Hub 下载失败: {e}")
        raise


def download_from_annas(query: str, filetype: str = "pdf") -> Path | None:
    """在 Annas Archive 搜索并下载。"""
    _ensure_dirs()
    log.info(f"Annas Archive 搜索: {query}")
    search_url = f"{ANNAS_BASE}/search?q={urllib.parse.quote(query)}&content={filetype}&ext={filetype}"
    headers = {
        "User-Agent": "Mozilla/5.0 ... Chrome/120.0.0.0 Safari/537.36",
        "Cookie": f"annas_secret={ANNAS_SECRET}",
    }

    try:
        resp = requests.get(search_url, headers=headers, timeout=30)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")

        results = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "/md5/" in href:
                title = a.get_text(strip=True)
                if title:
                    results.append((title, href))

        if not results:
            debug_path = DOWNLOAD_DIR / f"annas_search_{query[:20]}.html"
            debug_path.write_text(resp.text)
            log.warning(f"无搜索结果，保存至: {debug_path}")
            return None

        title, link = results[0]
        full_url = ANNAS_BASE + link if link.startswith("/") else link
        log.info(f"最佳匹配: {title} — {full_url}")

        return _annas_get_download(full_url, headers, query, filetype)

    except Exception as e:
        log.error(f"Annas 搜索失败: {e}")
        raise


def _annas_get_download(detail_url: str, headers: dict, query: str, filetype: str) -> Path | None:
    """从详情页获取下载。"""
    resp = requests.get(detail_url, headers=headers, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    for a in soup.find_all("a", href=True):
        href = a["href"]
        if any(k in href for k in ["/download/", "/get/", ".torrent", "/torrent/", "slow_download"]):
            dl_url = href if href.startswith("http") else ANNAS_BASE + href
            log.info(f"尝试下载: {dl_url}")
            try:
                dl = requests.get(dl_url, headers=headers, timeout=120, stream=True)
                dl.raise_for_status()
                fname = _infer_filename(dl, query, filetype)
                fp = DOWNLOAD_DIR / fname
                with open(fp, "wb") as f:
                    for chunk in dl.iter_content(8192):
                        f.write(chunk)
                log.info(f"下载完成: {fp}")
                return fp
            except Exception as e:
                log.warning(f"下载失败: {e}")
                continue

    log.warning("无可用下载链接")
    debug_path = DOWNLOAD_DIR / f"annas_detail_{query[:20]}.html"
    debug_path.write_text(resp.text)
    return None


def _infer_filename(response, query: str, filetype: str) -> str:
    cd = response.headers.get("Content-Disposition", "")
    if "filename=" in cd:
        fname = cd.split("filename=")[-1].strip("\"'")
        if fname:
            return fname
    safe = re.sub(r'[^\w\s-]', '', query).strip().replace(' ', '_')[:80]
    return f"{safe}.{filetype}"


# ============================================================
#  格式转换
# ============================================================

def detect_file_type(filepath: Path) -> str:
    return filepath.suffix.lower().lstrip(".")


def convert_via_chandra(filepath: Path) -> Path | None:
    """Datalab.to API → Markdown。"""
    _ensure_dirs()
    log.info(f"Chandra OCR: {filepath.name}")
    output_path = CONVERTED_DIR / filepath.with_suffix(".md").name
    headers = {"X-API-Key": DATALAB_API_KEY}

    with open(filepath, "rb") as f:
        files = {"file": (filepath.name, f, "application/pdf")}
        data = {
            "output_format": "markdown",
            "mode": "accurate",
            "disable_image_extraction": "true",
            "additional_config": json.dumps({
                "keep_pageheader_in_output": False,
                "keep_pagefooter_in_output": False,
            }),
        }
        resp = requests.post(DATALAB_CONVERT_URL, headers=headers, files=files, data=data, timeout=300)
    resp.raise_for_status()
    result = resp.json()

    request_id = result.get("request_id")
    check_url = result.get("request_check_url")

    if check_url:
        return _poll_chandra(check_url, headers, output_path)

    md = result.get("markdown", "")
    if md:
        output_path.write_text(md, encoding="utf-8")
        log.info(f"Chandra 完成(同步): {output_path}")
        return output_path
    return None


def _poll_chandra(check_url: str, headers: dict, output_path: Path) -> Path | None:
    for i in range(60):
        time.sleep(min(2 ** (i // 10), 15))
        resp = requests.get(check_url, headers=headers, timeout=30)
        data = resp.json()
        status = data.get("status")
        if status == "complete":
            md = data.get("markdown", "")
            if md:
                output_path.write_text(md, encoding="utf-8")
                return output_path
            return None
        elif status == "error":
            log.error(f"Chandra 错误: {data.get('error')}")
            return None
        log.info(f"处理中... ({i+1}/60)")
    return None


def convert_via_marker(filepath: Path) -> Path | None:
    """marker-pdf 转换文本PDF → Markdown。"""
    _ensure_dirs()
    log.info(f"marker-pdf: {filepath.name}")
    output_path = CONVERTED_DIR / filepath.with_suffix(".md").name

    try:
        from marker.converters.pdf import PdfConverter
        from marker.models import create_model_dict
        from marker.output import text_from_rendered

        converter = PdfConverter(artifact_dict=create_model_dict())
        rendered = converter(str(filepath))
        text, _, _ = text_from_rendered(rendered)
        if text.strip():
            output_path.write_text(text, encoding="utf-8")
            return output_path
        return None
    except ImportError:
        log.warning("marker-pdf 不可用，用 pdftotext 兜底")
        return _fallback_pdftotext(filepath)


def _fallback_pdftotext(filepath: Path) -> Path | None:
    output_path = CONVERTED_DIR / filepath.with_suffix(".txt").name
    txt_path = filepath.with_suffix(".txt")
    r = subprocess.run(["pdftotext", "-layout", str(filepath), str(txt_path)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        return None
    txt_path.rename(output_path)
    return output_path


def convert_epub_to_md(filepath: Path) -> Path | None:
    """pandoc 转换 EPUB → Markdown。"""
    _ensure_dirs()
    log.info(f"pandoc EPUB: {filepath.name}")
    output_path = CONVERTED_DIR / filepath.with_suffix(".md").name

    # pypandoc
    try:
        import pypandoc
        text = pypandoc.convert_file(str(filepath), "markdown", extra_args=["--wrap=none"])
        output_path.write_text(text, encoding="utf-8")
        return output_path
    except Exception:
        pass

    # 命令行 pandoc
    try:
        r = subprocess.run(["pandoc", str(filepath), "-t", "markdown", "--wrap=none", "-o", str(output_path)],
                           capture_output=True, text=True, timeout=120)
        if r.returncode == 0:
            return output_path
    except FileNotFoundError:
        pass

    return _fallback_epub2txt(filepath)


def _fallback_epub2txt(filepath: Path) -> Path | None:
    try:
        import ebooklib
        from ebooklib import epub
        book = epub.read_epub(str(filepath))
        texts = []
        for item in book.get_items():
            if item.get_type() == ebooklib.ITEM_DOCUMENT:
                s = BeautifulSoup(item.get_content(), "html.parser")
                texts.append(s.get_text(separator="\n", strip=True))
        out = CONVERTED_DIR / filepath.with_suffix(".txt").name
        out.write_text("\n\n".join(texts), encoding="utf-8")
        return out
    except ImportError:
        return None


def is_scanned_pdf(filepath: Path) -> bool:
    """判断 PDF 是否扫描版（无文本层）。"""
    try:
        import pdfplumber
        with pdfplumber.open(str(filepath)) as pdf:
            pages = pdf.pages
            total = min(len(pages), 5)
            if total == 0:
                return True
            text_pages = sum(
                1 for p in pages[:total]
                if len((p.extract_text() or "").strip()) > 50
            )
        return text_pages < total * 0.5
    except ImportError:
        return False


def convert_to_markdown(filepath: Path) -> Path | None:
    """自动检测文件类型并转换。"""
    ftype = detect_file_type(filepath)
    log.info(f"文件类型: {ftype} — {filepath.name}")

    if ftype == "epub":
        return convert_epub_to_md(filepath)
    if ftype == "pdf":
        if is_scanned_pdf(filepath):
            log.info("→ 扫描版 → Chandra OCR")
            return convert_via_chandra(filepath)
        else:
            log.info("→ 文本版 → marker-pdf")
            return convert_via_marker(filepath)
    log.warning(f"不支持的类型: {ftype}")
    return None


# ============================================================
#  清洗模块
# ============================================================

def clean_markdown(filepath: Path) -> Path | None:
    """清洗：删脚注 → 去重标题 → 合并断段落，并另存为 TXT 版。"""
    _ensure_dirs()
    log.info(f"清洗: {filepath.name}")
    text = filepath.read_text(encoding="utf-8")
    if not text:
        return None

    orig = len(text)
    text = _remove_footnotes(text)
    text = _dedup_chapter_titles(text)
    text = _merge_split_paragraphs(text)
    log.info(f"清洗: {orig} → {len(text)} chars")

    md_out = CLEANED_DIR / filepath.name
    md_out.write_text(text, encoding="utf-8")

    # 同时输出 TXT 版：去掉 Markdown 标记
    txt_out = CLEANED_DIR / filepath.with_suffix(".txt").name
    plain = _strip_markdown(text)
    txt_out.write_text(plain, encoding="utf-8")
    log.info(f"TXT 另存: {txt_out} ({len(plain)} chars)")

    return md_out


def _remove_footnotes(text: str) -> str:
    """删除脚注及周围空行，确保段落连贯。

    脚注格式:
      ...正文。<sup>N</sup>
      \n                                    ← 脚注前空行（删掉）
      <sup>1</sup> 脚注内容
      <sup>2</sup> 更多脚注
      \n                                    ← 脚注后空行（删掉）
      继续正文...

    处理：
    - 删掉所有以 <sup> 开头的行
    - 删掉脚注块紧前面的空行
    - 删掉脚注块紧后面的空行
    - 删掉行内 <sup> 标记
    - 最后折叠多余空行
    """
    lines = text.split("\n")

    # ---- 第1轮：标记要删除的行 ----
    # 先标记 <sup> 行
    sup_indices = set()
    for i, line in enumerate(lines):
        if re.match(r'^\s*<sup>', line):
            sup_indices.add(i)

    # 如果没有 <sup> 行，直接过
    if not sup_indices:
        # 但还是要处理行内 <sup>
        return _strip_inline_sup(text)

    # 找到所有连续的 <sup> 块，删除前后的空行
    sup_ranges = []   # (start, end) 闭区间
    sorted_idx = sorted(sup_indices)
    cur_start = sorted_idx[0]
    cur_end = sorted_idx[0]
    for idx in sorted_idx[1:]:
        if idx == cur_end + 1:
            cur_end = idx
        else:
            sup_ranges.append((cur_start, cur_end))
            cur_start = idx
            cur_end = idx
    sup_ranges.append((cur_start, cur_end))

    # 对每个 <sup> 块，标记前后的空行
    for start, end in sup_ranges:
        sup_indices.add(start)  # 确保包含
        sup_indices.add(end)
        # 前面的空行（往前找到第一个非空行，之间的空行都删）
        i = start - 1
        while i >= 0 and lines[i].strip() == '':
            sup_indices.add(i)
            i -= 1
        # 后面的空行（往后找到第一个非空行，之间的空行都删）
        i = end + 1
        while i < len(lines) and lines[i].strip() == '':
            sup_indices.add(i)
            i += 1

    # ---- 第2轮：重建文本 ----
    cleaned = []
    for i, line in enumerate(lines):
        if i in sup_indices:
            continue
        # 处理行内 <sup>
        if '<sup>' in line:
            s = re.sub(r'<sup>\s*\d+\s*</sup>', '', line)
            s = re.sub(r'<sup>[^<]*', '', s)
            s = re.sub(r'</sup>', '', s)
            s = s.strip()
            if s:
                cleaned.append(s)
        else:
            cleaned.append(line)

    # ---- 第3轮：折叠多余空行（确保没有 2+ 连续空行） ----
    result_lines = []
    blank_count = 0
    for line in cleaned:
        if line.strip() == '':
            blank_count += 1
            if blank_count <= 1:
                result_lines.append(line)
        else:
            blank_count = 0
            result_lines.append(line)

    return "\n".join(result_lines)


def _strip_inline_sup(text: str) -> str:
    """仅删行内 <sup>，不处理脚注行（兜底函数）。"""
    lines = text.split("\n")
    out = []
    for line in lines:
        if '<sup>' in line:
            s = re.sub(r'<sup>\s*\d+\s*</sup>', '', line)
            s = re.sub(r'<sup>[^<]*', '', s)
            s = re.sub(r'</sup>', '', s)
            s = s.strip()
            if s:
                out.append(s)
        else:
            out.append(line)
    return "\n".join(out)


def _dedup_chapter_titles(text: str) -> str:
    """删除重复章节标题（可能非连续）。"""
    lines = text.split("\n")
    seen = set()
    out = []
    for line in lines:
        s = line.strip()
        if s.startswith("#"):
            if s in seen:
                continue
            seen.add(s)
        out.append(line)
    return "\n".join(out)


def _strip_markdown(text: str) -> str:
    """去掉 Markdown 标记，保留纯文本段落结构。"""
    # 图片 ![alt](url) → 删除整行
    text = re.sub(r'!\[.*?\]\(.*?\)', '', text)
    # 链接 [text](url) → text
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    # 标题标记 #
    text = re.sub(r'^#+\s*', '', text, flags=re.MULTILINE)
    # 标题末尾的 ---（如 "Sir Robert Walpole ---"）
    text = re.sub(r'\s+---+', '', text)
    # 粗体/斜体 ** * __ _
    text = re.sub(r'\*{1,3}|_{1,3}', '', text)
    # 行内代码/代码块标记
    text = re.sub(r'`{1,3}', '', text)
    # 引用标记 >
    text = re.sub(r'^>\s*', '', text, flags=re.MULTILINE)
    # 水平线 --- → 空行
    text = re.sub(r'^---+$', '', text, flags=re.MULTILINE)
    # 行尾两个空格（markdown 换行符）→ 空格
    text = re.sub(r'  \n', '\n', text)
    # 内联 HTML
    text = re.sub(r'<[^>]+>', '', text)
    # 折叠多余空行
    lines = text.split('\n')
    out = []
    blank = False
    for line in lines:
        s = line.strip()
        if not s:
            if not blank:
                out.append('')
                blank = True
        else:
            out.append(s)
            blank = False
    return '\n'.join(out)


def _merge_split_paragraphs(text: str) -> str:
    """合并被分页打断的段落。

    若某段第一个非空字符是小写字母，合并到上一段末尾（加空格）。
    常见于 PDF 分页导致的段落断裂。
    """
    paragraphs = text.split("\n\n")
    merged = [paragraphs[0]]
    for para in paragraphs[1:]:
        stripped = para.lstrip()
        if stripped and stripped[0].islower():
            # 合并到上一段，加空格
            merged[-1] = merged[-1] + " " + stripped
        else:
            merged.append(para)
    return "\n\n".join(merged)


# ============================================================
#  AI 分析 (DeepSeek)
# ============================================================

def analyze_with_deepseek(filepath: Path, mode: str = "summarize", custom_prompt: str = "") -> str:
    """用 DeepSeek 分析清洗后的文件（OpenAI 兼容 API）。"""
    text = filepath.read_text(encoding="utf-8")
    max_chars = 700000
    if len(text) > max_chars:
        log.info(f"文本 {len(text)} chars，截取前 {max_chars}")
        text = text[:max_chars]

    prompts = {
        "summarize": (
            "You are an expert academic summarizer. "
            "You have been given the FULL TEXT of a book. "
            "Provide a VERY DETAILED, COMPREHENSIVE summary of the ENTIRE book:\n\n"
            "1. Main Thesis – what is the central argument?\n"
            "2. Methodology – what sources/methods does the author use?\n"
            "3. Key Arguments – break down each major argument with supporting evidence\n"
            "4. Chapter-by-Chapter Summary – summarize the content of each chapter\n"
            "5. Key Findings – what conclusions does the author reach?\n"
            "6. Significance – why does this work matter in its field?\n\n"
            "BE THOROUGH. Write a detailed multi-page summary (2000+ words).\n\n"
        ),
        "extract_facts": (
            "You are an expert historical fact extractor. "
            "Extract ALL real historical figures, events, dates, locations, and relationships from this FULL TEXT. "
            "Output as structured list with sections:\n"
            "- People: Name, Role, Key Dates, Significance\n"
            "- Events: Event, Date, Location, Key Figures, Outcome\n"
            "- Places: Location, Historical Significance\n"
            "- Timeline: chronological list of all major events\n"
            "Be exhaustive. Extract every verifiable historical fact.\n\n"
        ),
    }
    system_prompt = prompts.get(mode, custom_prompt + "\n\n" if custom_prompt else "")

    try:
        import requests
        url = f"{DEEPSEEK_BASE_URL}/v1/chat/completions"
        payload = {
            "model": DEEPSEEK_MODEL,
            "messages": [
                {"role": "system", "content": "You are a helpful academic assistant."},
                {"role": "user", "content": system_prompt + text}
            ],
            "max_tokens": 65536,
            "temperature": 0.3
        }
        headers = {
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json"
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=300)
        resp.raise_for_status()
        data = resp.json()
        result = data.get('choices', [{}])[0].get('message', {}).get('content', '')

        rp = CLEANED_DIR / f"{filepath.stem}_analysis_{mode}.md"
        rp.write_text(result, encoding="utf-8")
        log.info(f"分析完成: {rp} ({len(result)} chars)")
        return result
    except ImportError:
        log.error("请安装: pip install requests")
        return ""
    except Exception as e:
        log.error(f"DeepSeek 错误: {e}")
        raise


# ============================================================
#  CLI
# ============================================================

def cmd_download(args):
    _ensure_dirs()
    if args.source == "annas":
        p = download_from_annas(args.query, getattr(args, 'filetype', 'pdf'))
    elif args.source == "scihub":
        p = download_from_scihub(args.doi)
    else:
        return
    print(f"{'✅' if p else '⚠️'} 下载结果: {p}")


def cmd_convert(args):
    fp = Path(args.file)
    if not fp.exists():
        print(f"文件不存在: {fp}")
        return
    r = convert_to_markdown(fp)
    print(f"{'✅' if r else '⚠️'} 转换结果: {r}")


def cmd_clean(args):
    fp = Path(args.file)
    if not fp.exists():
        print(f"文件不存在: {fp}")
        return
    r = clean_markdown(fp)
    print(f"{'✅' if r else '⚠️'} 清洗结果: {r}")


def cmd_analyze(args):
    fp = Path(args.file)
    if not fp.exists():
        print(f"文件不存在: {fp}")
        return
    r = analyze_with_deepseek(fp, args.mode, args.prompt)
    if r:
        print(f"✅ 分析完成 ({len(r)} chars)")


def cmd_translate(args):
    """翻译：路由到选中的翻译引擎。"""
    fp = Path(args.file)
    if not fp.exists():
        print(f"文件不存在: {fp}")
        return

    # 构建翻译器实例
    try:
        translator_cls = get(args.backend)
    except KeyError as e:
        print(f"❌ {e}")
        print(f"   可用翻译器: {', '.join(list_available())}")
        return

    translator = translator_cls()
    translator.set_output_dir(TRANSLATED_DIR)

    kwargs = {}
    if args.target_lang:
        kwargs["target_lang"] = args.target_lang
    if args.source_lang:
        kwargs["source_lang"] = args.source_lang
    if args.custom_prompt:
        kwargs["custom_prompt"] = args.custom_prompt

    r = translator.translate(fp, **kwargs)
    if r:
        print(f"✅ 翻译完成: {r} (引擎: {translator.name})")
    else:
        print("⚠️ 翻译失败")


def cmd_full(args):
    """完整流程。"""
    _ensure_dirs()
    log.info("=== 完整流程 ===")

    # 1. 获取文件
    if args.source and args.source.startswith("annas:"):
        q = args.source.split(":", 1)[1]
        fp = download_from_annas(q, args.filetype)
    elif args.source and args.source.startswith("scihub:"):
        d = args.source.split(":", 1)[1]
        fp = download_from_scihub(d)
    elif args.source:
        fp = Path(args.source)
        if not fp.exists():
            log.error(f"文件不存在: {fp}")
            return
    else:
        log.error("未指定来源")
        return

    if not fp or not fp.exists():
        return

    # 2. 转换
    log.info("步骤 2/4: 转换")
    md = convert_to_markdown(fp)
    if not md or not md.exists():
        return

    # 3. 清洗
    log.info("步骤 3/4: 清洗")
    cl = clean_markdown(md)
    if not cl or not cl.exists():
        return

    # 4. 分析
    if args.analyze_mode:
        log.info(f"步骤 4/4: AI分析 ({args.analyze_mode})")
        r = analyze_with_deepseek(cl, args.analyze_mode, args.custom_prompt)
        print(f"\n✅ 完成！\n📁 下载: {fp}\n📄 转换: {md}\n✨ 清洗: {cl}")
        if r:
            print(f"📝 分析: {CLEANED_DIR / f'{cl.stem}_analysis_{args.analyze_mode}.md'}")
    else:
        print(f"\n✅ 完成！(跳过分析)\n📁 下载: {fp}\n📄 转换: {md}\n✨ 清洗: {cl}")


def main():
    parser = argparse.ArgumentParser(description="学术工作流 Pipeline")
    sp = parser.add_subparsers(dest="cmd")

    # download
    dl = sp.add_parser("download")
    dls = dl.add_subparsers(dest="source")
    aa = dls.add_parser("annas")
    aa.add_argument("query")
    aa.add_argument("--filetype", default="pdf", choices=["pdf", "epub"])
    sh = dls.add_parser("scihub")
    sh.add_argument("doi")

    # convert
    cv = sp.add_parser("convert")
    cv.add_argument("file")
    cl = sp.add_parser("clean")
    cl.add_argument("file")

    # analyze
    an = sp.add_parser("analyze")
    an.add_argument("file")
    an.add_argument("--mode", default="summarize", choices=["summarize", "extract_facts", "custom"])
    an.add_argument("--prompt", default="")

    # translate
    tr = sp.add_parser("translate", help="全文翻译（可选后端: deepl / llm / 其他）")
    tr.add_argument("file", help="清洗后的文件路径")
    tr.add_argument("--backend", default="deepl", choices=["deepl", "llm"],
                    help="翻译引擎: deepl (DeepL API) / llm (大语言模型)")
    tr.add_argument("--target-lang", default="", help="目标语言 (DeepL: ZH/EN 等; LLM: '中文'/'日语' 等)")
    tr.add_argument("--source-lang", default="", help="源语言，留空=自动检测")
    tr.add_argument("--custom-prompt", default="",
                    help="自定义 system prompt（仅 LLM 后端有效）")

    # full
    fp = sp.add_parser("full")
    fp.add_argument("source", nargs="?", help="annas:书名 / scihub:DOI / 文件路径")
    fp.add_argument("--filetype", default="pdf", choices=["pdf", "epub"])
    fp.add_argument("--analyze-mode", choices=["summarize", "extract_facts", "custom"])
    fp.add_argument("--custom-prompt", default="")

    args = parser.parse_args()
    if not args.cmd:
        parser.print_help()
        return

    {"download": cmd_download, "convert": cmd_convert, "clean": cmd_clean,
     "analyze": cmd_analyze, "translate": cmd_translate, "full": cmd_full}[args.cmd](args)


if __name__ == "__main__":
    main()
