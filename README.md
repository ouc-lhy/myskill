# myskill

自建的 Agent 技能（DeepSeek Harness / Claude Code 兼容的 `SKILL.md` 结构）。

每个技能是一个目录：`skills/<name>/SKILL.md`，文件头是 YAML frontmatter：

```yaml
---
name: <技能名，与目录名一致>
description: <什么时候该用我，含触发词>
---
```

## 安装

```bash
git clone https://github.com/ouc-lhy/myskill.git
cp -r myskill/skills/* ~/.dsh/skills/     # Windows: %USERPROFILE%\.dsh\skills\
```

复制进去后目录即刻生效，不用重启。

## 技能清单

| 技能 | 用途 | 文件数 |
|---|---|---|
| [`async-task-discipline`](skills/async-task-discipline) | 长任务一律后台跑，不让对话卡在下载、上传、训练、构建、安装依赖上。当任务涉及下载/上传任意文件、模型训练与微调、批量推理、数据集转换、模型导出（ONNX/TensorRT）、构建、pip/npm 安装… | 1 |
| [`blackbox-test-lab-report`](skills/blackbox-test-lab-report) | 写「黑盒测试」课程实验报告（OUC 软件测试课，隔一天问题等日期类小题，Markdown 交付）。含实验要求原文要点、5 项评分标准、必须出现的章节与用例表格式、判定口径约定、… | 1 |
| [`chinese-beamer-deck`](skills/chinese-beamer-deck) | Build Chinese (CJK) LaTeX Beamer presentation decks and verify them. Use when the user a… | 1 |
| [`code-comment-humanize`](skills/code-comment-humanize) | 去掉代码注释与文档正文里的「AI 味」——旁白式/自辩式/叮嘱式注释，替读者下判断的强调句，以及上交类作业里的教学语气、过程暴露和元叙述。区分客观流程与本人职责/心得：不把反思章节的自然第一人称当 A… | 3 |
| [`eli5`](skills/eli5) | 把任何主题讲成「大图 + 少字」的 HTML 图解页，面向完全零基础的受众。第三方作品来自 Anthropic 官方社区仓（Apache-2.0，作者 Thariq Shihipar），正文原样保留。 | 1 |
| [`feishu-doc-extract`](skills/feishu-doc-extract) | 从飞书 / Lark 云文档（feishu.cn / larksuite.com 的 wiki、docx 页面）提取完整正文。当 WebFetch 或普通 HTML 转文本只能… | 2 |
| [`fish-deep-learning`](skills/fish-deep-learning) | fish 项目模型训练/图像识别总模块规范：cls 二分类、seg 分割、underwater 水下数据三模块的接口契约、分支与实验记录要求。 | 1 |
| [`fish-documentation`](skills/fish-documentation) | fish 项目全成员必加载的文档规范：需求、设计、数据集、模型实验记录与工作报告的位置、最小章节和截图证据要求。 | 1 |
| [`fish-project-governance`](skills/fish-project-governance) | fish 团队必加载的唯一工作流 skill：Issue、个人分支、模块详细设计、工作报告、Conventional Commit、PR 关联与 Review 规则。 | 1 |
| [`fish-deep-learning`](skills/fish-deep-learning) | fish 项目模型训练/图像识别总模块规范：cls 二分类、seg 分割、underwater 水下数据三模块的接口契约、分支与实验记录要求。 | 1 |
| [`fish-documentation`](skills/fish-documentation) | fish 项目全成员必加载的文档规范：需求、设计、数据集、模型实验记录与工作报告的位置、最小章节和截图证据要求。 | 1 |
| [`fish-project-governance`](skills/fish-project-governance) | fish 团队必加载的唯一工作流 skill：Issue、个人分支、模块详细设计、工作报告、Conventional Commit、PR 关联与 Review 规则。 | 1 |
| [`fish-deep-learning`](skills/fish-deep-learning) | fish 项目模型训练/图像识别总模块规范：cls 二分类、seg 分割、underwater 水下数据三模块的接口契约、分支与实验记录要求。 | 1 |
| [`fish-documentation`](skills/fish-documentation) | fish 项目全成员必加载的文档规范：需求、设计、数据集、模型实验记录与工作报告的位置、最小章节和截图证据要求。 | 1 |
| [`fish-project-governance`](skills/fish-project-governance) | fish 团队必加载的唯一工作流 skill：Issue、个人分支、模块详细设计、工作报告、Conventional Commit、PR 关联与 Review 规则。 | 1 |
| [`grillme`](skills/grillme) | Turn a vague or underspecified request into a frozen, unambiguous requirements spec by i… | 3 |
| [`imbalanced-image-classification`](skills/imbalanced-image-classification) | 极端类别不均衡的图像二分类（医学筛查场景为主），评测指标是 AUROC / AUPRC 而非 accuracy。提供不均衡手段的真实收益排序、AUROC 优化路径、眼底图专用预… | 7 |
| [`oucai-se-lab-prep`](skills/oucai-se-lab-prep) | 准备中国海洋大学《软件工程原理与实践》课程实验（oucai.club/classes/se/labNN）。从实验页与飞书指导文档提取要求，修正教程代码的换行丢失与运行期 bug… | 1 |
| [`qt6-mingw-nonascii-path-build`](skills/qt6-mingw-nonascii-path-build) | 在 Windows 上构建 Qt6 + MinGW + CMake 工程时，若工程路径含中文/非 ASCII 字符，moc 与 g++ 会失败（moc: Cannot crea… | 1 |
| [`remote-gpu-training`](skills/remote-gpu-training) | Connect to a password-authenticated SSH GPU rental server (AutoDL/Seetacloud), inspect t… | 4 |
| [`sftp-upload-accelerator`](skills/sftp-upload-accelerator) | 高效、可靠地把大文件上传到 SSH/SFTP 主机。适用于传输多 GB 的数据集、模型权重或代码包，尤其在连接慢或不稳定的时候。先实测吞吐再决定单流或并行分块，支持断点续传与双端校验。 | 2 |
| [`vision-backbone-finetune`](skills/vision-backbone-finetune) | 图像分类模型微调时，不同 backbone（CNN/ViT/自监督）各有原生微调姿势，不能硬塞进通用 CNN 管线。提供零样本可分性选型诊断、各 backbone 官方微调配方… | 3 |
| [`win-cmd-batch-test-driver`](skills/win-cmd-batch-test-driver) | 在中文 Windows 上用纯 ASCII 的 .bat 驱动批量测试 —— 编译并反复运行别人（他组）提供的程序，从 txt 逐条读用例、比对期望值、导出结果 txt。当需要… | 1 |
| [`win-desktop-auto-capture`](skills/win-desktop-auto-capture) | 在 Windows 上全自动接管鼠标键盘操作桌面程序（SSMS、VS Code 终端、记事本、聊天客户端、任意 GUI），在执行每一步的关键位置自动截图，并把截图裁成报告可用尺… | 6 |
| [`windows-disk-cleanup`](skills/windows-disk-cleanup) | 在 Windows 上真正释放磁盘空间的清理工作流。当用户要求「清理 C/D/E/F 盘」「磁盘空间不够」「清缓存」「释放空间」时使用。核心解决两件事：① 本机 WorkBud… | 1 |
| [`windows-powershell7-unify`](skills/windows-powershell7-unify) | 在 Windows 上把全机 PowerShell 从 5.1 统一到 PowerShell 7，覆盖命令行、终端、VS Code，以及 WorkBuddy / Claude… | 1 |
| [`zh-homework-pdf-compact`](skills/zh-homework-pdf-compact) | 写「作业类」中文 PDF（课程作业、习题解答、上交版）时使用，核心口径是精简省墨：短答案优先、纯文本优于表格、不配装饰页眉页脚、只保留必要图、按页数反推删减。与 zh-proo… | 4 |
| [`zh-proof-notes-latex`](skills/zh-proof-notes-latex) | 用 LaTeX（xelatex + ctex）撰写并交付中文数学/工科类「推导讲解稿」与「正式作业上交稿」时使用。覆盖新符号首次出现即就地定义、符号唯一性（一字母一含义、逐字母… | 5 |

## 说明

- 这些技能不是在文档里编的，是在真实机器上跑过、踩过坑之后写的；
  每条「坑」背后都有一次失败的操作或一次重启。
- 内容偏 Windows 中文环境（PowerShell / 批处理 / DSH / WorkBuddy / LaTeX + ctex）。
- 需要外部依赖的技能（Python、Pillow、xelatex、hf CLI 等）在各自 `SKILL.md` 里写了安装方式。

## 许可

个人使用为主，未附许可证。引用请注明出处。

`skills/eli5` 为第三方作品，来自 [anthropics/claude-plugins-community](https://github.com/anthropics/claude-plugins-community)（Apache-2.0，作者 Thariq Shihipar），按原许可分发。
