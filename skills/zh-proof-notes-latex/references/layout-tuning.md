# 版式调优与编译自检

## 一、编译循环

推荐直接调用 `scripts/build_pdf.sh`（注意本机必须用绝对路径的 bash.exe 调用，见第七节）：

```bash
"/c/Users/lenovo/.workbuddy/binaries/PortableGit/versions/1.2.0/bin/bash.exe" \
  "/c/Users/lenovo/.workbuddy/skills/zh-proof-notes-latex/scripts/build_pdf.sh" \
  "E:/Users/lenovo/Desktop/.../文档名"
```

它等价于下面这套命令（脚本不可用时照抄这些逐条跑，已验证可用）：

```bash
export PATH="/c/Windows/System32:/c/Windows:/c/texlive/2025/bin/windows:/usr/bin:/bin"
cd "<工作区>"
xelatex -interaction=nonstopmode "文档.tex" > b1.log 2>&1
xelatex -interaction=nonstopmode "文档.tex" > b2.log 2>&1
xelatex -interaction=nonstopmode "文档.tex" > b3.log 2>&1

echo "=== 未解析引用 ==="; grep -n -i "undefined\|Warning: Reference" b3.log | head
echo "=== 告警 ===";       grep -n -E "Overfull|Underfull|^! " b3.log | head
echo "=== 页数 ===";       grep -n "Output written" b3.log
```

要记住的两点：

1. **三遍**。`\label`/`\eqref` 要第二遍才写回；用于核对页数的那次编译也必须连编，不能单遍。
2. **先编译后清理**。`rm *.aux` 必须在最终编译之后，否则下一份 PDF 会满篇 `(??)`。

## 二、目视核对

```bash
pdftoppm -png -r 110~130 "文档.pdf" pv    # 生成 pv-1.png, pv-2.png ...
```

然后逐张读图。**只需细看三类页面**：第 1 页（有无大片留白）、跨越章节边界的页（公式有无被断在尴尬处）、末页（有无残页）。

## 三、`(??)` 的诊断顺序

1. 是不是只编了一遍？→ 连编 3 遍，绝大多数情况直接消失。
2. 还是不行 → 检查 `\label` 是否写在 `\begin{equation}` 内部、`\eqref` 的名字有没有拼错。
3. 与字体无关，不要去换字体。

## 四、超宽公式（Overfull \hbox）

日志形如 `Overfull \hbox (9.9pt too wide) detected at line 210`，定位到那一段多步等式，用 `aligned` 折成两行：

```latex
\[
\begin{aligned}
R_x(\alpha)\vv{n}
&=\begin{bmatrix}...\end{bmatrix}\begin{bmatrix}...\end{bmatrix}
=\begin{bmatrix}...\end{bmatrix}\\[6pt]
&=\begin{bmatrix}...\end{bmatrix}
=\begin{bmatrix}n_x\\0\\\rho\end{bmatrix}
\end{aligned}
\]
```

关键在于**在等号处断行**（`&=` 对齐），而不是硬折。

## 五、分页残页的三种情形与处理

### 情形 A：表格/图被挤到下一页，前一页留白过半

处理顺序（从轻到重，改一处就重编确认）：

1. 表格改 `\small`（整体缩小，最有效）。
2. 表格行间距 `\\[3pt]` → `\\[2pt]`。
3. 图 `\begin{tikzpicture}[...,scale=0.88,every node/.style={scale=0.88}]`。
4. 调整列宽 `p{2.9cm}p{4.9cm}p{6.5cm}`，让长单元格少折一行。

本次实际就是「表格加了 2 行 → 被挤到第 2 页 → 图 `scale=0.88` + 表格 `\small` + 行距 2pt → 回到第 1 页」。

### 情形 B：末页只剩三四行

按顺序试：

1. `\linespread{1.06}` → `{1.0}`（本次 5 页收成 4 页靠的就是这一步）。
2. 收紧 `\ctexset` 的 `beforeskip/afterskip`。
3. 已无内容可删时，接受多一页，但**不要接受只剩 3 行的末页**——那看起来像文档没写完。

### 情形 C：全篇页数偏多但每页都满

可以接受，不要为了少一页把 `\linespread` 压到 1.0 以下（中文正文低于 1.0 会显得拥挤）。

## 六、导言区里已经调好的间距

模板（见 `assets/preamble-zh-proof.tex`）里已包含这些紧凑设置，直接复用即可：

