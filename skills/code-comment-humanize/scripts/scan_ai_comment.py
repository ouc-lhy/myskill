# -*- coding: utf-8 -*-
"""扫描代码注释与文档正文里的「AI 味」。

三种扫描范围：
  默认            只查代码（.ipynb 的 code cell 注释与 docstring / .md 里 ``` 围起来的代码块）
  --prose         另查 .md 正文与 .ipynb 的 markdown 单元：评价句、元标注、整句加粗
  --submission    在 --prose 基础上追加「上交类」三类规则：教学语气 / 过程暴露 / 自述

用法:
    python scan_ai_comment.py a.ipynb b.md
    python scan_ai_comment.py --prose 报告.md
    python scan_ai_comment.py --submission code/*.ipynb 报告.md

退出码 1 表示命中，可直接当交付前钩子。
"""
import io
import json
import re
import sys

# ---- 代码注释：在跟读者/自己交代「我改了什么」「你要注意什么」 ----
META = [
    (r"修正\s*[：:]", "修改史旁白"),
    (r"注意\s*[：:]", "叮嘱读者"),
    (r"提示\s*[：:]", "叮嘱读者"),
    (r"说明\s*[：:]", "叮嘱读者"),
    (r"补充\s*[：:]", "叮嘱读者"),
    (r"否则", "威胁式后果说明"),
    (r"会炸|崩掉|崩溃", "威胁式后果说明"),
    (r"务必|一定要|记得|别忘", "叮嘱读者"),
    (r"强烈建议", "叮嘱读者"),
    (r"避免[^，。]{0,30}(干扰|冲突|报错)", "给自己设计辩护"),
    (r"这样(才|就)(能|可以)", "自我论证"),
    (r"(我|我们)补全|下面是我|这里我", "第一人称叙述"),
    (r"其实|说白了|简单说", "口语化解释"),
    (r"主源|备源", "下载源说明"),
    (r"只验证|仅验证|只检查|仅检查", "意图叙述"),
]

# ---- 代码注释：装饰符、箭头强调 ----
DECOR = [
    (r"#\s*-{3,}", "装饰性分节符"),
    (r"#\s*={3,}", "装饰性分节符"),
    (r"#\s*[─━]{3,}", "装饰性分节符"),
    (r"←", "箭头强调"),
    (r"——", "破折号解释"),
    (r"⚠|✅|❌", "emoji 标记"),
]

# ---- 文档正文：替读者下判断 / 元标注 ----
PROSE = [
    (r"值得注意|这一点很重要|要特别注意|需要特别注意|这里要强调|必须强调", "代读者判断重要性"),
    (r"强烈建议|务必|千万|切记|一定要", "叮嘱读者"),
    (r"说白了|老实说|坦白说|总而言之|一句话[，,]", "口语化铺垫"),
    (r"^\s*>\s*(说明|补充|注意|提示|标注|备注)\s*[：:]", "元标注前缀"),
    (r"^\s*(说明|补充|注意|提示|标注|备注)\s*[：:]", "元标注前缀"),
    (r"其实比想象", "口语化铺垫"),
]

# ---- 上交类专属：把老师当学生教 ----
TEACH = [
    (r"先说清楚|后面才看得懂|下面才看得懂|先说结论", "教学式铺垫"),
    (r"先理解|先说(说)?为什么|先看一个|先讲(?!解)", "教学式开场"),
    (r"^\s*(?:[-*+]\s+|\d+\.\s+|#{2,6}\s+)?\**为什么", "设问式讲解"),
    (r"三步走|三个设计点|各自解决一个问题", "教学式分步"),
    (r"容易忽略|容易被忽略|往往被忽略", "教学式强调"),
    (r"你需要|你要先|你会(看到|发现)|你能(看到|发现)", "第二人称对读者说话"),
    (r"记住[，,：:]|请记住|不妨(想|设)", "嘱咐读者"),
    # 2026-10-25 补充：讲解稿常带、上交稿不该有的五种开场/铺垫
    (r"先定义(清楚|一下)|先明确(概念|定义)", "教学式定义"),
    (r"对照看|对照着看", "教学式对照"),
    (r"(走|过)一遍|用一个(具体)?数字|这组数字最能说明", "教学式演算"),
    (r"展开说|几点要(说|展开)|下面(分|逐)(步|条|层)", "教学式分步"),
    (r"也有讲究|有讲究|(这一步|这一点|这里)很关键", "替读者划重点"),
    (r"容易犯的错|最容易犯", "教学式告诫"),
]

# ---- 上交类专属：把无关过程写进作业 ----
PROCESS = [
    (r"代码修正说明|修正说明|修改说明", "修正记录"),
    (r"飞书", "文档来源"),
    (r"换行丢失|粘成一行|语句粘连|粘连", "文档缺陷记录"),
    (r"爬取|爬虫|抓取", "采集动作"),
    (r"镜像|备源|主源|某源挂了|已失效", "下载源折腾"),
    (r"HTTP\s*403|返回\s*403", "错误码排查"),
    (r"原文档第\s*\d+\s*行", "文档定位"),
    (r"your code here", "文档留空引用"),
    (r"已改正|已修复|我已", "修改自述"),
    (r"对课程(安排)?的建议|对课程的建议", "课程反馈"),
]

