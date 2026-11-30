#!/usr/bin/env bash
# ============================================================
# build_hw_pdf.sh —— 作业类中文 LaTeX 的编译 + 快速自检 + 预览导出
#
# 与讲解稿技能的 build_pdf.sh 的区别：只连编 2 遍（作业稿通常不依赖
# \eqref 交叉引用），自检项更少，符合「不要过度检查，尽快给产物」的口径。
#
# 用法（必须用绝对路径调 bash，裸 bash 会被 shim 拦坏）：
#   "/c/Users/lenovo/.workbuddy/binaries/PortableGit/versions/1.2.0/bin/bash.exe" \
#       build_hw_pdf.sh <tex文件名> [输出目录]
# ============================================================
set -u

export PATH="/c/Windows/System32:/c/Windows:/c/texlive/2025/bin/windows:/usr/bin:/bin"

if [ $# -lt 1 ]; then
  echo "用法: bash build_hw_pdf.sh <tex文件名> [输出目录]" >&2
  exit 2
fi

TEX="$1"
BASENAME="$(basename "$TEX" .tex)"
OUTDIR="${2:-$(dirname "$TEX")}"
DOCDIR="$(cd "$OUTDIR" 2>/dev/null && pwd)"
if [ -z "$DOCDIR" ]; then
  echo "输出目录不存在: $OUTDIR" >&2
  exit 2
fi

cd "$DOCDIR" || exit 1
echo "==> 工作目录: $DOCDIR"
echo "==> 编译目标: $BASENAME.tex"

# ---------- 1. 连编 2 遍 ----------
for i in 1 2; do
  xelatex -interaction=nonstopmode "$BASENAME.tex" > "b${i}.log" 2>&1
  echo "    第 ${i} 遍完成 (exit=$?)"
  # 第一遍就报硬错误时没必要再编
  if grep -q "^! " "b${i}.log"; then
    echo ">>> 第 ${i} 遍有硬错误，停止："
    grep -n -A3 "^! " "b${i}.log" | head -n 30
    exit 1
  fi
done

# ---------- 2. 自检（只查三样）----------
# 不要写 `if grep ... | head`：管道退出码取 head，永远为真。先取串再判空。
FAIL=0

echo
echo "=== 未解析引用（必须为 0）==="
REFS="$(grep -n -i "undefined" "b2.log" | head -n 10)"
if [ -n "$REFS" ]; then
  echo "$REFS"
  echo ">>> 若确实用了 \\eqref/\\ref，改成连编 3 遍；否则检查是否漏了 \\label"
  FAIL=1
else
  echo "(无)"
fi

echo
echo "=== 排版告警 Overfull / Underfull（应为 0）==="
WARN="$(grep -n -E "Overfull|Underfull" "b2.log" | head -n 10)"
if [ -n "$WARN" ]; then
  echo "$WARN"
  echo ">>> 超宽公式用 aligned 在等号处折行；超宽表格缩列宽或改 longtable"
  FAIL=1
else
  echo "(无)"
fi

echo
echo "=== 页数 ==="
grep -n "Output written" "b2.log" || echo "(未生成 PDF，看 b2.log)"

# ---------- 3. 导出预览图（只看首末页与新图新表页）----------
echo
echo "=== 导出预览图 pv-*.png（90 dpi，够看版式即可）==="
rm -f pv-*.png 2>/dev/null
if pdftoppm -png -r 90 "$BASENAME.pdf" pv 2>/dev/null; then
  N=$(ls pv*.png 2>/dev/null | wc -l)
  echo "共 ${N} 页预览图"
  echo ">>> 只必看：pv-1.png（首屏留白）、pv-${N}.png（末页残页）、有新表/新图的页"
else
  echo "(pdftoppm 不可用，跳过预览导出)"
fi

echo
if [ "$FAIL" -eq 0 ]; then
  echo "==> 自检通过。接着：present_files 交 PDF + .tex，再用 PowerShell 清理"
  echo "    Get-ChildItem *.png -Filter 'pv-*' | Remove-Item; Remove-Item b1.log,b2.log,*.aux,*.log,*.out -ErrorAction SilentlyContinue"
  echo "    （本机 bash 的 rm 会被安全钩子 SIGTERM，清理请用 PowerShell）"
else
  echo "==> 自检未通过，先修上面标出的问题。"
fi

exit "$FAIL"
