# Omni_Re_Formatter · 转换契约（条款卡 v1）

> 用途：这是 ORF 的**判定层清单**。每条规则都能指到 H1–H5 之一、指到代码位置、指到测试证据。
> Agent 改动前先读这张卡：**凡不在这五类里的「判定」，都不该留在代码里**（应进 skill 或交 agent）。

## H 分类（全局口径）

| 代号 | 含义 | 判据 |
|:--|:--|:--|
| H1 | 不可逆闸 | 放过去就回不来了（覆盖原文件、对外发布、删除） |
| H2 | 数据契约 | 产物/接口的形状与语义，错下游就崩 |
| H3 | 幂等去重 | 重复执行不产生第二份副作用 |
| H4 | 安全边界 | 路径穿越、凭据、越权 |
| H5 | 成本配额 | 计费、限流、额度 |

## 规则

### R1 产物存在才算成功（H2）

- **条款**：转换器返回成功前，输出文件必须真实存在；不存在 ⇒ `success=False` + `OUTPUT_MISSING` + **用户给的目标路径**（不是 staged 临时名）。
- **为什么**：`pandoc` 退出码 0 不保证写盘；历史上 `exit 0 + "Created <path>"` 但文件不存在（#122）。
- **代码**：`src/orf/commands/apply_md.py`（staged 产物存在性判断在 `result.success` 判断**之前**）。
- **测试**：`tests/test_apply_md_false_success.py`（改前红）、`tests/test_integration.py`。
- **不许做**：把「文件没生成」与「文件坏了」合并成同一文案 —— 二者必须给不同 code。

### R2 产物结构合法（H2）

- **条款**：`docx/pptx/xlsx/pdf/epub/odt/icml/rtf/html/csv/eml/srt/xml/ipynb/json/msg` 在返回成功前必须通过 `artifact_validator` 的确定性校验：
  - OOXML/ODF/EPUB：合法 ZIP + `testzip()` 无坏成员 + 标志成员（`word/document.xml` / `ppt/presentation.xml` / `xl/workbook.xml` / ZIP `mimetype` 成员）
  - PDF：`%PDF-` 头；HTML：可解析且非空；CSV：可解析出 ≥1 行；SRT：含时间码
  - XML/ICML：`ElementTree` 解析通过；JSON/IPYNB：`json.loads` 通过（ipynb 还要有 `cells`）
- **为什么**：半截或损坏的产物被当成功交给下游，下游打开才发现坏（#123、#126）。
- **片段形态**：`icml` / `rtf` 在不加 `--standalone` 时是**片段**（ICML 从 `<ParagraphStyleRange>` 起、RTF 从 `{\pard` 起），没有 `<Document>` 根节点的 `{\rtf1` 头。校验必须按「标签/花括号是否配对」判截断，**不要按规格要求完整文档** —— 按规格写会把每一次真实转换都判成坏的。
- **代码**：`src/orf/converters/artifact_validator.py` + 各 `src/orf/channels/md2*.py`。
- **测试**：`tests/test_artifact_validator.py`。

### R3 失败必须非零退出 + 机器可读错误码（H2）

- **条款**：失败路径一律 `exit != 0`；`--json` 模式下 `{"success": false, "errors": [{"code", "message"}]}`，code 稳定可断言（`OUTPUT_MISSING` / `CONVERSION_ERROR` / `USAGE_ERROR` / …）。
- **rc 语义固定**：`2` = 用法/参数错（click 的既有退出码；`--json` 下仍给 JSON 信封，不许改成 1），`1` = 运行错。
- **为什么**：agent 靠退出码和 code 判定，不解析人话（#122 的根因是 exit 0 掩盖失败）。
- **代码**：`src/orf/cli.py`（`_OrfGroup.main` 参数层：`USAGE_ERROR`）、`src/orf/commands/apply_md.py`、`src/orf/commands/apply_xliff.py`（`click.ClickException` 与 `SystemExit(1)` 两条路径）。
- **测试**：`tests/test_apply_md_false_success.py::TestApplyMdNoArtifact`、`tests/test_apply_md_false_success.py::test_json_mode_keeps_converter_error_code`、`tests/test_error_handler.py::test_json_usage_error_missing_input`、`tests/test_error_handler.py::test_json_usage_error_bad_choice`。

### R4 原子发布，不留半截（H3）

- **条款**：先写 staged（`.result.<hash>.<ext>`），校验通过后才 `publish()` 到目标路径；任何失败路径必须 `discard(staged)`。
- **为什么**：失败时留下半截文件，下次运行会把旧的当成本次产物（幂等被破坏）。
- **代码**：`src/orf/converters/atomic.py`（`temp_sibling_path` / `publish` / `discard`）。
- **测试**：`tests/test_rule_contract_atomicity.py::test_failed_conversion_leaves_no_partial_artifact`。

### R5 只有合格产物才进缓存（H3）

- **条款**：`_write_cache()` 只能在 `publish()` 成功之后调用；缓存键必须包含影响产物的全部输入（输入内容 + 目标格式 + manifest + 模板 + images.json）。
- **为什么**：缓存一旦被坏产物污染，后续所有命中都是坏的，而且看起来很快（"cache hit"）。
- **代码**：`src/orf/cli.py`（`_cache_key_apply_md`、`_write_cache`）、`src/orf/commands/apply_md.py`。
- **测试**：`tests/test_rule_contract_atomicity.py::test_failed_conversion_writes_no_cache_entry`、`tests/test_rule_contract_atomicity.py::test_successful_conversion_is_cached`。

### R6 staged 路径不外泄（H2）

- **条款**：任何面向用户/RPC 的错误信息里不得出现 `.result.<hash>`；只出现用户给的目标路径。
- **为什么**：临时文件名让用户无法定位，也让 agent 无法据此重试。
- **代码**：`src/orf/commands/apply_md.py`（`_first_error_text` + `staged_output` 替换）、`src/orf/commands/apply_xliff.py`。
- **测试**：`tests/test_apply_md_false_success.py::test_converter_reason_survives_and_staged_path_never_leaks`。

## 已删除 / 明确不做

| 项 | 结论 | 依据 |
|:--|:--|:--|
| 渲染层视觉校验（排版、字体、分页） | 不在 ORF，交 Open Design | 判据：错下游不会崩，属审美 |
| 目标格式白名单 | 不做 | 格式支持由 pandoc 能力决定，硬编码白名单会挡住 pandoc 升级 |
| 溢出「自动修复」（`OverflowCorrector` 把译文按词数截断加 `...`，标记 `llm_shorten_placeholder`） | 已删除 | 判据：溢出是事实、改写是语义决策。截断产出的是"看起来修好了"的残句，比不修更坏；且全仓无调用方。回归证据：`tests/test_overflow_corrector.py::TestOverflowCorrector::test_correct_document_reports_unresolved_issues`（超限元素原样返回、不产生 fixed 记录）与 `::test_correct_document_multiple_issues`（多条溢出全部作为未解决返回）|

## 与 Agent 的分工

- **agent 该做的**：选格式、写 Markdown、决定模板、解释用户意图。
- **代码该做的（本卡）**：产物存不存在、结构对不对、失败怎么报、缓存能不能信。
