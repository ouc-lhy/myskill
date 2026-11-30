# 眼底图预处理流水线

## 为什么眼底图不能直接 resize 就喂模型

一张眼底照的典型结构：

```
┌─────────────────────────┐
│  ╔═══════════════╗      │  ← 四周黑边（矩形画幅 - 圆形视野）
│  ║   视盘 ●      ║      │     通常占 20~30% 面积
│  ║     视杯 ○    ║      │
│  ║               ║      │  ← 圆形视野：真正的图像内容
│  ╚═══════════════╝      │
└─────────────────────────┘
```

三个后果：

1. **黑边浪费分辨率**。2048×2048 的图，实际内容只有中间直径 1600 的圆。直接 resize 到 384，视盘只占几十个像素。
2. **不同设备的黑边比例不同**。模型会把"黑边宽度"学成特征，产生虚假相关性。
3. **光照不均**。同一患者左眼和右眼常因拍摄角度差异亮度不同。

青光眼判读的核心依据是**视杯/视盘比（CDR, cup-to-disc ratio）**——视杯相对视盘扩大。所以预处理的第一优先级是**保住视盘区域的细节**。

---

## 四步流水线

### 步骤 1：检测并裁掉黑边（圆形裁剪）

```python
import cv2
import numpy as np

def crop_circle(img, threshold=7, margin=8):
    """
    裁掉眼底图四周黑边，返回正方形裁剪结果。
    img: BGR, uint8
    threshold: 灰度阈值，低于此值视为黑边
    margin: 裁剪后向外留的像素边距（避免切掉视野边缘）
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 检查黑边占比：有些数据集已裁好，此时不应再裁
    black_ratio = (gray < threshold).mean()
    if black_ratio < 0.05:
        return img

    # 二值化 → 找视野区域
    _, mask = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
    # 形态学闭运算填补视野内的暗区（血管、病灶）
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=3)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

    # 取最大连通域，避免把噪点当成视野
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return img
    cnt = max(contours, key=cv2.contourArea)

    (cx, cy), r = cv2.minEnclosingCircle(cnt)
    cx, cy, r = int(cx), int(cy), int(r) + margin

    h, w = img.shape[:2]
    x0, y0 = max(0, cx - r), max(0, cy - r)
    x1, y1 = min(w, cx + r), min(h, cy + r)
    return img[y0:y1, x0:x1]
```

**关键点**：先算 `black_ratio`，低于 5% 说明图已经裁过了。不加这个判断，会对已裁好的图造成二次伤害（把视野边缘切掉）。

### 步骤 2：转绿通道 + CLAHE

```python
def green_clahe(img, clip_limit=2.0, tile_grid=(8, 8)):
    """
    血管和视盘在绿通道对比度最高，CLAHE 抑制局部过曝。
    """
    g = img[:, :, 1]                                  # BGR → G
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid)
    g = clahe.apply(g)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)
```

**注意**：如果同时要做亮度归一（步骤 3），应在**绿通道**上做，不要先在 RGB 上做完再转——会有色彩信息损失。

### 步骤 3：局部亮度归一（Ben Graham 法）

消除不同设备的照明差异，让血管结构突出。这是 Kaggle 糖尿病视网膜病变竞赛的经典技巧。

```python
def ben_graham(img, sigma=30, alpha=4, beta=-4, gamma=128):
    """
    img = alpha * img - beta * blur(img) + gamma
    sigma 越大，背景估计越平滑；alpha/beta 控制局部对比度增强强度
    """
    blur = cv2.GaussianBlur(img, (0, 0), sigma)
    return cv2.addWeighted(img, alpha, blur, beta, gamma)
```

**参数经验**：

| sigma | 效果 | 适用 |
|---|---|---|
| 10–20 | 增强细血管，噪声也被放大 | 想看微血管 |
| 30（默认） | 平衡 | 通用 |
| 50–80 | 只保留大结构，接近原始 | 想保留整体色调 |

**不要过度使用**。Ben Graham 会显著改变图像统计分布，导致 ImageNet 预训练权重的先验不再匹配。**做法**：训练初期用轻增强（sigma=50），如果验证 AUROC 提升再加码。

### 步骤 4：统一尺寸

```python
def resize_pad(img, size=384):
    """保持长宽比缩放，再居中 padding 到正方形"""
    h, w = img.shape[:2]
    s = size / max(h, w)
    nh, nw = int(h * s), int(w * s)
    img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((size, size, 3), dtype=img.dtype)
    y0, x0 = (size - nh) // 2, (size - nw) // 2
    canvas[y0:y0 + nh, x0:x0 + nw] = img
    return canvas
```

