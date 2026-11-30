---
name: vision-backbone-finetune
description: 图像分类模型微调时，不同 backbone（CNN/ViT/自监督）各有原生微调姿势，不能硬塞进通用 CNN 管线。提供零样本可分性选型诊断、各 backbone 官方微调配方（EfficientNet 常规微调、ConvNeXt V2 的 layer-wise lr decay + drop_path、DINOv2 的 CLS token + 分层小 lr、Swin 的输入尺寸硬编码）、timm 权重加载坑（norm/fc_norm 改名）与工程实践（nohup 脱管、output_dir 防覆盖、诊断先行）。当用户要微调/训练图像分类模型、选 backbone、遇到「训练卡住不动/某值天花板/nan 发散」、或做异质模型集成时使用。agent_created: true
---

# Vision Backbone Finetune（图像分类 backbone 微调）

## 核心原则：不硬塞（最重要）

不同 backbone 架构不同，微调姿势也不同。把 A 架构硬塞进为 B 架构写的训练管线，是「训练不动 / 卡住 / nan」的头号根因。

**症状识别**：统一 lr + 统一特征提取方式（如全部 global avg pool）硬塞，会导致模型卡在「预训练特征天花板」——train 集指标在涨、验证集指标纹丝不动（如二分类 AUC 卡在 0.69 附近），或 lr 稍大就 nan 发散。此时先怀疑「硬塞」，不要继续在 lr 上调参。

**各 backbone 原生姿势速查**（详细配方见 `references/backbone-recipes.md`）：

| Backbone | 类型 | 特征提取 | 关键微调技巧 |
|---|---|---|---|
| EfficientNet | CNN | global avg pool | 常规全局 lr 即可，最省心 |
| ConvNeXt / ConvNeXt V2 | CNN | global avg pool | **layer-wise lr decay** + drop_path + wd 0.05 |
| DINOv2 / ViT | Transformer/自监督 | **CLS token**（不是 avg pool） | 分层 lr（backbone 1e-5 / head 5e-4）+ 长 warmup |
| Swin | Transformer | window attention | **输入尺寸硬编码**，喂非原生分辨率会崩 |

## 工作流

1. **选型诊断先行**：先跑零样本可分性（`scripts/diag_zeroshot.py`），别盲训。
2. **按原生姿势搭框架**：为每个 backbone 建独立脚本（不复用其它 backbone 的训练脚本）。
3. **冒烟验证**：验证特征提取方式、优化器分组、前向反向链路，再开完整训练。
4. **小轮数观察**：先跑少量 epoch 确认「爬升曲线」对，再决定是否延长。

## 选型诊断（零样本可分性）

用 `scripts/diag_zeroshot.py` 计算各候选 backbone 的「零样本可分性」= 类间中心距 / 类内散度，不训练任何参数，直接用预训练权重压特征后对比正负样本可分度。

- **口径**：比值越大越适配；<6.5 可筛掉明显不行的候选。
- **关键限制（必要不充分）**：可分性高 ≠ fine-tune 一定能涨。可分性 6.70 的 backbone 照样可能微调失败——那通常是「框架硬塞」问题，不是模型问题。**可作粗筛，不可作最终判决。**

## 权重加载坑（timm）

timm 加载部分自监督模型权重时，权重文件与模型键名对不上：

- `Missing key: fc_norm.*`（模型要、权重无）→ 抛异常，可 try/except 抓到；
- `Unexpected keys: norm.*`（权重有、模型不认）→ **只打警告、静默忽略、不抛异常**，模型带着随机初始化的层继续跑，结果不可信。

修法：不要只靠 try/except。改为「先 `pretrained=False` 拿裸模型 + 下载权重 → 主动检查键名错位 → 改名（如 `norm.* → fc_norm.*`）→ `strict=False` 加载」。

## 工程实践

- **nohup 脱管**：`nohup python train.py ... >> log 2>&1 &`，前台 ssh 跑的训练本地断线会被 SIGHUP 杀掉。
- **output_dir 防覆盖**：每次训练换新 `--output_dir` 名字（v1 → v2 → v3…），同名目录二次训练会永久覆盖旧模型。
- **layer decay 参数名前缀坑**：模型里 backbone 参数名常带 `backbone.` 前缀（`backbone.stem.0.weight`），实现 layer-wise lr decay 的深度解析函数要先剥掉前缀再匹配，否则所有参数落到「最深」档、decay 失效。
- **warmup 单位坑（重大）**：`lr_lambda(step)` 的 `step` 是 epoch 级（`scheduler.step()` 每 epoch 调一次），但 `warmup_steps` 若按 batch 级算（`warmup_epochs × steps_per_epoch`），warmup 会被拉长 steps_per_epoch 倍、lr 全程被压小几千倍。**症状：lr 极小、学得极慢，易被误判为「模型收敛慢」**。修法：warmup_steps / total_steps 统一 epoch 级。诊断：日志里打 `scheduler.get_last_lr()`，若远小于设定 lr 即中招。
- **日志 flush**：训练脚本的 log 函数要 `flush=True`，否则 nohup 重定向到文件时每轮日志滞留缓冲区。
