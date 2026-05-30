# 学术工作流自动化 Pipeline

一个完整的学术电子书/论文处理流水线：注解素材搜寻 → 下载 → 格式转换 → Markdown清洗 → AI分析 → 翻译 → 撰注。

## 文件位置

- Pipeline 脚本: `pipeline.py`
- 配置文件: `config.json`
- 下载目录: `downloads/`
- 转换目录: `converted/`
- 清洗目录: `cleaned/`
- 翻译目录: `translated/`

## 注解素材搜寻（Phase 0）

翻译历史类书籍（如 Toynbee 的《Industrial Revolution》）时，原文涉及的历史概念当代读者难以感同身受。需要在每章后面附注解，用**真实的历史事件/故事**来帮助读者体会。此阶段在下载之前执行。

### 适用场景
- 已翻译完（或正在翻译）某一历史章节
- 原文中有一个抽象的历史概念需要具象化
- 需要找人、事、物层面的真实故事来注解

### 执行步骤
1. 阅读原文，确定需要注解的概念点
2. 根据概念点确定搜索方向（如 "中世纪行会的宗教与社会生活"）
3. 通过 Wikipedia 的 Further reading/References 寻找权威参考书目
4. 按叙事丰富度评估候选书（优先有原始档案/真实人物/具体事件的著作）
5. 呈现4-5本候选书的作者/出版社/年份/理由给用户批准
6. 用户选定后进入下载→转换→清洗→提取故事流程

## 使用方式

### 完整流程一键跑

```bash
# 从 Annas Archive 搜索下载并全流程处理
python3 pipeline.py full "annas:书名" --analyze-mode summarize

# 从 Sci-Hub 下载并全流程处理
python3 pipeline.py full "scihub:10.1038/xxx" --analyze-mode summarize

# 处理已有的文件
python3 pipeline.py full /path/to/file.pdf --analyze-mode summarize

# 历史书提取史实
python3 pipeline.py full "annas:历史书名" --analyze-mode extract_facts
```

### 选书核心规则（优先级从高到低）

1. **标题精确匹配 → 唯一 → 下载**: 如果精确匹配标题的结果只有一个，直接下载
2. **多个结果 → 优先选 EPUB**: EPUB 本质是 HTML 打包，无需 OCR，`pandoc` 转 Markdown 效果最好
3. **无 EPUB → 选最小 PDF**: 小尺寸 PDF（通常 < 10MB）通常是文本版 PDF，有文本层无需 OCR
4. **全部大 PDF → 选适中的先下**
5. **必须验证格式**: 下载后用 `pdfinfo` 检查是否 2-up 坏格式（宽 > 高则不可用）

| 来源 | 质量 | 说明 |
|------|------|------|
| **ia** (Internet Archive) | ⭐⭐⭐ 好 | 通常 1:1 正常格式，有文本层 |
| **zlib** (Z-Library) | ⭐⭐⭐ 好 | 多为 EPUB/MOBI |
| **nexusstc** | ⭐⭐⭐ 好 | 高质量扫描 |
| **lgli/lgrs** (Library Genesis) | ⭐⭐ 一般 | 常出现 2-up 横向格式 |
| **hathi** (HathiTrust) | ⭐⭐ 一般 | 多为 ZIP 格式 |

### 搜索技巧
- 用 `"引号包裹完整书名"` 做精确搜索，加作者名减少噪音
- 支持 `&filetype=epub` 或 `&filetype=pdf` URL 参数筛选
- 从搜索结果中提取 MD5: `curl | grep -o 'href="/md5/[a-f0-9]*"'`

### 分步执行

```bash
# 下载
python3 pipeline.py download annas "书名"              # Annas Archive
python3 pipeline.py download scihub "10.1038/xxx"      # Sci-Hub

# 转换（自动检测文件类型）
python3 pipeline.py convert file.pdf
python3 pipeline.py convert book.epub

# 清洗（去重标题 + 删脚注）
python3 pipeline.py clean file.md

# AI分析
python3 pipeline.py analyze file.md --mode summarize        # 全文总结
python3 pipeline.py analyze file.md --mode extract_facts     # 提取史实
python3 pipeline.py analyze file.md --mode custom --prompt "你的自定义要求"
```