裁剪后本来就是正方形，所以 `resize_pad` 主要用于兜底（有些图检测失败）。

---

## 完整 Dataset 实现

```python
import torch
from torch.utils.data import Dataset
from PIL import Image
from torchvision import transforms

class FundusDataset(Dataset):
    def __init__(self, paths, labels=None, size=384, train=True):
        self.paths = paths
        self.labels = labels
        self.train = train
        self.size = size

        if train:
            self.tf = transforms.Compose([
                transforms.RandomResizedCrop(size, scale=(0.85, 1.0), ratio=(0.95, 1.05)),
                transforms.RandomHorizontalFlip(p=0.5),
                transforms.RandomRotation(12),
                transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.1),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ])
        else:
            self.tf = transforms.Compose([
                transforms.Resize((size, size)),
                transforms.ToTensor(),
                transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
            ])

    def preprocess(self, bgr):
        bgr = crop_circle(bgr)                    # 1. 去黑边
        bgr = green_clahe(bgr)                    # 2. 绿通道 + CLAHE
        bgr = ben_graham(bgr, sigma=50)           # 3. 亮度归一（温和版）
        bgr = resize_pad(bgr, self.size)          # 4. 统一尺寸
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, idx):
        bgr = cv2.imread(self.paths[idx])         # 注意：cv2 读进来是 BGR
        if bgr is None:
            raise FileNotFoundError(self.paths[idx])
        rgb = self.preprocess(bgr)
        img = Image.fromarray(rgb)
        x = self.tf(img)
        if self.labels is None:
            return x, self.paths[idx]
        return x, self.labels[idx]
```

---

## 增强：什么能加，什么不能加

| 增强 | 建议 | 理由 |
|---|---|---|
| RandomHorizontalFlip | ✅ 0.5 | 左右眼镜像在解剖上合理 |
| RandomRotation | ⚠️ ±10–15° | 大角度旋转后视盘位置不自然（正常眼底视盘总在鼻侧） |
| RandomResizedCrop | ⚠️ scale ≥ 0.85 | 裁太狠会切掉视盘，直接毁掉 CDR 信息 |
| ColorJitter | ✅ 亮度/对比度 0.15 | 对应赛题说的"不同光照" |
| RandomVerticalFlip | ❌ | 上下颠倒的眼底图在现实中不存在 |
| 强透视变换 | ❌ | 破坏血管几何结构 |
| Mixup / CutMix | ⚠️ alpha ≤ 0.2 | 极端不均衡下会稀释阳性信号 |

**核心原则**：只加"真实拍摄条件下可能出现"的变异。不均衡任务里，数据的真实多样性比花哨的增广更值钱。

---

## 分辨率怎么选

视盘在原始眼底图中直径约占视野的 1/8 ~ 1/6。如果输入是 384×384，视盘直径约 48–64 像素——**CDR 的判读需要分辨几十像素内的边界**，这个尺度勉强够。224 就很吃力了。

| 分辨率 | T4 单图延迟（ViT-B，含预处理） | 视盘像素 | 建议 |
|---|---|---|---|
| 224 | ~25ms | 28–37 | 不够，除非模型很强 |
| 384 | ~50ms | 48–64 | **推荐起点** |
| 512 | ~80–95ms | 64–85 | 有效但贴近 100ms 上限 |
| 768 | 超标 | — | 不可行 |

**策略**：在 224 上快速试配置（快 3 倍），确定配置后在 384 或 512 上重训。不要一上来就用高分辨率试错，迭代速度会拖死你。

---

## 常见错误

| 错误 | 后果 |
|---|---|
| 用 BGR 直接喂模型（忘了转 RGB） | 通道错位，ImageNet 预训练权重失效，掉 5–10 个点 |
| 训练用 CLAHE、推理忘了 | 分布不一致，线上崩 |
| 对已裁好的图再做圆形裁剪 | 切掉视野边缘，视盘可能被切 |
| Ben Graham 的 sigma 设成 10 | 噪声被放大成结构，模型学错 |
| 用 `INTER_LINEAR` 缩小大图 | 摩尔纹；缩小应用 `INTER_AREA` |
| 增强里有 RandomVerticalFlip | 学到现实中不存在的模式 |
| 预处理在 DataLoader 里用 cv2（多进程） | OpenCV 多线程与 DataLoader worker 冲突，建议 `cv2.setNumThreads(0)` |

最后一条容易踩：在 `worker_init_fn` 里加 `cv2.setNumThreads(0)`，否则多 worker 时性能反而下降甚至死锁。
