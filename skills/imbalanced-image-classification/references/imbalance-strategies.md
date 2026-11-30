# 不均衡处理手段：实现、预期收益、失效条件

## 先明确一件事

**几乎所有"平衡数据"的手段，都不直接提升 AUROC。**

原因：AUROC 只看排序。重加权、重采样改变的是模型学到的决策边界位置，而不是它区分正负样本的能力。

但这不等于它们没用——它们会改变模型**学什么特征**。加权让少数类样本产生更大梯度，可能促使模型注意到细微的病灶特征。收益来自这里，而不是来自"数据变平衡了"。

**预期管理**：把这部分当作 ±0.02 的微调，不要当作翻盘手段。真正的大收益在 backbone、分辨率、集成、数据质量。

---

## 一、类别加权交叉熵（首选，最稳）

### 原理

在 CE 损失里给少数类乘一个系数，让它产生的梯度更大。

```
weight_c = N_total / (n_classes * N_c)      # sklearn 的 "balanced" 模式
```

阳性率 1%、二分类时：`w_pos : w_neg ≈ 99 : 1`。

### 实现

```python
import torch
import torch.nn as nn
import numpy as np

def make_class_weights(labels, beta=1.0, cap=20.0):
    """
    labels: 一维数组，0/1
    beta:   小于 1 时收窄权重差距（推荐 0.5），防止负类判别力被压垮
    cap:    权重上限，避免极端不均衡下的数值爆炸
    """
    counts = np.bincount(labels)
    n, k = len(labels), len(counts)
    w = n / (k * counts)
    # 开方收窄：1% 阳性 → 原始 99 倍，beta=0.5 时变成 10 倍
    w = np.power(w, beta)
    w = w / w.min()          # 归一化，最小权重固定为 1
    w = np.clip(w, 1.0, cap)
    return torch.tensor(w, dtype=torch.float32)


criterion = nn.CrossEntropyLoss(weight=make_class_weights(train_labels, beta=0.5))
```

### 关键参数：beta

原始 balanced 权重在 1% 阳性率下是 99:1，太激进——模型会把大量负类判成正类，损害整体判别力，**AUROC 反而可能下降**。

`beta=0.5`（开方收窄）是实践中更安全的起点：

| beta | 1% 阳性率下的权重比 | 效果 |
|---|---|---|
| 1.0（原始） | 99 : 1 | 召回高，但负类判别力被压垮，AUROC 常降 |
| 0.5（开方） | 10 : 1 | 平衡点，多数情况最优 |
| 0.25 | 3.2 : 1 | 温和，接近不加权 |

**做法**：固定其他配置，只扫 `beta ∈ {0, 0.25, 0.5, 1.0}`，看 val AUROC。通常 0.5 最好，0（不加权）次之，1.0 最差。

### 什么时候无效

- 模型本身容量不足（欠拟合）时，加权毫无意义——先换 backbone。
- 标签本身噪声很大时，加权会放大噪声样本的影响。

---

## 二、Focal Loss（谨慎使用）

### 原理

```
FL(p_t) = -alpha_t * (1 - p_t)^gamma * log(p_t)
```

`(1-p_t)^gamma` 让"已学会的简单样本"权重下降，聚焦难样本。`alpha_t` 是类别权重。

### 实现

```python
class FocalLoss(nn.Module):
    def __init__(self, alpha=None, gamma=2.0, reduction='mean'):
        super().__init__()
        self.alpha = alpha          # tensor([w_neg, w_pos]) 或 None
        self.gamma = gamma
        self.reduction = reduction

    def forward(self, logits, target):
        logp = torch.log_softmax(logits, dim=1)
        logpt = logp.gather(1, target.unsqueeze(1)).squeeze(1)
        pt = logpt.exp()
        loss = -((1 - pt) ** self.gamma) * logpt
        if self.alpha is not None:
            at = self.alpha.to(logits.device).gather(0, target)
            loss = at * loss
        return loss.mean() if self.reduction == 'mean' else loss
```

### 为什么它常被高估

三个原因：

1. **alpha 和 gamma 强耦合**。`alpha=0.25, gamma=2` 是检测任务（RetinaNet）的默认值，直接搬到不均衡分类任务上经常不work。分类任务里 `gamma=2` 往往过激（把所有样本都压成"难样本"），`gamma=0.5~1.0` 更常见。
2. **方差大**。同一组超参换 seed，val AUROC 能差 0.03。在没有多次验证的情况下，你以为的提升可能是噪声。
3. **它解决的"难样本"未必是"少数类"**。Focal 会聚焦所有难样本，包括噪声标签——在医学数据里这会放大标签噪声。

**结论**：只有在 CE + class weight 已经调优、且你有算力做 3 次以上重复实验时，才值得试 Focal。否则跳过。