## PDF 格式验证（重要）

转换前必须检查 PDF 页面尺寸，排除 2-up 坏格式:

```bash
pdfinfo 文件名.pdf | grep "Page size"
```

| 结果 | 含义 |
|------|------|
| **高 > 宽** (e.g. 436 x 738 pts) | ✅ 正常，每页 PDF = 一页书 |
| **宽 > 高** (e.g. 738 x 588 pts) | ❌ 2-up 坏格式，每页 PDF 有两面书页 |

2-up 格式会导致 OCR 文本混乱（左右两页文本混在一起），**必须换一个版本下载**。

### 实际案例
- ❌ **坏版**: "Sir Robert Walpole: The Making of a Statesman 1" (MD5: 302fc13c9dbcfc118eb1e677d4ec024f) — 21.4MB, 738x588 pts (横向/2-up), 209页 ≈ 418面, OCR混乱
- ✅ **好版**: "Sir Robert Walpole" from Internet Archive (MD5: 473db6b02187514bf8b58f6a24d08e97) — 16.5MB, 436x738 pts (纵向正常), 450页, 文本层完好

## 支持的文件类型

| 类型 | 转换工具 | 说明 |
|------|----------|------|
| 文本PDF | marker-pdf (推荐) / pdftotext (兜底) | marker-pdf 输出 `.md`，pdftotext 输出 `.txt`（无Markdown标记） |
| 扫描PDF | Chandra OCR API (datalab.to) | 含OCR轮询等待 |
| EPUB | pandoc / ebooklib (兜底) | 自动降级 |

> marker-pdf 首次运行会从 HuggingFace 下载约 2GB 的 ML 模型，缓存到 `~/Library/Caches/datalab/models/`。转换速度约 4-6 秒/页（209 页的书约需 15-20 分钟）。`pdftotext` 更快（数秒完成全本），但输出为纯文本无 Markdown 格式。

## 清洗功能

- **删脚注**: 段首 `<sup>` → 整段删除；段内 `<sup>` → 仅删标记
- **去重标题**: 自动识别并删除重复的 `#` 章节标题
- **自动 TXT 输出**: 清洗后自动去掉所有 Markdown 标记，另存为同名 `.txt` 到 `cleaned/` 目录

> **坑**: 不要对 pdftotext 原始输出的 `.txt` 文件运行 `clean` — 清洗函数针对 Markdown 结构设计，对原始 TXT 无效。正确做法：清洗对应的 `.md` 文件，TXT 版会自动从 MD 派生。

## AI 分析 (DeepSeek V4 Flash)

> ⚠️ 总结必须**非常详细**（至少 2000+ 字）。不要保守截断输出。

AI 分析使用 DeepSeek V4 Flash（OpenAI 兼容 API）。config.json 中 `deepseek` 段配置。

- `summarize`: 全文总结（主题、论点、方法、逐章摘要、发现、意义）
- `extract_facts`: 提取真人真事（人物、事件、年代、地点、关系）
- `custom`: 自定义提示语

### 关键参数
- 文本输入上限: 700K chars
- 输出 token 上限: 65536
- temperature: 0.3（适中确定性）
- API: 直接 REST（OpenAI 兼容格式 `https://api.deepseek.com/v1/chat/completions`）

### 性能
700K chars 输入 → ~69 秒输出。

## 翻译 — 模块化翻译引擎

翻译功能已独立为 `translators/` 模块，支持双引擎自由切换：

```bash
# DeepL 翻译（传统神经翻译）
python3 pipeline.py translate cleaned/xxx.txt --backend deepl

# LLM 翻译（默认 DeepSeek V4 Flash，学术定制 prompt）
python3 pipeline.py translate cleaned/xxx.txt --backend llm
```

### 架构
- `translators/base.py` — Translator 抽象基类 + 注册表
- `translators/deepl.py` — DeepLTranslator（API v2，段落分块，3次重试）
- `translators/llm.py` — LLMTranslator（OpenAI 兼容 API，50K chars/块，跨块术语一致性提示）

