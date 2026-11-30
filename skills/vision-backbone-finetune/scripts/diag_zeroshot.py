"""零样本可分性诊断：对比不同 backbone 的 ImageNet 预训练特征，在眼底正/负样本上的区分能力。

思路：不训练任何参数，直接用 timm 预训练 backbone 提特征（global_pool=avg），
计算「类间中心距离 / 类内散度」的比值。比值越高 = 预训练表征对眼底分类越有区分度，
说明这个 backbone + 分辨率 + 预处理的组合「天然适配」；比值低则说明迁移不过去。

对照维度：
  backbone  : efficientnet_b3 / convnext_tiny / convnextv2_tiny / swin_tiny
  image_size: 224 / 448
  preprocess: bg（与正式训练一致）

输出一张 CSV 对照表，一目了然。
"""
import argparse
import numpy as np
import pandas as pd
import torch
import timm
from pathlib import Path
from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def load_img(path, size, preprocess):
    img = Image.open(path).convert("RGB")
    if preprocess == "bg":
        from src.preprocess import ben_graham
        img = ben_graham(img, size)
    else:
        img = img.resize((size, size), Image.BILINEAR)
    arr = np.asarray(img).astype(np.float32)
    arr = np.clip(arr, 0, 255) / 255.0
    arr = (arr - MEAN) / STD
    return torch.from_numpy(arr.transpose(2, 0, 1)).float()


def discrim_ratio(feats, labels):
    """类间中心距离 / 类内散度（越大越可分）。"""
    f = np.asarray(feats, dtype=np.float64)
    y = np.asarray(labels, dtype=np.int64)
    pos = f[y == 1]
    neg = f[y == 0]
    if len(pos) < 2 or len(neg) < 2:
        return float("nan")
    c_pos, c_neg = pos.mean(0), neg.mean(0)
    center_dist = float(np.linalg.norm(c_pos - c_neg))
    s_pos = pos - c_pos
    s_neg = neg - c_neg
    scatter = float(np.sqrt((s_pos ** 2).sum() + (s_neg ** 2).sum()) / max(len(f), 1))
    return center_dist / max(scatter, 1e-12)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--image_root", required=True)
    ap.add_argument("--n_pos", type=int, default=200)
    ap.add_argument("--n_neg", type=int, default=200)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--out", default="diag_zeroshot.csv")
    args = ap.parse_args()

    df = pd.read_csv(args.csv)
    rename = {"Image_name": "image_path", "True_Label": "label", "True_Lable": "label", "Label": "label"}
    df = df.rename(columns=rename)
    df["label"] = pd.to_numeric(df["label"], errors="raise").astype(int)
    root = Path(args.image_root)

    pos = df[df.label == 1].sample(min(args.n_pos, (df.label == 1).sum()), random_state=0)
    neg = df[df.label == 0].sample(min(args.n_neg, (df.label == 0).sum()), random_state=0)
    sub = pd.concat([pos, neg]).reset_index(drop=True)

    backbones = ["efficientnet_b3",
                 "vit_small_patch14_dinov2.lvd142m", "vit_base_patch14_dinov2.lvd142m",
                 "vit_large_patch14_dinov2.lvd142m",
                 "vit_base_patch16_dinov3", "vit_small_patch16_dinov3"]
    # DINOv2 原生 518（fixed_input_size），其他测 224/448。518 单独一行对照。
    sizes = [224, 448]

    rows = []
    device = torch.device(args.device)
    for bb in backbones:
        # DINOv2 用原生 518 测；其余用 224/448
        if "dinov2" in bb:
            size_list = [518]
        else:
            size_list = sizes
        for size in size_list:
            m = None
            try:
                m = timm.create_model(bb, pretrained=True, num_classes=0, global_pool="avg")
            except Exception as e:
                # DINOv2 在 timm 1.0.30 下权重加载报 fc_norm/norm 命名不匹配。
                # 用 strict=False 手动加载：把权重里的 norm.* 改名成 fc_norm.*。
                err = str(e)
                if "fc_norm" in err or "norm" in err:
                    try:
                        m = timm.create_model(bb, pretrained=False, num_classes=0, global_pool="avg")
                        sd_url = m.pretrained_cfg["url"]
                        ckpt = torch.hub.load_state_dict_from_url(
                            sd_url, map_location="cpu", file_name=f"_{bb.split('.')[0]}.pth")
                        remap = {}
                        for k in list(ckpt.keys()):
                            if k.startswith("norm."):
                                remap[k] = "fc_norm." + k[len("norm."):]
                        for old, new in remap.items():
                            ckpt[new] = ckpt.pop(old)
                        m.load_state_dict(ckpt, strict=False)
                    except Exception as e2:
                        rows.append({"backbone": bb, "image_size": size,
                                     "discrim_ratio": float("nan"), "error": f"{err} | remap失败:{e2}"})
                        continue
                else:
                    rows.append({"backbone": bb, "image_size": size, "discrim_ratio": float("nan"), "error": err})
                    continue
            m = m.to(device).eval()
            feats, labels = [], []
            with torch.no_grad():
                for _, r in sub.iterrows():
                    p = root / Path(str(r.image_path)).name
                    if not p.exists():
                        # 扩展名回退
                        stem = p.with_suffix("")
                        cand = None
                        for ext in (".JPG", ".jpg", ".jpeg", ".png", ".PNG"):
                            if stem.with_name(stem.name + ext).exists():
                                cand = stem.with_name(stem.name + ext)
                                break
                        p = cand if cand else p
                    x = load_img(p, size, "bg").unsqueeze(0).to(device)
                    f = m(x)
                    feats.append(f.cpu().numpy().reshape(-1))
                    labels.append(int(r.label))
            ratio = discrim_ratio(feats, labels)
            rows.append({"backbone": bb, "image_size": size, "discrim_ratio": ratio, "error": ""})
            print(f"{bb:20s} size={size:4d}  discrim_ratio={ratio:.6f}")
            del m
            torch.cuda.empty_cache()

    out = pd.DataFrame(rows)
    out.to_csv(args.out, index=False)
    print("\n===== 结果 =====")
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
