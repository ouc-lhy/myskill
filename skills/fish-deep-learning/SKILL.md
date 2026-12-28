---
name: fish-deep-learning
description: Use for fish dataset preparation, live/dead classification, live fish segmentation, underwater data augmentation, YOLO26 training kernel, evaluation, and inference contracts.
---

# Fish 深度学习模块（模型成员加载）

模型成员只需要在必加载的团队规范和文档规范之外加载本 skill，不需要加载前端、后端、测试或部署 skill。

## 分支怎么开（直连 main）

模型组成员的改动**直接从最新 `main` 开分支，PR 直接对 `main`**，不经过任何中转分支。

- 分支名带模块代号：`train/cls-<短名>`（二分类）、`train/seg-<短名>`（分割）、`train/underwater-<短名>`（水下数据）；纯文档用 `docs/<短名>`。
- `model/framework` 已**归档只读**，不再从它开分支，也不要往它推送。
- 禁 force push；确需重写自己的实验分支，在 PR 里说明原因。

完整规则见 `required/fish-project-governance`。

## 模块化与接口化（本 skill 的核心）

**一个功能模块 = 一个主文件夹 = 一套接口**，模块之间通过接口调用，不互相 import：

```text
training/

├─ modules/
│  ├─ classification/         # cls   二分类接口实现
│  ├─ segmentation/           # seg   分割接口实现
│  └─ underwater/             # underwater 水下数据接口（当前只有声明）
└─ control/run.py             # 控制程序：唯一跨模块调度入口
```

四条硬性规则：

1. **模块只暴露 `api.py`**：`MODULE`/`TITLE`/`OWNER`/`TASK` + `describe()`/`load_config()`/`train()`/`evaluate()`/`export()`。模块内部怎么实现、放哪些文件，自己决定。
2. **模块之间不互相 import**：需要跨模块的动作一律由 `training/control/run.py` 调用接口完成；新增模块只在 `MODULES` 注册表加一行。
3. **框架包位于二分类模块内**：`training/modules/classification/fish_train/`（`config.py`、`labels.py`、`engine/`、`datasets/`、`seed.py`、`envinfo.py`）不含业务逻辑，模块不能改；要改单独 PR 并说明对三个模块的影响。
4. **模块之间只通过数据契约协作**：`underwater` 产出数据集版本 + manifest，`cls`/`seg` 在自己配置里引用数据路径（`--override data.root=...`），不复制对方的代码。

## 三个模块与主责

| 代号 | 模块 | 主文件夹 | 主责 | 接口要点 |
|---|---|---|---|---|
| `cls` | 活鱼死鱼二分类 | `training/modules/classification/` | 姜瀚镇 | `task: detect`，基线 `modules/classification/configs/exp-001-ras-mortdb.yaml`；类别级指标、死鱼误报漏报 |
| `seg` | 活鱼实例分割 | `training/modules/segmentation/` | 刘浩洋 | `task: segment`，基线 `modules/segmentation/configs/exp-002-usis10k-seg.yaml`；box+mask 指标、掩码质量 |
| `underwater` | 水下数据 | `training/modules/underwater/` | 潘宇恒 | `task: data`；只有接口声明（`status: not_implemented`），只做清洗/增强/版本，不做训练 |

主责可变（以 Issue/PR 为准）。二分类基线代码和框架内核由刘浩洋提交，历史事实保留；主责变更只影响认领，不改写历史。

## 怎么避免互相覆盖

1. **配置一实验一文件**：`modules/<module>/configs/<cls|seg>-NNN-<名>.yaml`。禁止往别人的 yaml 追加内容；基线在各自 `modules/<module>/configs/`，改动需单独 PR。
2. **结果目录按模块**：`runs/<cls|seg|underwater>/<exp-id>/`，不要写进别人的 run 目录。
3. **实验记录一实验一文件**：`docs/model/EXP-NNN-<短名>.md`，写明模块代号、数据集版本、配置路径、命令和指标。
4. **数据版本只追加**：`docs/datasets/dataset-registry.md` 登记新版本，不改已有条目。
5. **不跨目录改代码**：需要别人配合就在 Issue 里说，由主责改，不要直接 edit 对方文件夹。
6. **框架单独 PR**：动 `modules/classification/fish_train/`、`modules/classification/tools/`、`tests/` 时，一个 PR 只做这一件事，并邀请三个模块主责 review。

## 控制程序用法

```powershell
python training/control/run.py --list
python training/control/run.py --module cls --action describe
python training/control/run.py --module cls --action dry-run
python training/control/run.py --module seg --action train --config training/modules/segmentation/segmentation/configs/exp-002-usis10k-seg.yaml
python training/control/run.py --module cls --action train --override train.epochs=20
python training/control/run.py --module cls --action evaluate --weights runs/cls/exp-001/weights/best.pt
```

控制程序会校验接口完整性：模块缺 `describe`/`train` 等符号、或 `MODULE` 代号与注册表不一致，会直接报错。

## 模块详细设计

- `docs/design/modules/model-image-understanding.md`（总模块与接口化架构）
- `docs/design/modules/live-dead-classification.md`（`cls`）
- `docs/design/modules/live-fish-segmentation.md`（`seg`）
- `docs/design/modules/underwater-data-processing.md`（`underwater`）
- `docs/design/modules/model-training-strategy.md`（框架包与调参规范）
- `docs/design/modules/dead-fish-recognition.md`（历史，已并入 `cls`）

## 数据集和标签

- 优先评估带活鱼/死鱼标签的 RAS-MortDB（二分类基线数据源）；UAV 死鱼数据只作补充；水下掩码数据用于分割；团队自采视频是最终验证来源。
- 标签至少区分 `LIVE`、`SUSPECTED_DEAD`、`UNCERTAIN`；静止、遮挡或跟踪丢失不能直接标成死亡。
- 按视频、池塘或拍摄批次切分 train/val/test，防止相邻帧泄漏。
- 数据下载、清洗、标注、增强和升级都要登记版本、许可证、哈希、统计和工作报告。

## AutoDL 实验

1. Conda `fish-py310`、Python 3.10，记录 GPU、CUDA、PyTorch 和依赖版本。
2. 先跑通固定 seed、固定数据集版本和样例视频的基线（`cls` 的 EXP-001 已建立二分类基线）。
3. 超参与策略实验一次只改一个主要变量，配置单独成文件；跨模块对比要固定其他变量。
4. `underwater` 的增强实验必须与无增强基线对照，并同时报告对二分类和分割指标的影响。
5. 记录指标、推理速度、显存、权重 SHA256 和固定样例；smoke 只能证明链路通，不能当效果结论。

## 推理交付

- 训练和 GPU 推理保留 Python/PyTorch；业务 API、任务编排和前端用 TypeScript。
- 结果契约包含 `schemaVersion`、`jobId`、`attemptId`、`timestampMs`、类别、置信度、坐标、`trackId`、健康状态和大小单位。
- 类别契约固定：`live_fish`=0、`dead_fish`=1，由 `modules/classification/fish_train/labels.py` 统一提供；死鱼**永远不输出掩码**。
- 可变帧率视频用媒体真实时间戳；不能只用 `frameIndex / fps`。
- 没有标定时只输出像素或相对大小；不输出厘米或真实体积。
- 疑似死鱼必须独立颜色并带“疑似/待复核”文案。
- 推理产物按任务和 attempt 独立保存，不覆盖历史结果。

详细内容：`docs/datasets/`、`docs/model/`、`docs/design/model-service-protocol.md`、`docs/design/technical-design.md`。
