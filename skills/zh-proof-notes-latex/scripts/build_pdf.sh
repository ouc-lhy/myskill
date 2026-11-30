#!/usr/bin/env bash
# ============================================================
# build_pdf.sh —— 中文 LaTeX 文档的编译 + 自检 + 预览导出
#
# 用法：
#   bash build_pdf.sh <tex文件名，可省略 .tex> [输出目录]
#
# 例：
#   bash build_pdf.sh 计算机图形学作业1_绕任意轴旋转矩阵
#   bash build_pdf.sh homework.tex ./out
#
# ⚠️ 本机（Windows + PortableGit）注意：
#   裸 `bash` 会被 shim 拦坏（无输出、脚本不执行）。必须用绝对路径调用：
#   "/c/Users/lenovo/.workbuddy/binaries/PortableGit/versions/1.2.0/bin/bash.exe" <本脚本> <文件名>
#
# 做三件事：
#   1. 连编 3 遍（\label/\eqref 需第二遍才写回，单遍必然出现 (??)）
#   2. 自检：未解析引用 / Overfull·Underfull / 页数
#   3. 导出 pv-1.png, pv-2.png ... 供逐页目视核对
#
# 注意：编译完全成功后才打印清理提示；不要在最终编译之前删 *.aux。
# ============================================================
set -u

# 本机 shell 包装器缺少 dirname，必须显式补齐 PATH
export PATH="/c/Windows/System32:/c/Windows:/c/texlive/2025/bin/windows:/usr/bin:/bin"

if [ $# -lt 1 ]; then
  echo "用法: bash build_pdf.sh <tex文件名> [输出目录]" >&2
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

# ---------- 1. 连编 3 遍 ----------
for i in 1 2 3; do
  xelatex -interaction=nonstopmode "$BASENAME.tex" > "b${i}.log" 2>&1
  echo "    第 ${i} 遍完成 (exit=$?)"
done

# ---------- 2. 自检 ----------
# 注意：不要写 `if grep ... | head`，管道的退出码是 head 的，永远为真。
# 必须先取字符串再判断是否非空。
FAIL=0

echo
echo "=== 未解析引用（必须为 0）==="
REFS="$(grep -n -i "undefined\|Warning: Reference" "b3.log" | head -n 20)"
if [ -n "$REFS" ]; then
  echo "$REFS"
  echo ">>> 仍有未解析引用：确认是否连编了 3 遍、\\label 是否写在 equation 内部"
  FAIL=1
else
  echo "(无)"
fi

echo
echo "=== 排版告警 Overfull / Underfull（应为 0）==="
WARN="$(grep -n -E "Overfull|Underfull|^! " "b3.log" | head -n 20)"
if [ -n "$WARN" ]; then
  echo "$WARN"
  echo ">>> 有超宽/欠满：把超宽的多步等式用 aligned 在等号处折成两行"
  FAIL=1
else
  echo "(无)"
fi

echo
echo "=== 页数 ==="
grep -n "Output written" "b3.log" || echo "(未生成 PDF，检查 b3.log)"

# ---------- 3. 导出预览图 ----------
echo
echo "=== 导出预览图 pv-*.png ==="
rm -f pv-*.png
if pdftoppm -png -r 110 "$BASENAME.pdf" pv 2>/dev/null; then
  ls pv*.png
  echo ">>> 逐张读图核对：第 1 页有无大片留白、末页有无只剩几行的残页"
else
  echo "(pdftoppm 不可用，跳过预览导出)"
fi

echo
if [ "$FAIL" -eq 0 ]; then
  echo "==> 自检通过。交付前记得：present_files 给出 PDF + .tex，然后清理中间产物："
  echo "    rm -f b1.log b2.log b3.log pv-*.png *.aux *.log *.out *.toc"
else
  echo "==> 自检未通过，请先修掉上面标出的问题再交付。"
fi

exit "$FAIL"