### 配置 (config.json)
```json
"llm_translation": {
    "default_provider": "deepseek",
    "target_lang": "中文",
    "providers": {
        "deepseek": {
            "api_key": "",
            "model": "deepseek-chat",
            "max_chunk_size": 50000,
            "temperature": 0.3
        }
    }
}
```

### 翻译原则（四维框架）

| 维度 | 要求 | 示例 |
|------|------|------|
| **表达精准** | 同一英文词在不同语境选最精确中文 | `old guard` → 政坛老手（非卫兵） |
| **表达生动** | 用四字词、成语、视觉化语言传达语气 | `playing hardball` → 硬怼中国 |
| **可读性** | 调整语序，拆分长句，替换英式表达 | `The gloves are indeed off` → 无法再温良恭俭让了 |
| **逻辑性** | 用「则是」「使得」「却」「便」显式表达因果 | `Britain is losing its cool` → 命运改变之剧烈，使得英国无法冷静以对 |

### 已知缺陷 (v0.2)
- 跨块术语一致性仅靠尾部 300 字符上下文，长书可能不够
- 无 glossary/术语库
- 翻译速度：约1.5-2分钟/块（50K chars/块），全本约需30分钟

## Phase 3: 从书中提取历史故事

### 核心原则：讲具体故事，不做抽象归纳

> ❌ 「Walpole 的明智政策是保护内阁」 — 这是解释
> ✅ 「书上说：'Walpole wished to skin the wound over rather than probe it.' 街上人群点起篝火。南海公司的董事们担心自己的性命。」 — 这是故事

### 3.1 先读全书结构

```bash
head -100 cleaned/book.txt          # 读开头（目录、导言）
tail -200 cleaned/book.txt          # 读末尾（结论、索引）
grep -n "^Chapter\|^PART\|INTRODUCTION\|CONCLUSION" cleaned/book.txt
```

### 3.2 关键词搜索定位故事密集段

| 关键词类型 | 示例 |
|-----------|------|
| 死亡/戏剧转折 | `dropped dead`, `struck down`, `fled`, `arrested` |
| 具体数字 | `£1,000`, `3 votes`, `17 November 1711` |
| 直接引语 | 书信、演讲、同时代人的记述 |
| 生动的物理描述 | `florid countenance`, `munching little red Norfolk apples` |
| 机制/权力 | 谁控制什么资源，恩庇如何运作，谁在圈子内 |

### 3.3 精读每个故事

找到匹配行后，必须回看完整的上下文段落（50-100行），确保理解前因后果，获取全部细节（人名、地名、年份、金额等）。

### 3.4 输出要求

每个故事必须包含：具体人物（真实姓名+身份）、具体地点、具体时间、具体数字、事件经过、原文引用、作者分析。

## 已知问题

- **Sci-Hub**: 被 Cloudflare/CAPTCHA 保护，域名经常变动。`sci-hub.ru` 可到达但触发CAPTCHA。下载含 HTML解析 兜底逻辑，但实际需要手动在浏览器下载。
- **Annas Archive**: 当前工作域名 `annas-archive.gl`（需JS渲染，支持密钥登录）。`.org` 被墙，`.li`/`.gs` 均已失效。
- **Annas Archive 下载流程**: 光有 `annas_secret` Cookie 不够，需在 `/account` 页面输入密钥到密码框登录后，fast_download 链接才有效。
- **搜索引擎封锁**: Google/DDG/Bing 均触发 CAPTCHA。替代: OpenLibrary API, Archive.org API。
- **TXT 文件来源（重要）**: `clean_markdown()` 对 MD 文件清洗后自动生成 TXT 版本。不要对 pdftotext 原始输出的 `.txt` 文件运行 `clean`。
- **`_strip_markdown()` 会移除图片和 HTML**: 从 MD→TXT 转换时，`![]()` 图片标记被删除，行内 HTML 被删除。如需保留，请直接使用 `.md` 文件。

## 错误排查

### Pipeline 加载失败
```
ModuleNotFoundError: No module named 'config'
```
修复: 改为从同目录 `config.json` 读取配置，消除 Python import path 依赖。

### is_scanned_pdf 变量作用域 Bug
注意 PyMuPDF/fitz 的参数名和 pdfplumber 的参数名不同。
