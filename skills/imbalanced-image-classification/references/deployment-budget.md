# 部署预算反推：T4 16GB / 模型 500MB / 单图 100ms

## 核心原则：先算装不装得下，再决定训什么

顺序反了会白训——花三天训出 ViT-L，交的时候发现 1.1GB 超标，等于白干。

三个约束互相牵制：

```
模型体积 ←── 参数量 ←── backbone 选择
                            ↓
单图延迟 ←── FLOPs + 预处理 ──┘
                            ↓
显存 ←── 分辨率 × batch × 参数量
```

---

## 一、500MB 反推出参数上限

`fp32` 存储下，每个参数 4 字节：

```
500 MiB = 500 × 1024 × 1024 = 524,288,000 bytes
524,288,000 / 4 ≈ 1.31 亿参数
```

**结论：模型参数量上限约 1.3 亿（fp32 保存）。**

⚠️ 注意 `state_dict` 里还有 BatchNorm 的 running stats、位置编码等 buffer，实际占用比纯参数量大 3–5%。所以**把目标定在 1.2 亿以内留余量**。

如果允许 fp16 保存，理论上限翻倍到 2.6 亿，但加载时可能被要求转 fp32 推理——**不要赌，按 fp32 算**。

---

## 二、Backbone 对照表（224 输入）

| 模型 | 参数量 | fp32 体积 | FLOPs | 500MB 内 | T4 延迟（估） |
|---|---|---|---|---|---|
| EfficientNet-B0 | 5.3M | 20 MB | 0.39G | ✅ | ~3 ms |
| EfficientNet-B3 | 12.2M | 47 MB | 1.8G | ✅ | ~7 ms |
| ResNet-50 | 25.6M | 98 MB | 4.1G | ✅ | ~5 ms |
| ConvNeXt-T | 28.6M | 109 MB | 4.5G | ✅ | ~8 ms |
| ConvNeXt-S | 50.2M | 192 MB | 8.7G | ✅ | ~13 ms |
| Swin-B | 87.8M | 335 MB | 15.4G | ✅ | ~22 ms |
| ViT-B/16 | 86.6M | 330 MB | 17.6G | ✅ | ~18 ms |
| ConvNeXt-B | 88.6M | 338 MB | 15.4G | ✅ | ~20 ms |
| ViT-L/16 | 304M | 1160 MB | 61.6G | ❌ | ~60 ms |

**384 输入时，FLOPs 是 224 的 2.94 倍**（`(384/224)²`），延迟大致同比例增长。

**实用选型**：

- **首选**：ConvNeXt-B / Swin-B / ViT-B @384。参数量在 90M 左右，体积 340MB（安全），精度好，延迟 40–60ms。
- **备选**：ConvNeXt-S @384，体积 192MB，延迟约 38ms，还有余量做集成或 TTA。
- **别碰**：ViT-L、ConvNeXt-L、任何 300M+ 的模型——体积直接超标。

---

## 三、100ms 延迟预算怎么花

**最容易犯的错：只算前向传播的 FLOPs，忘了预处理。**

端到端实测的典型构成（一张 2048×2048 的 JPEG，T4）：

| 环节 | 耗时 | 占比 | 说明 |
|---|---|---|---|
| JPEG 解码 | 5–12 ms | 10–15% | PIL 单线程较慢，turbojpeg 可降到 2–3ms |
| 圆形裁剪 + CLAHE | 3–8 ms | 5–10% | cv2 操作，与分辨率相关 |
| resize 到 384 | 3–6 ms | 5–8% | 缩小必须用 `INTER_AREA` |
| 归一化 + ToTensor | 1–3 ms | 2–4% | |
| **前向传播（ViT-B @384）** | **40–55 ms** | **55–65%** | FP16 |
| **合计** | **55–85 ms** | | 留 15–45ms 余量 |

**结论**：384 分辨率的 ViT-B 是安全的（约 70–85ms），512 会贴到边界，224 有大量余量但精度受损。

### 如果延迟超标，按这个顺序优化

1. **换更快的图像解码库**：`turbojpeg` 或 `pillow-simd`。收益 5–8ms，改一行 import。
2. **降分辨率**：512 → 384 省约 40%，代价是 0.01–0.02 AUROC。
3. **简化预处理**：去掉 Ben Graham（它做两次高斯模糊，很贵），只留裁剪 + CLAHE。收益 3–5ms。
4. **FP16 / bf16 推理**：T4 支持 FP16 但**不支持 bf16**（Turing 架构没有 bf16 单元）。用 `torch.autocast('cuda', dtype=torch.float16)`。
5. **INT8 量化**：收益大（2–3 倍）但有精度损失，且 T4 的 INT8 需要 TensorRT 或 `torch.ao.quantization`，工程成本高。**只在其他手段都用完时才考虑。**
6. **模型剪枝**：收益不确定，风险高，最后考虑。

### 不要做的事

- 不要用 `torch.jit.trace` 就以为能加速——T4 上主要瓶颈常在预处理，不在图优化。
- 不要在推理时用多线程 DataLoader 处理单张图——线程开销大于收益。

---

## 四、延迟实测脚本

不要相信论文里的数字，自己测。这个脚本给出端到端分环节耗时：

