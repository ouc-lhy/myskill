# 各 backbone 微调配方（详细）

> 核心教训：每个 backbone 用各自原生姿势，不要硬塞进通用 CNN 管线。

## EfficientNet（CNN，最省心）

- 特征提取：`global_pool="avg"`（CNN 正确姿势）。
- 微调：全局 lr `1e-4`（AdamW），常规 warmup 0~2 轮即可。
- 特点：stem 是普通卷积，对输入分辨率、眼底图分布、不平衡都鲁棒，fine-tune 友好。
- 典型结果：effb3@448 单模型 AUROC 0.985（第 4 轮见顶，之后过拟合）。
- 经验：AUROC 对不平衡不敏感，`pos_weight`/WeightedSampler/focal 主要优化 F2、对排名贡献小，别当重点。

## ConvNeXt / ConvNeXt V2（CNN + GRN）

- 特征提取：`global_pool="avg"`（CNN 正确姿势，非 CLS token）。
- **核心技巧 = layer-wise lr decay**（浅层小 lr 保护预训练特征、深层大 lr），这是官方 fine-tune 的关键，漏掉必失败。

官方 fine-tune 配方（facebookresearch/ConvNeXt-V2，`blr` 为 base lr，配合 batch 256 线性缩放）：

| 参数 | Tiny | Base |
|---|---|---|
| blr | 8e-4 | 6.25e-4 |
| epochs | 300 | 100 |
| warmup_epochs | 40 | 20 |
| layer_decay_type | single | group |
| layer_decay | 0.9 | 0.6 |
| weight_decay | 0.05 | 0.05 |
| drop_path | 0.2 | 0.1 |

单卡 bs=8 缩放：`实际 lr ≈ blr × batch_size / 256`（8e-4 × 8/256 ≈ 2.5e-5）。配合 layer_decay 0.9 时，浅层 lr 更低（最浅层 ≈ base × 0.9^(层数-1)）。

失败症状（硬塞版）：
- 统一 lr 1e-4/2e-4 → 卡「预训练天花板」不学；3e-4 → nan 发散。三条路堵死 = 无 layer decay 的典型死法。

实现要点：
- layer depth 解析要先剥掉 `backbone.` 参数名前缀（`backbone.stem.0.weight`）。
- bias / norm 层免 weight_decay（官方 no_weight_decay_list）。
- head（分类头）单独用大 lr（如 5e-4），与 backbone 分层。

## DINOv2（ViT，自监督）

- **特征提取 = CLS token**（`forward_features` 输出取 `[:, 0]` 再过 `fc_norm`），**不是** `global_pool="avg"`。用 avg pool 平均所有 patch token 会污染特征，是「卡 0.695」的根因。
- 分层 lr：backbone `1e-5`（极低）/ head `5e-4`（高），head 无 weight_decay。
- warmup：`10` epochs（自监督权重需长 warmup 稳住）。
- 权重加载：timm 的 DINOv2（`*.lvd142m`）有 `norm/fc_norm` 键名错位，需主动改名加载（见 SKILL.md 权重加载坑）。
- 原生输入：`vit_small_patch14_dinov2.lvd142m` 是 518×518（patch14，518÷14=37 整除），`fixed_input_size=true`。
- 参考：facebookresearch/dinov2 LinearClassifier + cm090999/dinoret（CFP 彩色眼底图专用）。
- 经验：DINO 收敛慢（50 轮 0.947 → 200 轮 0.975），长训有真实收益；但单模型天花板低于 CNN，价值在「异质集成」。

## Swin（Transformer，window attention）

- **输入尺寸硬编码**：模型名 `swin_tiny_patch4_window7_224` 里的 224 是锁死输入，喂非 224 分辨率直接 `AssertionError`。
- 正确模型名：`swin_tiny_patch4_window7_224`（不是 `swin_tiny`）。
- 对高分辨率眼底图不友好：降回 224 会丢细节、表征反而更差。

## 异质集成（终极手段）

- 单模型到顶后，用「特征来源完全不同」的模型做概率平均（如 CNN + Transformer/自监督）。
- 前提：两个模型都要单独训好；同架构同 seed 的模型相关性高（>0.8），集成几乎不涨分。
- 判断依据：两个模型预测概率的相关系数越低，集成收益越大。