```latex
\geometry{left=2.4cm,right=2.4cm,top=2.6cm,bottom=2.4cm}
\allowdisplaybreaks
\linespread{1.0}            % 1.0~1.06 之间微调即可控页数
\ctexset{section={beforeskip=1.6ex plus .3ex minus .2ex, afterskip=1.0ex plus .2ex},
         subsection={beforeskip=1.2ex plus .3ex minus .2ex, afterskip=0.7ex plus .2ex}}
\setlength{\abovedisplayskip}{6pt plus 2pt minus 2pt}
\setlength{\belowdisplayskip}{6pt plus 2pt minus 2pt}
```

`\allowdisplaybreaks` 允许长公式组跨页，避免整组被推到下一页造成大片留白。

## 七、Windows / Git Bash 环境坑

- shell 包装器缺 `dirname`，裸跑 `xelatex` 前必须显式设 PATH（见第一节）。
- **裸 `bash` 被 shim 拦坏**：`bash -c 'echo X'` 都可能没有任何输出、脚本根本不执行、退出码为 1。
  表现是「调用脚本后工作区没有 `b1.log`」。解决办法是改用绝对路径：
  `"/c/Users/lenovo/.workbuddy/binaries/PortableGit/versions/1.2.0/bin/bash.exe" <脚本> <参数>`。
- 路径传参用 `F:/...` 风格；`/f/...` 会被 Git Bash 转换坏，报 `can't open file 'e:\f\...'`。
- `ctexart` 用 `fontset=windows`；换成 fandol 会改变字形与行宽，可能引发新的 overfull。
- 写 shell 脚本时不要用 `if grep ... | head; then`：管道的退出码取自 `head`，永远为真。
  必须先 `VAR="$(grep ... | head)"` 再判 `[ -n "$VAR" ]`。

## 八、字体告警：显式字体 + 加粗

`\kaishu`（楷体）**没有粗体字形**，所以在楷体段落里写 `\textbf{...}` 会触发：

```
LaTeX Font Warning: Font shape `TU/KaiTi(0)/b/n' undefined
(Font)              using `TU/KaiTi(0)/m/n' instead on input line 144.
LaTeX Font Warning: Some font shapes were not available, defaults substituted.
```

后果只是「加粗失效、回退成常规楷体」，排版不会坏，但**日志不再干净**。这是既有内容里带出来的，跟 `(??)`、Overfull 不是一类问题，排查时不要混淆：

- 日志里出现 `Font Warning` 且指向某一行 → 看那一行是否处在 `\kaishu`/`\songti` 之类显式字体作用域内，且带 `\textbf`。
- 想彻底消掉：把该处的强调改成黑体（`{\heiti ...}`）或去掉加粗；若只是想保留强调又不动版式，可以先只记录、不改。
- 收尾自检时，`grep -n "Font Warning"` 应当为 0，或明确知道每一处的来源。

## 九、图被裁切：不要用 `figure` 浮动放 TikZ 图

**现象**：图被浮动到页面顶部时，图的**上沿**在 PDF 里缺失——标签只剩下半截、圆周少一段。日志完全干净（无 Overfull / Underfull / Warning），只能靠目视核对发现。

**判据**：把该 `figure` 临时改成非浮动（`\begin{center}`）再编一次，图就完整了 → 说明图形本身没问题，是「浮动到页顶」这一放置方式让 box 上沿溢出页面。不要再去查 TikZ 代码。

**改法**：图与图题包成一个**不可拆分的块**，随正文流走：

```latex
\begin{center}
\begin{minipage}{\linewidth}
\centering
\begin{tikzpicture}[>=Stealth,line cap=round,scale=0.82,every node/.style={scale=0.82}]
  \useasboundingbox (-2.75,-2.75) rectangle (3.15,3.35);   % 显式声明绘图范围，留出余量
  ... 图形内容 ...
\end{tikzpicture}

\captionof{figure}{图题……}
\label{fig:xxx}
\end{minipage}
\end{center}
```

三点说明：

- `\captionof` 来自 `caption` 宏包（模板已载入），在没有 `figure` 环境时照常给出「图 N」编号与样式。
- `minipage` 让「图 + 图题」成为一个整体 box：当前页放不下时整体推到下一页，**不会出现图在第 N 页、图题在第 N+1 页**的分离（只用 `\begin{center}` 包图是做不到这一点的）。
- `\useasboundingbox` 显式给出边界，比 TikZ 自动计算的更可靠：`scale` 与 `every node/.style={scale=…}` 同时使用时，node 文字的占位容易被算得偏小。

**代价与取舍**：整体 box 通常高 6～7 cm，被推到下一页时前一页底部会留白 4～5 cm。这个留白**可以接受**；不要为了消灭它把图缩到标签互相重叠。若留白过大，优先把图往上挪一节（让 box 有更多页内空间），而不是继续缩图。

**改完必须重新目视核对**：图的插入位置变了，分页会跟着变，可能引入新的残页。

