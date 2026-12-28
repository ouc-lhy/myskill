# -*- coding: utf-8 -*-
"""扫描代码注释与文档正文里的「AI 味」。

三种扫描范围：
  默认            只查代码（.ipynb 的 code cell 注释与 docstring / .md 里 ``` 围起来的代码块）
  --prose         另查 .md 正文与 .ipynb 的 markdown 单元：评价句、元标注、整句加粗
   --submission    在 --prose 基础上追加「上交类」规则：教学语气 / 过程暴露 / 自述

语境说明：
  --submission 会把「本人角色/职责、实验体会、心得反思、个人总结、致谢」等
  明确属于本人叙述的章节里的第一人称标为【语境放行】，不计入命中。
  客观流程、结果与分析章节里的第一人称过程自述仍会报告。
  具体硬件型号、内存容量、四段版本号、随包组件版本会以「颗粒度」候选输出，
  只提示人工复核是否真的需要写到这种精度。

用法:
    python scan_ai_comment.py a.ipynb b.md
    python scan_ai_comment.py --prose 报告.md
    python scan_ai_comment.py --submission code/*.ipynb 报告.md

退出码 1 表示存在需要人工复核的候选命中，不代表必须逐条删改。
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
    # 报告是给读者看结果，不是向读者证明报告是谁怎样做出来的。
    (r"本报告提交人|本报告作者|笔者(?:在|担任|负责)", "第三人称自称"),
    (r"role_assignment\.json|交付清单|交付说明|验证报告\.json|最终事实核验", "交付文件元叙述"),
    (r"随机分配方法|正式抽签|SystemRandom|操作系统(?:的)?安全随机源", "生成过程元叙述"),
    (r"三份报告(?:共用|记录同一次|均)|各份的差异", "多版本元叙述"),
    (r"截图未(?:经过)?(?:合成|拼接)|仅作边缘裁切|使用本次运行保存的界面截图", "证据自证"),
    (r"管理员(?:账号)?(?:先|还|为).{0,24}(?:补充|修改|授权|添加权限)", "权限返工记录"),
    (r"默认.{0,12}权限.{0,12}(?:不足|没有|不覆盖)", "权限返工记录"),
    (r"实验记录与证据说明|从禅道数据库只读核对|已按.{0,8}口径", "内部核验记录"),
]

# ---- 上交类专属：叙述「我做了什么」 ----
SELF = [
    (r"(?:^|[，。；：、“”‘’\s])(?:我|我们)(?!国|方|校|院|省|市)", "第一人称自述"),
    (r"下面是我|是我(补|写|实现)|我已(补|改|修)", "第一人称自述"),
    (r"本\s*notebook\s*(只|分)|本报告(只|分)", "范围自述"),
]

# 只要标题属于本人角色叙述/心得，里面的自然第一人称不应当成 AI 自述。
PERSONAL_HEAD = re.compile(
    r"(?:本人角色|角色职责|职责与体会|实验体会|心得体会?|反思|感想|收获|"
    r"个人总结|个人自述|自我评价|致谢|个人贡献)"
)
ATX_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*$")

# ---- 上交类：不必要时写得过细的机器/版本细节，交由人判断是否保留 ----
GRANULARITY = [
    (r"\b(?:Intel|AMD|NVIDIA|Qualcomm)\b[^，。；\n]{0,36}", "具体硬件型号"),
    (r"\bApple\s+M\d[^，。；\n]{0,24}", "具体硬件型号"),
    (r"\b\d+(?:\.\d+)?\s*(?:GB|TB)\b", "内存或存储细项"),
    (r"(?<!://)\b\d+\.\d+\.\d+\.\d+\b", "四段版本号"),
    (r"Microsoft Windows[^，。；\n]{0,28}", "系统细版本"),
    (r"\b(?:MariaDB|Apache|Nginx|PHP)\b\s*\d", "随包组件版本"),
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
        for group, name in ((TEACH, "教学"), (PROCESS, "过程"), (SELF, "自述"), (GRANULARITY, "颗粒度")):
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


class SectionTracker:
    """记住当前是否处在标题明确的本人职责/心得章节。"""

    def __init__(self):
        self.in_personal = False
        self.personal_level = 0

    def update(self, line):
        match = ATX_HEAD.match(line.strip())
        if not match:
            return
        level, title = len(match.group(1)), match.group(2)
        if PERSONAL_HEAD.search(title):
            self.in_personal = True
            self.personal_level = level
        elif self.in_personal and level <= self.personal_level:
            self.in_personal = False


def split_context(hits, tracker, submission, allowed):
    """本人角色/心得里的第一人称放行，其他命中保留。"""
    kept = []
    for hit in hits:
        if submission and tracker.in_personal and hit[2] == "自述·第一人称自述":
            if allowed is not None:
                allowed.append(hit)
        else:
            kept.append(hit)
    return kept


def scan_ipynb(path, prose=False, submission=False, allowed=None):
    with io.open(path, encoding="utf-8") as fh:
        nb = json.load(fh)
    hits = []
    tracker = SectionTracker()
    for ci, cell in enumerate(nb["cells"]):
        lines = "".join(cell["source"]).splitlines()
        if cell["cell_type"] == "code":
            hits += scan_code_lines(lines, "code #%d" % ci)
        elif prose or submission:
            for ln, line in enumerate(lines, 1):
                tracker.update(line)
                found = scan_prose_line(line, ln, "md #%d" % ci, submission)
                hits += split_context(found, tracker, submission, allowed)
    return hits


def scan_md(path, prose=False, submission=False, allowed=None):
    hits = []
    with io.open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    in_block, buf, start = False, [], 0
    tracker = SectionTracker()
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
            tracker.update(line)
            found = scan_prose_line(line, i, "正文", submission)
            hits += split_context(found, tracker, submission, allowed)
    return hits


def scan(path, prose=False, submission=False, allowed=None):
    if path.lower().endswith(".md"):
        return scan_md(path, prose, submission, allowed)
    return scan_ipynb(path, prose, submission, allowed)


def main(argv):
    submission = "--submission" in argv
    prose = "--prose" in argv or submission
    paths = [a for a in argv if not a.startswith("--")]
    if not paths:
        print(__doc__)
        return 2
    total = 0
    allowed_all = []
    for p in paths:
        allowed = []
        hits = scan(p, prose, submission, allowed)
        allowed_all += allowed
        total += len(hits)
        tag_mode = "含正文+上交类" if submission else ("含正文" if prose and p.lower().endswith(".md") else "")
        print("=" * 72)
        print(p + ("   [%s]" % tag_mode if tag_mode else ""))
        print("=" * 72)
        if not hits:
            print("  ✓ 未检出元叙述 / 装饰符 / 评价句 / 整句加粗" +
                  (" / 教学语气 / 过程暴露 / 自述 / 过细颗粒度" if submission else ""))
        for where, ln, tag, text in hits:
            print("  [%s] %s L%d: %s" % (tag, where, ln, text))
        for where, ln, tag, text in allowed:
            print("  [语境放行·本人职责/心得] %s L%d: %s" % (where, ln, text))
    print()
    if allowed_all:
        print("按语境放行 %d 处（本人角色/职责/心得中的自然第一人称，不计入命中）" % len(allowed_all))
    print("命中 %d 处" % total)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
