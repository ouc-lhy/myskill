# AUROC / AUPRC 的正确计算与常见错误

## 一、AUROC 到底是什么

### 定义

AUROC = **随机取一个正样本和一个负样本，正样本得分更高的概率**。

等价于 ROC 曲线下面积，也等价于 **Mann–Whitney U 统计量**：

```
AUROC = (U) / (n_pos * n_neg)
```

其中 U 是所有正负样本对里「正样本得分 > 负样本得分」的对数（并列算 0.5）。

### 为什么它对类别比例不敏感

把每个负样本复制 `k` 份。正负对的总数从 `n_pos * n_neg` 变成 `n_pos * (k * n_neg)`，而"正 > 负"的对数也变成 `k` 倍。分子分母同乘 `k`，比值不变。

这就是它适合极度不均衡场景的根本原因，也是**为什么重采样对 AUROC 没有直接帮助**。

### 几何意义

ROC 曲线横轴是 FPR（假阳性率），纵轴是 TPR（= 召回）。每个阈值对应曲线上一个点。

**关键推论**：改变阈值 = 在曲线上滑动，不改变曲线本身。所以：

- 调阈值 → 召回、精确率、F1 全变
- 调阈值 → **AUROC 一点不变**

---

## 二、AUPRC 及其基线

### 定义

PR 曲线下面积。`sklearn` 的 `average_precision_score` 用阶梯积分（更保守，推荐）；`auc(recall, precision)` 用梯形积分（会高估，不推荐）。

### 随机基线 = 阳性率

一个随机打分的分类器，AUPRC ≈ 阳性率。

| 阳性率 | 随机 AUPRC | AUPRC=0.3 意味着 |
|---|---|---|
| 50% | 0.50 | 比随机还差 |
| 10% | 0.10 | 3 倍随机 |
| 1% | 0.01 | 30 倍随机 |
| 0.1% | 0.001 | 300 倍随机 |

**读 AUPRC 必须除以基线**，否则完全没有意义。

### 为什么 AUPRC 不能当主目标

PR 曲线对**阈值敏感**（因为 precision 依赖 TP/FP 的实际计数，而 FP 数量随负样本总数变化）。类别比例一变，AUPRC 就变。所以它不适合跨数据集比较，只适合同一测试集内的二次排序。

---

## 三、正确用法（可直接跑）

```python
import numpy as np
from sklearn.metrics import roc_auc_score, average_precision_score

def evaluate(y_true, y_prob):
    """y_true: 0/1 数组；y_prob: 正类概率"""
    y_true = np.asarray(y_true).astype(int)
    y_prob = np.asarray(y_prob, dtype=np.float64)
    assert y_prob.min() >= 0 and y_prob.max() <= 1, "概率越界"
    assert np.isfinite(y_prob).all(), "存在 NaN/inf"

    return {
        'auroc': roc_auc_score(y_true, y_prob),
        'auprc': average_precision_score(y_true, y_prob),
        'base_auprc': y_true.mean(),
        'n_pos': int(y_true.sum()),
        'n_neg': int((1 - y_true).sum()),
    }
```

### 三条硬规则

1. **传概率，不传 0/1。** `roc_auc_score(y, (p > 0.5).astype(int))` 只会得到几个离散点，AUROC 严重失真。
2. **标签必须是 0/1 整数。** 字符串标签要显式给 `pos_label`，否则 sklearn 可能把正负弄反，AUROC 变成 `1 - 真实值`。
3. **不要在计算前把概率四舍五入或分箱。** 会人为制造大量并列，AUROC 向 0.5 收缩。

---

## 四、置信区间：小样本必然宽

验证集只有几百个阳性时，AUROC 的点估计很不稳。用 bootstrap：

```python
def bootstrap_auroc(y_true, y_prob, n_boot=2000, seed=42, alpha=0.05):
    rng = np.random.default_rng(seed)
    y_true = np.asarray(y_true).astype(int)
    y_prob = np.asarray(y_prob)
    n = len(y_true)
    scores = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        yt, yp = y_true[idx], y_prob[idx]
        if yt.min() == yt.max():        # 采样后只剩一个类，跳过
            continue
        scores.append(roc_auc_score(yt, yp))
    lo, hi = np.percentile(scores, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return float(np.mean(scores)), float(lo), float(hi)
```

