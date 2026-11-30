---
name: chinese-beamer-deck
description: Build Chinese (CJK) LaTeX Beamer presentation decks and verify them. Use when the user asks for a 幻灯片 / PPT / 汇报 / presentation in LaTeX Beamer, or when compiling ctexbeamer decks fails silently or content goes missing. Covers the xelatex toolchain, the frame-subtitle content-swallowing pitfall, and page-by-page verification with pdftotext / pdftocairo.
agent_created: true
---

# 中文 LaTeX Beamer 幻灯片

## 适用场景

- 用户要"用 LaTeX / beamer 做 PPT / 幻灯片 / 汇报"
- 中文学术汇报、课程汇报、答辩
- 已有 beamer 源码编译成功但**部分内容消失**、或需要验证排版

## 工具链确认

先检查环境，不要假设：

```bash
for c in xelatex pdflatex lualatex latexmk; do
  p=$(command -v $c 2>/dev/null); echo "${p:-MISSING} $c"
done
```

典型路径（Windows + TeX Live）：`/c/texlive/<year>/bin/windows/xelatex`

**中文必须用 xelatex + ctexbeamer**（pdflatex 处理中文会失败）：

```latex
\documentclass[aspectratio=169,11pt,fontset=windows]{ctexbeamer}
```

`fontset=windows` 使用系统自带宋体/黑体，无需额外安装字体。

## 致命陷阱：帧首花括号组会被当作副标题吞掉

**现象**：编译**零报错**、无 Overfull 警告，但整块内容（表格、列表）在 PDF 中完全不存在，只留下一片空白。

**原因**：`\begin{frame}{标题}` 之后若紧跟一个 `{...}` 花括号组，beamer 会把它解析为帧的**副标题**。
若自定义了 `\setbeamertemplate{frametitle}` 且模板中没有 `\insertframesubtitle`，副标题不会被绘制，内容就此静默消失。

**错误写法**：

```latex
\begin{frame}{数据来源}
{\scriptsize
\begin{tabularx}{\textwidth}{@{}p{2cm}X@{}}
...
\end{tabularx}}
\end{frame}
```

**正确写法**——改用裸写字号声明，并在其后显式复位：

```latex
\begin{frame}{数据来源}
\scriptsize
\begin{tabularx}{\textwidth}{@{}p{2cm}X@{}}
...
\end{tabularx}
\normalsize
\end{frame}
```

注意：花括号组出现在帧体**中部**是安全的；只有作为帧体**第一个记号**时才会被吞。
若模板渲染了 `\insertframesubtitle`，症状会变成"内容跑到标题下方"，同样需要修。

## 其它中文排版坑

- `①②③④⑤` 等带圈数字在 Latin 字体中缺失（`Missing character`），改用阿拉伯数字或中文数字
- 表格用 `tabularx` + `booktabs`，中文字号用 `\scriptsize`/`\footnotesize`，配 `\setlength{\tabcolsep}{4pt}`
- 帧内容过长会溢出页脚，压缩字号或精简文字；单帧 6 行以上的表格优先拆成两页

## 编译与验证（必做）

```bash
xelatex -interaction=nonstopmode slides.tex   # 跑两遍，页码/总页数才正确
```

**只看到 "Output written" 不代表内容完整**——必须逐页校验：

```bash
# 1) 逐页文本 + 行数，页码突降或某页行数异常少 = 内容丢失
pdftotext -layout slides.pdf all.txt
# 2) 目视检查排版（表格是否溢出、字体是否缺字）
pdftocairo -png -r 70 -f 1 -l 19 slides.pdf pg
# 3) 日志中检查 Overfull / Missing character
```

用 Python 逐页打印首行与行数，比肉眼翻 PDF 快得多：

```python
d = open('all.txt', encoding='utf8', errors='ignore').read().split('\f')
for i, p in enumerate(d, 1):
    ls = [x.strip() for x in p.splitlines() if x.strip()]
    print(i, '|', (ls[0][:40] if ls else 'EMPTY'), '| lines=', len(ls))
```

## 含讲稿备注的第二版 PDF

在 `slides.tex` 的导言区加条件开关，再用一个 wrapper 文件复用同一份内容，避免内容重复维护：

```latex
\usepackage{pgfpages}
\ifdefined\withnotes
  \setbeameroption{show notes}
  \pgfpagesuselayout{2 on 1}[a4paper,border shrink=5mm]
\else
  \setbeameroption{hide notes}
\fi
```

`slides-notes.tex`：

```latex
\def\withnotes{1}
\input{slides.tex}
```

帧内用 `\note{...}` 写讲稿。生成的是 2-on-1 的 A4 备注版，适合打印上台。

## 配色与视觉

- 用 `\definecolor` 定义主色 + 强调色，配 `\setbeamercolor{structure}{fg=主色}`
- 表格头、`block` 标题统一主色，正文用深灰（非纯黑）更耐看
- 去掉导航符号：`\setbeamertemplate{navigation symbols}{}`
- 页脚放机构名 + 页码：`\insertframenumber\,/\,\inserttotalframenumber`
- 简单流程用 tikz 画：`rounded corners=2pt` + `fill=浅色` + `-{Stealth[length=4pt]}` 箭头

## 清理

交付前只保留：`slides.tex`、`slides.pdf`、`slides-notes.tex`、`slides-notes.pdf`、讲稿文档。
删除 `.aux/.log/.nav/.out/.snm/.toc`、预览用 PNG、调试用的临时 `.tex`。
