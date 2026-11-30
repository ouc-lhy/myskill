# Common Pitfalls for Remote GPU Training

## 1. Windows path handling breaks remote Linux paths

`pathlib.Path` on Windows joins paths with backslashes. When constructing remote paths for SFTP, always use forward-slash strings:

```python
remote = remote_dir.replace("\\", "/").rstrip("/")
```

## 2. Nested single quotes in bash/Python commands

Passing `python -c '...'` through `ssh` through Git Bash frequently fails due to quote nesting. Prefer:
- Writing a script file and uploading it.
- Using heredocs.
- Using the `Server.run()` helper with no embedded shell quotes.

## 3. Python is at a non-standard path

AutoDL/Seetacloud instances typically do not have `python3` on PATH. Use `/root/miniconda3/bin/python` explicitly.

## 4. Missing packages

Always verify `torch`, `numpy`, `PIL`, `matplotlib`, and `sklearn` are importable. Install with conda on the server:

```bash
/root/miniconda3/bin/conda install -y scikit-learn pillow matplotlib numpy
```

## 5. Relative paths inside `.npy` files

Assignment datasets often store paths like `COMP338_Assignment2_Dataset/Training/...` inside `img_list_train.npy`. Resolve them relative to the directory holding the `.npy` file, not relative to `--data-dir`.

## 6. Stopping billing on rented instances

Remind the user to **shutdown/stop** the instance in the rental platform dashboard when finished to avoid extra charges.
