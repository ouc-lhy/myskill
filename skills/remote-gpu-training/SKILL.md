---
name: remote-gpu-training
description: Connect to a password-authenticated SSH GPU rental server (AutoDL/Seetacloud), inspect the environment, upload code/data, run PyTorch training, and download outputs. Use when the user provides SSH credentials and asks to create files, run training, or manage experiments on a rented GPU instance.
agent_created: true
---

# Remote GPU Training

## Overview

This skill guides the workflow of training PyTorch models on a rented GPU server accessed via SSH with a password. It covers inspecting the remote environment, uploading code/data via SFTP, running the training script, and downloading the resulting artifacts.

## When to Use

Use this skill when the user:
- Provides SSH credentials (host, port, user, password) for a GPU rental server.
- Asks to create training scripts, upload data, run training, or download results.
- Mentions platforms such as AutoDL, Seetacloud (算力云), 恒源云, Featurize, or any rented RTX/A100 GPU host.

## Workflow

### 1. Establish an SSH/SFTP connection

- Use `paramiko` from the managed Python environment; install it if missing.
- Set `allow_agent=False, look_for_keys=False` to force password auth.
- Use `AutoAddPolicy()` for host keys on first connect.

### 2. Inspect the remote environment

Run a non-interactive command via SSH:

```bash
nvidia-smi | head -20
which python python3
/root/miniconda3/bin/python --version
/root/miniconda3/bin/python -c 'import torch; print(torch.__version__, torch.cuda.is_available())'
```

Common server layouts:
- `Seetacloud/AutoDL`: miniconda3 at `/root/miniconda3/bin/python`, PyTorch usually pre-installed.
- If `python3` is missing, use `/root/miniconda3/bin/python` explicitly.

Install missing packages as needed:

```bash
/root/miniconda3/bin/conda install -y scikit-learn pillow matplotlib numpy
```

### 3. Upload files reliably

- Use SFTP (`paramiko.SFTPClient`).
- Build remote paths as POSIX strings (forward slashes); do not use Windows `pathlib.Path` on the remote side because it produces backslashes.
- Implement `_mkdir_p(sftp, remote_dir)` to create parent directories recursively.
- For many small files, bundle them into a zip locally, upload the single zip, and unzip on the server:

```bash
unzip -q -o dataset_bundle.zip -d /root/cv_assignment
```

### 4. Organize data layout correctly

Assignment datasets often include `img_list_train.npy` and `img_list_test.npy` that store relative paths. Make the data loader resolve these paths relative to the directory containing the `.npy` file, and lay out the server directories to match.

### 5. Run training

Run the training script in the background if it will take more than a few seconds. Capture output with `tee`:

```bash
cd /root/cv/code && /root/miniconda3/bin/python train.py --data-dir /root/cv_assignment/data --epochs 20 --batch-size 16 --output-dir /root/cv/outputs 2>&1 | tee /root/cv/outputs/train.log
```

### 6. Download artifacts

After training, download:
- `summary.json`
- `loss_curves.png`
- `confusion_matrix.png`
- `model_lr*.pt`
- `train.log`

Save them to the local project `outputs/` directory and present them to the user.

## Resources

### scripts/

- `ssh_helper.py` - Paramiko-based SSH/SFTP helper used in this workflow.
- `upload.py` - SFTP upload helper with POSIX path handling and recursive directory creation.

### references/

- `common_pitfalls.md` - Notes on Windows path quoting, relative npy paths, and server layouts.