**用法**：如果两个模型的 CI 高度重叠，它们的差距很可能是噪声，不要据此做决策。

粗略规律：验证集 500 个阳性时，AUROC 的 95% CI 宽度约 ±0.02；100 个阳性时约 ±0.05。

---

## 五、选模型时的乐观偏差

用同一个验证集反复选模型（试了 20 个配置，挑最好的那个），报告出来的分数是**乐观偏差**的。试的配置越多，偏差越大。

三种缓解方式（按成本排序）：

1. **多 seed 重复**：同一配置跑 3 个 seed，看均值 ± 标准差。标准差 > 0.01 时，配置间的差距不可信。
2. **留出集**：从 train 里再切一小块从没看过的数据，只在最后确认一次。
3. **Nested CV**：内层选超参、外层评估。成本最高，最可靠。

**比赛里的实用做法**：只在 val 上做粗筛（选出 top 3 配置），然后靠**集成这三个**来降低选择带来的方差，而不是死磕"哪个最好"。

---

## 六、集成时的指标计算

### 正确做法：先平均概率，再算 AUROC

```python
ens_prob = np.mean([p1, p2, p3], axis=0)     # 概率平均
ens_auroc = roc_auc_score(y_true, ens_prob)
```

### 错误做法：平均各个模型的 AUROC

```python
# ❌ 无意义
auroc = np.mean([auc1, auc2, auc3])
```

AUROC 不是线性可组合的。两个各 0.85 的模型，平均后可能是 0.88，也可能掉到 0.84——**必须实测**。

### 加权平均优于等权

如果模型强弱差别明显，用带权的：

```python
# 权重 ∝ (auroc - 0.5)，越强权重越大
w = np.array([auc_i - 0.5 for auc_i in aucs])
w = w / w.sum()
ens_prob = np.average([p1, p2, p3], axis=0, weights=w)
```

更严谨的做法是在 val 上用网格搜索或逻辑回归拟合权重（但注意过拟合，参数越少越好）。

### Rank 平均

概率尺度不一致时（比如一个模型输出经过 sigmoid，另一个是 logit），先转成排名再平均：

```python
from scipy.stats import rankdata
ens = np.mean([rankdata(p) / len(p) for p in [p1, p2, p3]], axis=0)
```

排名平均对 AUROC 往往比概率平均更稳，因为 AUROC 本身只看排序。

---

## 七、常见错误清单

| 错误 | 后果 | 修正 |
|---|---|---|
| 用 0/1 预测算 AUROC | 严重失真 | 传概率 |
| `auc(recall, precision)` 算 AUPRC | 高估 3–8 个点 | 用 `average_precision_score` |
| 没看 AUPRC 基线 | 误判好坏 | 除以阳性率 |
| 只在 val 上选模型，不报 CI | 过拟合验证集 | bootstrap + 多 seed |
| 平均各模型 AUROC 当集成结果 | 完全错误 | 平均概率后重算 |
| 提交前把概率 round 到 2 位 | 大量并列，AUROC 下降 | 保留完整精度 |
| 标签顺序反了 | AUROC 变成 1-x | 检查 `y_true.mean()` 是否等于预期的阳性率 |
| 用 loss 做早停 | 选出多数类偏置的模型 | 用 val AUROC 早停 |

---

## 八、快速自检

拿到别人的评估代码时，先跑这三个断言：

```python
assert 0.0 <= auroc <= 1.0
assert abs(y_true.mean() - expected_pos_rate) < 1e-6   # 标签没反
assert y_prob.min() >= 0 and y_prob.max() <= 1          # 是概率不是 logit
```

第三条最容易踩：模型输出 logit 时，`y_prob` 会有负数和 >1 的值。AUROC 对单调变换不变，所以**直接用 logit 算 AUROC 结果一样**——但如果下游要做阈值判断或提交，必须先过 sigmoid。