```python
import time
import torch
import numpy as np

def benchmark(model, sample_batch, warmup=10, iters=50, device='cuda', amp=True):
    """sample_batch: 已预处理好的 tensor，shape (B,3,H,W)"""
    model = model.to(device).eval()
    sample_batch = sample_batch.to(device)

    with torch.no_grad():
        for _ in range(warmup):
            with torch.autocast(device_type='cuda', dtype=torch.float16, enabled=amp):
                model(sample_batch)
        torch.cuda.synchronize()

        times = []
        for _ in range(iters):
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            with torch.autocast(device_type='cuda', dtype=torch.float16, enabled=amp):
                model(sample_batch)
            torch.cuda.synchronize()
            times.append((time.perf_counter() - t0) * 1000)

    times = np.array(times)
    return {
        'mean_ms': float(times.mean()),
        'p50_ms': float(np.percentile(times, 50)),
        'p95_ms': float(np.percentile(times, 95)),
        'per_image_ms': float(times.mean() / sample_batch.shape[0]),
    }
```

**看 p95 而不是 mean**。评测时的延迟要求通常是"不能超",均值达标但 p95 超标一样算失败。

预处理环节单独测：

```python
def benchmark_preprocess(fn, image_path, iters=50):
    t0 = time.perf_counter()
    for _ in range(iters):
        fn(image_path)
    return (time.perf_counter() - t0) / iters * 1000
```

---

## 五、T4 16GB 训练侧的显存策略

T4 只有 16GB 且**不支持 bf16**（用 FP16 + `GradScaler`）。

典型配置的显存占用（384 输入，AMP）：

| Backbone | batch | 显存 | 备注 |
|---|---|---|---|
| ConvNeXt-T | 16 | ~7 GB | 宽松 |
| ConvNeXt-B | 8 | ~11 GB | 可用 |
| ViT-B/16 | 8 | ~12 GB | 接近上限 |
| ViT-B/16 | 16 | OOM | 需 gradient checkpointing |
| Swin-B | 8 | ~13 GB | 紧张 |

### 三条省显存的手段

1. **梯度累积**（首选，零精度损失）：

```python
accum = 4
opt.zero_grad()
for i, (x, y) in enumerate(loader):
    with torch.autocast('cuda', dtype=torch.float16):
        loss = criterion(model(x), y) / accum
    scaler.scale(loss).backward()
    if (i + 1) % accum == 0:
        scaler.step(opt)
        scaler.update()
        opt.zero_grad()
```

有效 batch = `batch_size × accum`。**这比降 batch 更好**，因为 BN 统计量和梯度噪声的等效 batch 保持不变。

2. **梯度检查点**（省 40–60% 显存，慢 20–30%）：

```python
model.set_grad_checkpointing(True)     # timm 支持的模型
```

3. **`torch.backends.cudnn.benchmark = True`**：输入尺寸固定时能提升 10–20% 吞吐。

### 训练时间估算

5 万张训练图，384 输入，batch=8 + 累积 2（有效 16）：

```
每 epoch 步数 ≈ 50000 / 16 ≈ 3125
ViT-B @384 在 T4 上约 0.30 s/step（含数据加载）
→ 约 15 分钟 / epoch
30 epoch ≈ 7.5 小时
```

**这是单模型的成本。** 如果要做 3 fold 集成，就是 22 小时——提前规划算力，别到最后一天才发现跑不完。

---

## 六、推荐配置（平衡精度与约束）

| 项目 | 选择 | 理由 |
|---|---|---|
| Backbone | ConvNeXt-B 或 ViT-B/16（ImageNet-22k 预训练） | 90M 参数，340MB，安全 |
| 输入分辨率 | 384×384 | 视盘够清晰，延迟 70–85ms 安全 |
| 精度 | FP16（AMP） | T4 的 FP16 吞吐是 FP32 的 8 倍 |
| 推理 batch | 1（评测要求端到端） | 不要依赖 batch 摊薄延迟 |
| 集成规模 | 2–3 个 seed | 延迟会乘 N，超过 3 个就超 100ms |
| 量化 | 不做 | INT8 工程成本高、精度有风险 |

⚠️ **集成的延迟陷阱**：3 个模型集成，前向变成 3 倍（45ms → 135ms），直接超标。**解决办法**：

- 只集成 2 个，或
- 用集成但降分辨率到 320（FLOPs 降到 0.69 倍），把这部分预算省回来，或
- 用「知识蒸馏」把集成蒸回单模型（工程量大，时间紧时不做）

**这条最容易被忽略**：验证集上集成 +0.02，提交时因为超延迟被扣分，得不偿失。

---

## 七、自检清单

提交前确认：

- [ ] `sum(p.numel() for p in model.parameters())` × 4 bytes < 480MB
- [ ] 实际保存的 `.pth` 文件 < 500MB（用 `ls -lh` 确认，不是估算）
- [ ] 端到端 p95 延迟 < 100ms（在 T4 上实测，不是 A100 上估的）
- [ ] 推理代码不依赖训练时留下的全局状态
- [ ] `model.eval()` + `torch.no_grad()` 都加了
- [ ] 预处理代码与训练时**逐行一致**（CLAHE 参数、归一化均值都要一致）
- [ ] 不硬编码 CUDA 设备号（评测环境可能是 `cuda:0`，也可能只有 CPU）
- [ ] 不依赖训练集的绝对路径