---

## 三、重采样

### WeightedRandomSampler（过采样少数类）

```python
from torch.utils.data import WeightedRandomSampler
import numpy as np

def make_sampler(labels, power=0.5):
    """power=1.0 完全均衡；power=0 相当于不采样"""
    counts = np.bincount(labels)
    class_w = (1.0 / counts) ** power
    sample_w = class_w[labels]
    return WeightedRandomSampler(
        weights=torch.as_tensor(sample_w, dtype=torch.double),
        num_samples=len(labels),
        replacement=True,
    )
```

**注意**：`power=1.0` 时 1% 的阳性类会被重复约 99 倍 → 严重过拟合同一批图。`power=0.5` 安全得多。

### 与 class weight 的关系

**不要同时用。** 过采样已经让阳性样本出现更多次，再乘类别权重等于加权两次，梯度尺度失控。

选一个：
- 显存/时间紧 → class weight（零额外开销）
- 数据量小、过拟合严重 → 采样（相当于数据层面增广）

### 欠采样多数类

**不推荐**。1% 阳性率下，欠采样到 1:1 意味着丢掉 98% 的负类数据。对 AUROC 通常有害——负类的多样性本身就是判别力的来源。

唯一适用场景：数据量巨大（百万级）且训练时间成为瓶颈时，作为加速手段。

---

## 四、两阶段训练（decoupling）

### 思路

常见现象叫 **"minority collapse"**：不均衡训练时，模型先学到好的特征，然后在训练后期被多数类把分类器压向另一边。

对策：把"学特征"和"学决策边界"分开。

```
阶段 1：普通 CE（或不加权），训到收敛
         ↓
阶段 2：冻结 backbone，只训最后的分类头，
        用类别均衡的子集（或重加权），小学习率跑几个 epoch
```

### 实现要点

```python
# 阶段 2：只放开分类头
for name, p in model.named_parameters():
    p.requires_grad = name.startswith('head') or name.startswith('fc')

opt = torch.optim.SGD(
    filter(lambda p: p.requires_grad, model.parameters()),
    lr=1e-3, momentum=0.9, weight_decay=5e-4,
)
```

分类头的名字随 backbone 而变（timm 里通常是 `head.fc` 或 `head`），先用 `print(model)` 确认。

### 何时值得做

- 你已经有一个训好的 baseline，且观察到「验证 AUROC 在训练中途达到峰值后持续下降」——这是 minority collapse 的典型信号。
- 有富余的训练时间（要多跑一轮）。

### 何时不值得

- 时间紧。这个方法的收益（0 ~ +0.02）低于换 backbone（+0.02 ~ +0.08）。

---

## 五、混合增广在不均衡下的陷阱

Mixup / CutMix 会生成"混合标签"的样本。在极端不均衡时：

- 阳性样本参与混合的概率本来就低（因为它在 batch 里少）。
- 如果按类别比例采样 batch，混合后的样本会进一步稀释阳性信号。

**做法**：如果用 Mixup，把 `alpha` 调小（0.2 而不是 0.8），并确保 batch 内阳性样本数量 ≥ 1。用 `WeightedRandomSampler` 而非顺序采样。

---

## 六、一个必须知道的反直觉事实：校准不改变 AUROC

Temperature scaling、isotonic regression、Platt scaling —— 这些都是**单调变换**。

单调变换保持所有样本对的相对顺序 → **AUROC 完全不变**。

所以：

| 目的 | 校准有用吗 |
|---|---|
| 提升 AUROC | ❌ 完全无用 |
| 让 Probability 有真实概率含义（如"30% 概率患病"） | ✅ 有用 |
| 让 0.5 阈值变成临床合理的工作点 | ✅ 有用 |
| 通过 AUPRC 二次排序 | ❌ 无用（AUPRC 同样只看排序） |

**在 AUROC/AUPRC 排名的比赛里，不要浪费时间做概率校准。** 唯一的例外是赛题额外要求提交"可解释的概率"或做 Brier score 评估。

---

## 七、决策速查表

| 你的情况 | 该做什么 |
|---|---|
| 刚拿到数据，还没 baseline | 什么都不加，先跑通标准 CE |
| baseline AUROC 已不错，想再提 | 换 backbone / 提分辨率 / 集成 |
| 训练曲线显示后期验证 AUROC 下滑 | 试两阶段（冻结 backbone 重训头） |
| 少数类召回过低但 AUROC 尚可 | 什么都别做。这是阈值问题，改阈值即可 |
| 少数类特征是细微病灶，模型学不到 | 提分辨率 + 局部裁剪增强 |
| 数据集小（<2000 张） | 强增强 + 多 fold 集成，别加权 |
| 时间只剩几小时 | 只做集成，别动训练配置 |
