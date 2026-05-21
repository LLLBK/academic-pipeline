# Academic Pipeline — 学术工作流自动化工具

一条命令搞定：下载 → 格式转换 → 文本清洗 → AI 分析 → 全文翻译。

> ⚠️ 本仓库仅包含**代码与架构**。API 密钥、下载的书籍/论文及所有衍生内容均不纳入版本管理。使用前请复制 `config.example.json` 为 `config.json` 并填入你的密钥。

---

## 功能一览

| 阶段 | 说明 |
|------|------|
| **下载** | 从 Annas Archive / Sci-Hub 自动搜索下载 PDF / EPUB |
| **转换** | 自动检测扫描版/文本版 PDF，使用 Chandra OCR 或 marker-pdf 转为 Markdown |
| **清洗** | 删除 `<sup>` 脚注、去重章节标题、合并分页导致的断段落 |
| **分析** | 基于 DeepSeek 的全文总结与历史事实提取（OpenAI 兼容 API） |
| **翻译** | **模块化翻译引擎**，支持 DeepL API 或大语言模型（默认 DeepSeek V4 Flash），可自由切换或扩展 |

---

## 快速上手

### 1. 安装依赖

```bash
pip install requests beautifulsoup4 pdfplumber pypandoc

# 可选：文本版 PDF 高质量转换
pip install marker-pdf

# 可选：EPUB 兜底解析
pip install ebooklib
```

### 2. 配置密钥

```bash
cp config.example.json config.json
# 编辑 config.json，填入你的 API key
```

配置文件结构：

```json
{
  "annas":       { "secret": "你的 Annas Archive 会员密钥" },
  "datalab":     { "api_key": "Datalab.to OCR 密钥" },
  "deepseek":    { "api_key": "DeepSeek API 密钥" },
  "deepl":       { "api_key": "DeepL API 密钥（留空则无法使用 DeepL 翻译）" },
  "llm_translation": {
    "default_provider": "deepseek",
    "providers": {
      "deepseek": { "api_key": "LLM 翻译专用密钥" }
    }
  }
}
```

### 3. 运行

```bash
# 完整流程：下载 → 转换 → 清洗 → AI 分析
python pipeline.py full "annas:书名" --analyze-mode summarize

# 单独下载
python pipeline.py download annas "书名"

# 转换 PDF/EPUB 为 Markdown
python pipeline.py convert downloads/file.pdf

# 清洗（去脚注、去重标题、合并断段）
python pipeline.py clean converted/file.md

# 分析（总结 / 提取历史事实）
python pipeline.py analyze cleaned/file.md --mode summarize

# 翻译（二选一）
python pipeline.py translate cleaned/file.md --backend deepl   # DeepL 翻译
python pipeline.py translate cleaned/file.md --backend llm     # LLM 翻译（默认 DeepSeek）
```

---

## 翻译引擎设计

翻译功能被设计为独立模块 `translators/`，基于**抽象基类 + 注册表模式**，方便扩展。

### 已内置引擎

| 引擎 ID | 名称 | 说明 |
|---------|------|------|
| `deepl` | DeepLTranslator | 传统神经机器翻译，需要 DeepL API 付费密钥 |
| `llm`   | LLMTranslator | 大语言模型翻译，默认使用 DeepSeek V4 Flash |

### 添加新引擎

新建一个类，继承 `Translator`，设置 `id`，自动注册：

```python
from translators.base import Translator

class MyTranslator(Translator):
    id = "my-engine"

    def translate(self, filepath, **kwargs):
        # 实现翻译逻辑
        ...
```

然后在 `config.json` 的 `llm_translation.providers` 中配置即可。

### LLM 翻译特色

- 大块翻译（50K chars/块），保留段落上下文
- 跨 chunk 术语一致性上下文传递
- 学术翻译专用 system prompt，强调术语准确与语气严谨
- 可通过 `--custom-prompt` 自定义翻译风格

---

## 项目结构

```
.
├── pipeline.py              # CLI 入口 + 下载/转换/清洗/分析
├── config.example.json      # 配置模板（不含密钥）
├── README.zh.md             # 中文说明文档
├── translators/             # 模块化翻译引擎
│   ├── __init__.py          # 导出 & 自动注册
│   ├── base.py              # Translator 抽象基类 + 注册表
│   ├── deepl.py             # DeepL 翻译器
│   └── llm.py               # LLM 翻译器（DeepSeek 等）
│
├── downloads/    # ⛔ 忽略（原始下载，版权材料）
├── converted/    # ⛔ 忽略（格式转换结果）
├── cleaned/      # ⛔ 忽略（清洗后文本）
├── translated/   # ⛔ 忽略（翻译结果）
└── config.json   # ⛔ 忽略（含 API 密钥）
```

## 依赖环境

- Python ≥ 3.10
- macOS / Linux

---

*本项目由 [Hermes Agent](https://hermes-agent.nousresearch.com) 辅助开发。*
