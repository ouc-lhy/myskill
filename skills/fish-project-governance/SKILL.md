---
name: fish-project-governance
description: Use for every fish repository task that creates or changes an Issue, branch, work report, commit, pull request, review, or release decision.
---

# Fish 团队规范（所有成员必加载）

这是所有成员都要加载的唯一工作流 skill。它不规定前端、后端或模型怎么实现，只规定如何把工作放进共享仓库。

## 必须执行

1. 先创建或更新 Issue，写背景、目标/非目标、影响模块、验收条件、依赖和风险。
2. 从目标基线分支创建个人分支；clone 官方仓库或 fork 后都不能直接推送 `main`。
3. 每项涉及模块的工作都要维护对应模块详细设计：在 `docs/design/modules/` 新建或更新设计文件，写清工作目标、不做项、边界、输入输出、依赖和验收标准。
4. 为本次工作创建 `docs/reports/YYYY-MM-DD-姓名-工作内容/工作报告.md`，并在报告和 PR 中写明 `业务模块`、`横向能力`、`初始主责`、`协作人` 和 `对应详细设计`。
5. 工作报告必须附验证截图：PNG 优先，与 `工作报告.md` 放在同一个工作目录；没有现成截图时提醒维护者或让 Agent 协助截图。
6. 使用 Conventional Commit，PR 关联 Issue，写验证命令和结果，并在 PR 中列出截图路径。
7. 邀请对应模块成员 Review；由仓库维护者合并 `main`，验证后关闭 Issue。

## 模块与分工

- 模型工作统一归入“模型训练/图像识别总模块”，下设三个功能模块，**一个模块一个主文件夹、只暴露 `api.py` 接口**：`cls` 活鱼死鱼二分类（`training/modules/classification/`）、`seg` 活鱼实例分割（`training/modules/segmentation/`）、`underwater` 水下数据（`training/modules/underwater/`）。
- **模块之间不互相 import**：跨模块动作统一由控制程序 `training/control/run.py` 调用各模块 `api.py` 完成；新增模块只在控制程序的 `MODULES` 注册表加一行。
- 框架包（二分类模块内，seg 单向复用）：`training/modules/classification/fish_train/`（`config.py`、`labels.py`、`engine/`、`datasets/`、`seed.py`、`envinfo.py`）、`tools/`、`tests/` 和基线配置；改动必须单独 PR 并说明对三个模块的影响。
- 模块之间只通过数据契约协作（例如 `underwater` 产出数据集版本，`cls`/`seg` 在配置里引用路径）。
- 初始主责只是当前迭代的协调人，不是永久职责；人员、模块和协作关系可以在 Issue 评论或新 PR 中变更。
- 一个人可以同时参与多个模块，多个成员也可以共同维护一个模块；不设人工标注固定岗位，只登记数据来源、标签格式、版本、划分和质量检查。

## 分支基线（模型组已改为直连 main）

模型组三人（潘宇恒、姜瀚镇、刘浩洋）的改动**直接从最新 `main` 开分支，PR 直接对 `main`**，不再经过中转集成分支。

- 分支名带模块代号：`train/cls-<短名>`（活鱼死鱼二分类）、`train/seg-<短名>`（活鱼实例分割）、`train/underwater-<短名>`（水下数据）；纯文档用 `docs/<短名>`。
- 合并顺序：个人分支 → `main`（仓库维护者合并），中间没有第二层集成分支。
- `model/framework` 已归档只读：不再从它开分支，新工作不要往它推送；历史提交仍可查。
- 改框架（`training/modules/classification/fish_train/{config.py,labels.py,engine/,datasets/}`、`training/modules/classification/tools/`、`training/tests/`）时单独开 PR，写明对另外两个模块的影响，并由框架维护者 review。
- 非模型组的工作同样从 `main` 开分支，规则一致。

## 分支示例

```text
# 模型组：基于 main，分支名带模块代号
train/cls-ras-mortdb-baseline
train/seg-usis10k-baseline
train/underwater-color-jitter
docs/dataset-registry-v2

# 其他模块：基于 main
feat/123-video-upload
docs/125-api-contract
```

## 禁止事项

- 直接推送 `main` 或把多人工作混在一个分支。
- 提交密码、Token、SSH 私钥、用户视频、数据集压缩包或模型权重。
- 没有实验编号、数据集版本或命令结果就声称模型/功能已验证。
- 截图上传前必须遮挡密码、Token、私钥、用户隐私、签名 URL 和内部地址；不能为了截图提交敏感信息。
- 用外部文档平台替代本仓库的需求、设计、实验和工作报告。

详细规则和模板：`docs/team/project-governance.md`、`docs/reports/README.md`、`.github/`。