# ---- 上交类专属：叙述「我做了什么」 ----
SELF = [
    (r"(?:^|[，。；：\s])(?:我|我们)(?:补|写|改|用|在|踩|实现|发现|试|加|做|按|核|想|把|认为)", "第一人称自述"),
    (r"下面是我|是我(补|写|实现)|我已(补|改|修)", "第一人称自述"),
    (r"本\s*notebook\s*(只|分)|本报告(只|分)", "范围自述"),
]

# 题目原文里的设问，不当教学语气
QUESTION_HEAD = re.compile(r"^#{2,6}\s*问题\s*\d")

# 整句加粗：内部 >= 12 字、以句号感叹号问号结尾 —— 用加粗代替论述制造重点
BOLD_SENTENCE = re.compile(r"\*\*([^*\n]{12,})\*\*")
BOLD_TAG = re.compile(r"^\*\*[^*\n]{1,20}：\*\*$")   # **解读：** 这种小标题放行
BOLD_LIST = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\*\*")  # 列表项主题句放行
BOLD_WHOLE = re.compile(r"^\*\*[^*\n]+\*\*$")          # 整行加粗 = 小标题，放行


def comment_of(line):
    """取出该行要检查的部分：有 # 就取 # 起到行尾，否则看是不是 docstring 行。"""
    idx = line.find("#")
    if idx >= 0:
        return line[idx:]
    if '"""' in line or "'''" in line:
        return line
    return None


def scan_code_lines(lines, label):
    hits = []
    for ln, line in enumerate(lines, 1):
        body = comment_of(line)
        if body is None:
            continue
        for pat, tag in META + DECOR:
            if re.search(pat, body):
                hits.append((label, ln, tag, line.strip()[:88]))
                break
    return hits


def scan_prose_line(line, ln, label, submission=False):
    s = line.strip()
    if not s or s.startswith("|") or s.startswith("```"):
        return []
    is_head = s.startswith("#")
    body = s.lstrip("#").strip() if is_head else s
    hits = []

    # 标题行也要查：小节标题正是教学语气的高发区（"先理解…是什么""代码修正说明"）
    if not is_head:
        for pat, tag in PROSE:
            if re.search(pat, line):
                hits.append((label, ln, tag, s[:88]))
                return hits

    if submission:
        for group, name in ((TEACH, "教学"), (PROCESS, "过程"), (SELF, "自述")):
            for pat, tag in group:
                if re.search(pat, body):
                    if tag.startswith("设问") and QUESTION_HEAD.match(s):
                        break
                    hits.append((label, ln, "%s·%s" % (name, tag), s[:88]))
                    return hits

    if is_head:
        return hits
    if BOLD_TAG.match(s) or BOLD_WHOLE.match(s):
        return []
    for m in BOLD_SENTENCE.finditer(line):
        inner = m.group(1)
        if not inner.endswith(("。", "！", "？")):
            continue
        # 列表项主题句（`2. **短训练下提升有限。** 展开…`）是标准排版，放行
        if BOLD_LIST.match(s):
            return []
        # 设问式小标题（`**为什么…？**`）承担分节功能，放行
        if inner.endswith("？"):
            return []
        hits.append((label, ln, "整句加粗", inner[:88]))
        break
    return hits


def scan_ipynb(path, prose=False, submission=False):
    nb = json.load(io.open(path, encoding="utf-8"))
    hits = []
    for ci, cell in enumerate(nb["cells"]):
        lines = "".join(cell["source"]).splitlines()
        if cell["cell_type"] == "code":
            hits += scan_code_lines(lines, "code #%d" % ci)
        elif prose or submission:
            for ln, line in enumerate(lines, 1):
                hits += scan_prose_line(line, ln, "md #%d" % ci, submission)
    return hits


def scan_md(path, prose=False, submission=False):
    hits = []
    lines = io.open(path, encoding="utf-8").read().splitlines()
    in_block, buf, start = False, [], 0
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            if in_block:
                hits += scan_code_lines(buf, "L%d 代码块" % start)
                buf = []
            else:
                start = i + 1
            in_block = not in_block
            continue
        if in_block:
            buf.append(line)
        elif prose or submission:
            hits += scan_prose_line(line, i, "正文", submission)
    return hits


def scan(path, prose=False, submission=False):
    if path.lower().endswith(".md"):
        return scan_md(path, prose, submission)
    return scan_ipynb(path, prose, submission)


def main(argv):
    submission = "--submission" in argv
    prose = "--prose" in argv or submission
    paths = [a for a in argv if not a.startswith("--")]
    if not paths:
        print(__doc__)
        return 2
    total = 0
    for p in paths:
        hits = scan(p, prose, submission)
        total += len(hits)
        tag_mode = "含正文+上交类" if submission else ("含正文" if prose and p.lower().endswith(".md") else "")
        print("=" * 72)
        print(p + ("   [%s]" % tag_mode if tag_mode else ""))
        print("=" * 72)
        if not hits:
            print("  ✓ 未检出元叙述 / 装饰符 / 评价句 / 整句加粗" +
                  (" / 教学语气 / 过程暴露 / 自述" if submission else ""))
        for where, ln, tag, text in hits:
            print("  [%s] %s L%d: %s" % (tag, where, ln, text))
    print()
    print("命中 %d 处" % total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
