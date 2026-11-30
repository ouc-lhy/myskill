#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
不均衡图像二分类训练模板（timm + AMP + AUROC 早停）。

设计原则:
  - 早停与模型选择一律看验证集 AUROC，不看 loss / accuracy
  - 类别加权默认用 beta=0.5 的开方收窄，而非原始 balanced 权重
  - 默认配置就是"安全基线"，不要一上来改损失函数

数据准备:
    train.csv 内容形如（表头必须存在）:
        image_name,label
        case001.jpg,0
        case002.jpg,1
    图片放在 --train-dir 下，文件名与 csv 对应。

用法:
    python train_template.py --train-csv train.csv --train-dir ./train \
        --val-csv val.csv --val-dir ./val --backbone convnext_base.fb_in22k_ft_in1k \
        --img-size 384 --epochs 20 --out ./runs/exp1

    # 只推理
    python train_template.py --predict-csv test.csv --predict-dir ./test \
        --checkpoint ./runs/exp1/best.pth --out ./submission.csv
"""

import argparse
import csv
import os
import sys

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from sklearn.metrics import roc_auc_score, average_precision_score
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms


if sys.platform == 'win32':
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
    except Exception:
        pass
try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
except Exception:
    pass


# ---------------------------------------------------------------- 数据

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


class CsvImageDataset(Dataset):
    def __init__(self, csv_path, img_dir, img_size=384, train=False, has_label=True):
        self.img_dir = img_dir
        self.names, self.labels = [], []

        with open(csv_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                name = (row.get('image_name') or row.get('Image_name') or '').strip()
                if not name:
                    continue
                self.names.append(name)
                if has_label:
                    self.labels.append(int(float(row['label'])))

        if train:
            self.tf = transforms.Compose([
                # 眼科图建议把 scale 下限提到 0.85，避免裁掉视盘
                transforms.RandomResizedCrop(img_size, scale=(0.85, 1.0), ratio=(0.95, 1.05)),
                transforms.RandomHorizontalFlip(),
                transforms.RandomRotation(12),
                transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.1),
                transforms.ToTensor(),
                transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
            ])
        else:
            self.tf = transforms.Compose([
                transforms.Resize((img_size, img_size)),
                transforms.ToTensor(),
                transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
            ])

    def __len__(self):
        return len(self.names)

    def __getitem__(self, i):
        path = os.path.join(self.img_dir, self.names[i])
        img = Image.open(path).convert('RGB')
        x = self.tf(img)
        if self.labels:
            return x, self.labels[i]
        return x, self.names[i]


# ---------------------------------------------------------------- 损失

def balanced_weights(labels, beta=0.5, cap=20.0):
    """beta<1 收窄权重差距。1% 阳性率: beta=1 是 99:1，beta=0.5 是 10:1。"""
    counts = np.bincount(labels, minlength=2).astype(np.float64)
    n, k = len(labels), 2
    w = n / (k * np.maximum(counts, 1))
    w = np.power(w, beta)
    w = w / w.min()
    return torch.tensor(np.clip(w, 1.0, cap), dtype=torch.float32)


class FocalLoss(nn.Module):
    def __init__(self, alpha=None, gamma=1.0):
        super().__init__()
        self.alpha, self.gamma = alpha, gamma

    def forward(self, logits, target):
        logp = torch.log_softmax(logits, dim=1)
        logpt = logp.gather(1, target.unsqueeze(1)).squeeze(1)
        pt = logpt.exp()
        loss = -((1 - pt) ** self.gamma) * logpt
        if self.alpha is not None:
            loss = self.alpha.to(logits.device).gather(0, target) * loss
        return loss.mean()


# ---------------------------------------------------------------- 训练

@torch.no_grad()
def evaluate(model, loader, device, pos_index=1):
    model.eval()
    ys, ps = [], []
    for x, y in loader:
        x = x.to(device, non_blocking=True)
        with torch.autocast('cuda', dtype=torch.float16, enabled=(device.type == 'cuda')):
            logits = model(x)
        prob = torch.softmax(logits.float(), dim=1)[:, pos_index]
        ys.append(y.numpy())
        ps.append(prob.cpu().numpy())

    y = np.concatenate(ys)
    p = np.concatenate(ps)
    if y.min() == y.max():
        return {'auroc': float('nan'), 'auprc': float('nan'), 'y': y, 'p': p}
    return {
        'auroc': roc_auc_score(y, p),
        'auprc': average_precision_score(y, p),
        'y': y,
        'p': p,
    }


def build_model(backbone, pretrained=True):
    import timm
    return timm.create_model(backbone, pretrained=pretrained, num_classes=2)


def train(args):
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print('device: %s' % device)

    ds_tr = CsvImageDataset(args.train_csv, args.train_dir, args.img_size, train=True)
    ds_va = CsvImageDataset(args.val_csv, args.val_dir, args.img_size, train=False)

    pos_rate = float(np.mean(ds_tr.labels))
    print('训练集 %d 张，阳性率 %.4f%%' % (len(ds_tr), pos_rate * 100))

    dl_tr = DataLoader(ds_tr, batch_size=args.batch_size, shuffle=True,
                       num_workers=args.workers, pin_memory=True, drop_last=True)
    dl_va = DataLoader(ds_va, batch_size=args.batch_size, shuffle=False,
                       num_workers=args.workers, pin_memory=True)

    model = build_model(args.backbone, pretrained=True).to(device)

    weight = balanced_weights(ds_tr.labels, beta=args.weight_beta).to(device)
    print('类别权重 [neg, pos] = %s' % weight.tolist())

    if args.focal_gamma > 0:
        criterion = FocalLoss(alpha=weight if args.weight_beta > 0 else None,
                              gamma=args.focal_gamma)
    else:
        criterion = nn.CrossEntropyLoss(weight=weight if args.weight_beta > 0 else None)

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.wd)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=args.epochs * max(1, len(dl_tr) // args.accum), eta_min=args.lr * 0.01)

    scaler = torch.amp.GradScaler('cuda', enabled=(device.type == 'cuda'))
    best_auroc, best_epoch, bad = -1.0, -1, 0

    os.makedirs(args.out, exist_ok=True)
    ckpt_path = os.path.join(args.out, 'best.pth')

    for ep in range(1, args.epochs + 1):
        model.train()
        optimizer.zero_grad(set_to_none=True)
        running = 0.0

        for step, (x, y) in enumerate(dl_tr):
            x = x.to(device, non_blocking=True)
            y = y.to(device, non_blocking=True)

            with torch.autocast('cuda', dtype=torch.float16, enabled=(device.type == 'cuda')):
                loss = criterion(model(x), y) / args.accum

            scaler.scale(loss).backward()

            if (step + 1) % args.accum == 0:
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)
                scheduler.step()

            running += loss.item() * args.accum

        m = evaluate(model, dl_va, device)
        tag = ''
        if m['auroc'] == m['auroc']:
            if m['auroc'] > best_auroc:
                best_auroc, best_epoch, bad = m['auroc'], ep, 0
                torch.save({
                    'model': model.state_dict(),
                    'backbone': args.backbone,
                    'img_size': args.img_size,
                    'auroc': m['auroc'],
                    'pos_rate': pos_rate,
                }, ckpt_path)
                tag = '  *best*'
            else:
                bad += 1

        print('ep %02d  loss %.4f  AUROC %.4f  AUPRC %.4f (base %.4f)%s'
              % (ep, running / max(1, len(dl_tr)), m['auroc'], m['auprc'],
                 m['y'].mean() if len(m['y']) else float('nan'), tag))

        # 早停看 AUROC，不看 loss
        if args.patience > 0 and bad >= args.patience:
            print('早停于 ep %d（连续 %d 轮 AUROC 未提升）' % (ep, bad))
            break

    print('\n最佳 AUROC %.4f @ ep %d -> %s' % (best_auroc, best_epoch, ckpt_path))
    return ckpt_path


# ---------------------------------------------------------------- 推理

@torch.no_grad()
def predict(args):
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    ckpt = torch.load(args.checkpoint, map_location='cpu', weights_only=False)

    model = build_model(ckpt['backbone'], pretrained=False)
    model.load_state_dict(ckpt['model'])
    model = model.to(device).eval()

    img_size = ckpt.get('img_size', args.img_size)
    ds = CsvImageDataset(args.predict_csv, args.predict_dir, img_size,
                         train=False, has_label=False)
    dl = DataLoader(ds, batch_size=args.batch_size, shuffle=False,
                    num_workers=args.workers, pin_memory=True)

    out_path = os.path.join(args.out, 'submission.csv') if os.path.isdir(args.out) else args.out
    if not out_path.endswith('.csv'):
        os.makedirs(args.out, exist_ok=True)
        out_path = os.path.join(args.out, 'submission.csv')

    n = 0
    with open(out_path, 'w', encoding='utf-8', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['Image_name', 'Probability', 'Pred_Label'])

        for x, names in dl:
            x = x.to(device, non_blocking=True)
            with torch.autocast('cuda', dtype=torch.float16, enabled=(device.type == 'cuda')):
                logits = model(x)
            probs = torch.softmax(logits.float(), dim=1)[:, 1].cpu().numpy()

            for name, p in zip(names, probs):
                p = float(p)
                w.writerow([name, '%.8f' % p, int(p >= 0.5)])
                n += 1

    print('已写出 %d 行 -> %s' % (n, out_path))
    print('下一步: python check_submission.py "%s" --test-dir "%s"'
          % (out_path, args.predict_dir))
    return out_path


# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--train-csv'); ap.add_argument('--train-dir')
    ap.add_argument('--val-csv'); ap.add_argument('--val-dir')
    ap.add_argument('--predict-csv'); ap.add_argument('--predict-dir')
    ap.add_argument('--checkpoint', default=None)
    ap.add_argument('--backbone', default='convnext_base.fb_in22k_ft_in1k')
    ap.add_argument('--img-size', type=int, default=384)
    ap.add_argument('--epochs', type=int, default=20)
    ap.add_argument('--batch-size', type=int, default=8)
    ap.add_argument('--accum', type=int, default=2, help='梯度累积步数')
    ap.add_argument('--lr', type=float, default=2e-4)
    ap.add_argument('--wd', type=float, default=0.05)
    ap.add_argument('--weight-beta', type=float, default=0.5,
                    help='类别权重收窄指数；0=不加权，0.5=开方，1=原始balanced')
    ap.add_argument('--focal-gamma', type=float, default=0.0, help='>0 时改用 Focal Loss')
    ap.add_argument('--patience', type=int, default=5)
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--out', default='./runs/exp1')
    args = ap.parse_args()

    if args.checkpoint:
        predict(args)
    else:
        if not (args.train_csv and args.val_csv):
            ap.error('训练需要 --train-csv 与 --val-csv')
        train(args)


if __name__ == '__main__':
    main()
