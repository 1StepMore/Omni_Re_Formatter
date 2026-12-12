# KNOWN_ISSUES — Omni_Re_Formatter

本文件只回答一个问题：**某个能力格子为什么不跑**。bug 走 issue，不写在这里。
每条都带**复发判据** —— 一旦条件成立，说明这条已过期，必须回来把它删掉。

> 来源：2026-12-10 的 201 格 CLI 矩阵（套件 `scripts/format_matrix_verifier.py` 产出），逐格读数归档在
> `dev-assets/portfolio/agent化整改/证据-矩阵-20261210-11/omni-matrix/cli-full-v2/matrix.json`。
> 本仓承接其中 **52 个设计边界格**。另外 3 个 ⛔ 是免费模型桥限流（环境态，见套件 `KNOWN_ISSUES.md`），不属于本仓。

## 总览

| 类别 | 格数 | 一句话原因 |
|:--|--:|:--|
| XLIFF 跨格式 | 31 | `xliff2*` 只支持同容器回注，容器不同就无处安放译文 |
| MD→SRT | 8 | 中间 MD 没有时间码，SRT 的最小单位（cue）不存在 |
| MD→JSON | 8 | 中间 MD 既无 ```json 围栏也无 `key=value` 行 |
| MD→CSV | 5 | 中间 MD 没有表格，CSV 没有列可切 |
| **合计** | **52** | |

## 逐格归属（52 行）

| # | 格（path:输入→输出） | 类别 | 套件规则位置 | 本仓归属（能力所在） | 复发判据 |
|--:|:--|:--|:--|:--|:--|
| 1 | `md:docx→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 2 | `md:docx→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 3 | `md:pptx→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 4 | `md:pptx→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 5 | `md:xlsx→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 6 | `md:xlsx→csv` | 设计边界 | `scripts/format_matrix_verifier.py:598` | `src/orf/channels/md2csv.py:38`（`_parse_table_rows`） | 中间 MD 里没有 GFM 表格（`|---|` 分隔行）；出现表格即转 pass。 |
| 7 | `md:xlsx→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 8 | `md:html→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 9 | `md:html→csv` | 设计边界 | `scripts/format_matrix_verifier.py:598` | `src/orf/channels/md2csv.py:38`（`_parse_table_rows`） | 中间 MD 里没有 GFM 表格（`|---|` 分隔行）；出现表格即转 pass。 |
| 10 | `md:html→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 11 | `md:epub→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 12 | `md:epub→csv` | 设计边界 | `scripts/format_matrix_verifier.py:598` | `src/orf/channels/md2csv.py:38`（`_parse_table_rows`） | 中间 MD 里没有 GFM 表格（`|---|` 分隔行）；出现表格即转 pass。 |
| 13 | `md:epub→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 14 | `md:pdf→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 15 | `md:pdf→csv` | 设计边界 | `scripts/format_matrix_verifier.py:598` | `src/orf/channels/md2csv.py:38`（`_parse_table_rows`） | 中间 MD 里没有 GFM 表格（`|---|` 分隔行）；出现表格即转 pass。 |
| 16 | `md:pdf→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 17 | `md:csv→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 18 | `md:csv→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 19 | `md:json→srt` | 设计边界 | `scripts/format_matrix_verifier.py:603` | `src/orf/channels/md2srt.py:18`（SRT_BLOCK_PATTERN） | 中间 MD 里没有 `HH:MM:SS,mmm --> HH:MM:SS,mmm` 时间码行；fixture 或 OPP 抽取一旦产出 cue 行，该格转 pass。 |
| 20 | `md:json→csv` | 设计边界 | `scripts/format_matrix_verifier.py:598` | `src/orf/channels/md2csv.py:38`（`_parse_table_rows`） | 中间 MD 里没有 GFM 表格（`|---|` 分隔行）；出现表格即转 pass。 |
| 21 | `md:xml→json` | 设计边界 | `scripts/format_matrix_verifier.py:604` | `src/orf/channels/md2json.py:20,26`（JSON_BLOCK_PATTERN / OPP_KV_PATTERN） | 中间 MD 里既无 ```json 围栏也无 `key: value`/`key=value` 行；出现任意一种即转 pass。 |
| 22 | `xliff:docx→pptx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2pptx.py:109`（PPTXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 23 | `xliff:docx→epub` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2epub.py:51`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 24 | `xliff:docx→html` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2html/__init__.py:98`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 25 | `xliff:docx→odt` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2odf.py`（同容器回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 26 | `xliff:docx→xlsx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2xlsx.py:71`（按 A1 单元格回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 27 | `xliff:pptx→docx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2docx/__init__.py:100`（DOCXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 28 | `xliff:pptx→epub` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2epub.py:51`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 29 | `xliff:pptx→html` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2html/__init__.py:98`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 30 | `xliff:pptx→odt` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2odf.py`（同容器回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 31 | `xliff:pptx→xlsx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2xlsx.py:71`（按 A1 单元格回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 32 | `xliff:xlsx→docx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2docx/__init__.py:100`（DOCXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 33 | `xliff:xlsx→pptx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2pptx.py:109`（PPTXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 34 | `xliff:xlsx→epub` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2epub.py:51`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 35 | `xliff:xlsx→html` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2html/__init__.py:98`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 36 | `xliff:xlsx→odt` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2odf.py`（同容器回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 37 | `xliff:html→docx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2docx/__init__.py:100`（DOCXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 38 | `xliff:html→pptx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2pptx.py:109`（PPTXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 39 | `xliff:html→epub` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2epub.py:51`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 40 | `xliff:html→odt` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2odf.py`（同容器回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 41 | `xliff:html→xlsx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2xlsx.py:71`（按 A1 单元格回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 42 | `xliff:epub→docx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2docx/__init__.py:100`（DOCXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 43 | `xliff:epub→pptx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2pptx.py:109`（PPTXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 44 | `xliff:epub→html` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2html/__init__.py:98`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 45 | `xliff:epub→odt` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2odf.py`（同容器回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 46 | `xliff:epub→xlsx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2xlsx.py:71`（按 A1 单元格回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 47 | `xliff:eml→docx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2docx/__init__.py:100`（DOCXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 48 | `xliff:eml→pptx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2pptx.py:109`（PPTXInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 49 | `xliff:eml→epub` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2epub.py:51`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 50 | `xliff:eml→html` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2html/__init__.py:98`（EPUBHTMLInlineApplier） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 51 | `xliff:eml→odt` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2odf.py`（同容器回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |
| 52 | `xliff:eml→xlsx` | 设计边界 | `scripts/format_matrix_verifier.py:418` | `src/orf/channels/xliff2xlsx.py:71`（按 A1 单元格回注） | 输入 skeleton 的容器与目标容器不同，`xliff2*` 只把译文回注进**同容器**骨架；某目标格式一旦具备跨容器重排（先转骨架再回注）能力，对应格必须转 pass。 |

## 这张表怎么才不会烂掉

矩阵是脚本跑的，**跳过数是可复算的**。复算方式（在 e2e-test-suite 仓）：

```bash
# 重跑矩阵（干净环境，会真跑转换；跳过格只判定不执行）
python3 scripts/format_matrix_verifier.py --python .venv/bin/python --out /tmp/matrix
# 读数
python3 -c "import json;d=json.load(open('/tmp/matrix/matrix.json'));print(d['skipped'])"
```

**规则：跳过数 < 52 ⇒ 本表必须同步删行。** 只增不减的表等于没有表。
