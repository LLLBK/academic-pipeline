# Academic Pipeline

学术工作流自动化工具。从下载 → 格式转换 → 文本清洗 → AI 分析 → 翻译，一条命令走完。

> ⚠️ 本仓库只包含**代码和架构**。配置文件、API 密钥、下载的书籍/论文及所有衍生内容均不纳入版本管理。

## 功能

| 阶段 | 说明 |
|------|------|
| **下载** | 从 Annas Archive / Sci-Hub 自动搜索下载 PDF/EPUB |
| **转换** | 自动检测扫描版/文本版 PDF，用 Chandra OCR 或 marker-pdf 转 Markdown |
| **清洗** | 删除脚注、去重章节标题、合并分页断段落 |
| **分析** | DeepSeek 全文总结 / 历史事实提取（OpenAI 兼容 API） |
| **翻译** | **模块化翻译引擎**，支持 DeepL API 或 LLM（默认 DeepSeek V4 Flash），可自由切换或扩展 |

## 快速开始

```bash
# 1. 复制配置模板并填入你的 API key
cp config.example.json config.json
# 编辑 config.json

# 2. 完整流程：下载 → 转换 → 清洗 → 分析
python pipeline.py full "annas:some book title" --analyze-mode summarize

# 3. 仅翻译
python pipeline.py translate cleaned/file.txt --backend deepl
python pipeline.py translate cleaned/file.txt --backend llm
```

## 翻译引擎

翻译功能独立为 `translators/` 模块，基于 `Translator` 抽象基类 + 注册表模式：

- `deepl` — DeepL API（传统神经翻译，需付费 key）
- `llm` — 大语言模型翻译（默认 DeepSeek V4 Flash，学术 prompt 定制）

添加新引擎只需新建一个类并设置 `id`，自动注册。

## 项目结构

```
.
├── pipeline.py              # CLI 入口 + 下载/转换/清洗/分析
├── config.example.json       # 配置模板（不包含密钥）
├── translators/              # 模块化翻译引擎
│   ├── __init__.py
│   ├── base.py               # 抽象基类 + 注册表
│   ├── deepl.py              # DeepL 翻译器
│   └── llm.py                # LLM 翻译器（DeepSeek 等）
└── downloads/                # ⛔ 忽略（版权材料）
    converted/                # ⛔ 忽略（转写内容）
    cleaned/                  # ⛔ 忽略（清洗后内容）
    translated/               # ⛔ 忽略（翻译内容）
    config.json               # ⛔ 忽略（含密钥）
```

## 依赖

```bash
pip install requests beautifulsoup4 pdfplumber pypandoc
# 可选
pip install marker-pdf       # 文本版 PDF 转换
pip install ebooklib         # EPUB 兜底
```

Python 3.10+。
