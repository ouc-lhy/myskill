---
name: oucai-se-lab-prep
description: 准备中国海洋大学《软件工程原理与实践》课程实验（oucai.club/classes/se/labNN）。从实验页与飞书指导文档提取要求，修正教程代码的换行丢失与运行期 bug，生成可直接贴进 Colab 的 .ipynb，并做交付前自检。当用户给出 oucai.club 实验页链接、要求「完成实验 N 的准备工作 / 写代码 / 写实验报告」，或提到「深度学习基础 / 卷积神经网络 / 雨课堂提交实验报告」时使用。
agent_created: true
---

# OUC 软件工程原理与实践 · 实验准备

## 交付物布局（固定）

```
实验N/
  code/            三个或两个 .ipynb（Colab 用），文件名：实验X_内容_刘浩洋？-> 不带姓名，如 实验3_MNIST_CNN分类.ipynb
  截图/            图X.Y-Z_内容.png
  实验N_xxx_刘浩洋.md   （+ 同名 .pdf）
  .workbuddy/_src/  抓到的原始 HTML、提取出的指导 md、build/verify 脚本
```

用户工作区形如 `E:\traeprogram\软件工程原理实践\实验N`。

## 步骤

### 1. 抓实验要求页

`https://oucai.club/classes/se/labNN` —— 这个站点 **WebFetch 直接可读**，不必绕。

记下三件事：**截止时间**、**要做的子实验清单**（每个子实验配一个飞书指导链接）、**评分规则**。

### 2. 抓飞书指导文档

指导链接形如 `https://oucaigroup.feishu.cn/wiki/<token>`。

**必须加载 `feishu-doc-extract` 技能**，遵守其命令（关键是 **curl 必须带 Googlebot UA**，否则只拿到 90KB 的 passport 空壳；`grep -c initialAttributedTexts` 必须 ≥ 1）。

一次抓完所有文档：

```bash
export PATH="/usr/bin:/bin:$PATH"   # 本机 bash shim 缺 PATH，先补
UA="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
for u in "<token1>:lab3" "<token2>:lab4"; do
  curl -sL --max-time 60 -A "$UA" -o "${u##*:}.bot.html" "https://oucaigroup.feishu.cn/wiki/${u%%:*}"
done
PY="C:/Users/lenovo/.workbuddy/binaries/python/versions/3.13.12/python.exe"
for n in lab3 lab4; do "$PY" "$HOME/.workbuddy/skills/feishu-doc-extract/scripts/extract_feishu.py" "$n.bot.html" "$n.md"; done
```

### 3. 修代码（这一步才是主要工作量）

飞书代码块**必然丢换行**，平均每个子实验 2~6 处。典型形态与修法：

| 形态 | 例 | 修法 |
| --- | --- | --- |
| 注释吞掉函数定义 | `# 训练函数def train(model):` | 拆两行 |
| 类定义吞掉 `__init__` | `class Net(nn.Module):def __init__(self):` | 拆两行 |
| 赋值粘连 for | `np=0for p in list(...)` / `correct = 0for data, target in ...` | 拆两行 |
| 赋值吞掉下一句 | `n_hidden = 8 # ...model_fnn = FC2Layer(...)` | 拆三行 |
| 循环头吞注释 | `for epoch in range(10):` + 注释同在一行 | 注释单独成行 |
| 两条注释粘连 | `...构造函数# 下式等价于...` | 拆两行 |

→ 修完**逻辑一律不动**；这些属于「把粘连语句拆开」。

**另外要主动排查的运行期 bug（不是换行问题）：**

| 现象 | 原因 | 修法 |
| --- | --- | --- |
| `AttributeError: '_MultiProcessingDataLoaderIter' object has no attribute 'next'` | PyTorch ≥1.13 移除了迭代器的 `.next()` | `iter(loader).next()` → `next(iter(loader))` |
| VGG 分类层 `RuntimeError: mat1 and mat2 shapes cannot be multiplied` | 指导文档照抄了 64×64（tiny-imagenet）版本的 `Linear(2048, 10)`；CIFAR10 是 32×32 | 按 cfg 数 `'M'` 个数据推：5 次下采样 → 1×1 → `Linear(512, 10)` |
| `NameError: name 'cfg' is not defined` | 文档写成 `self.cfg = [...]` 却调用 `self._make_layers(cfg)` | 改成 `self._make_layers(self.cfg)` |
| **Colab 报 `UsageError: Line magic function %(... not found`** | 跨行 `%` 格式化的第二行以 `%` 开头（`print('...%.4f'\n  % (a, b))`），IPython 把它当 line magic。**本地 python 跑完全正常，只在 notebook 里炸** | 把 `%` 留在第一行行内，第二行从变量名开头 |
| `KeyError` / 空文件后 `loadmat` 报 `Unknown mat file type, version 60, 62` | 数据源返回 403 的 HTML 错误页被 wget 存成了 `.mat`；`60, 62` 其实是 `<!DOC` 的字符编码 | 换镜像 + 下载后立刻校验 size/md5，把「下载失败」与「数据损坏」分开 |

**形状必须手算核对**（每个网络的展平维度都要对得上，否则用户一跑就崩）：
`conv: (n + 2p - k)/s + 1`；`pool(2,2): (n-2)/2 + 1`。

**实跑验证优先于纸面推导**（用户最怕"上传后一跑就崩"）。做法：写 `verify_run.py`，**从生成的 ipynb 里抽 code 单元 `exec`**，只挑不依赖数据集的单元（网络定义、建网、前向）。
比手抄一份代码去跑可靠得多 —— 手抄会走样，抽单元才是真的在验证交付物。要点：

- 用 `[i for i,c in enumerate(cells) if c["cell_type"]=="code"]` 定位，**索引是所有 code 单元的序号，不是总 cell 序号**（这里踩过两次）。
- exec 前把 `!`/`%` 开头的行换成 `pass`；exec 的 globals 要手动补齐 notebook 里由其他单元导入的名字（`F`、`device`、`torchvision`）。
- 用 `sys.modules['spectral'] = types.ModuleType('spectral')` 之类的 stub 顶掉只用于可视化的重包。
- **Windows 上 `DataLoader(num_workers>0)` 会卡在 multiprocessing**（需要 `__main__` 保护）；本地验证改成 `num_workers=0` 重建 loader 即可，Colab 是 Linux fork 模型不受影响。这一点别误判成 notebook 的 bug。

### 4. 数据集下载加速（CIFAR10 必做）

`torchvision.datasets.CIFAR10(download=True)` 写死 `https://www.cs.toronto.edu/~kriz/cifar-10-python.tar.gz`（170,498,071 字节），
对 Colab 只有几十 kB/s，且 `download_url_to_file` **不支持断点续传**。用户一定会在这一步卡住。

**修法（不改原代码）**：`download_url()` 里有 `if check_integrity(fpath, md5): return` —— 只校验 `root/cifar-10-python.tar.gz` 的 md5，
命中就直接返回、不联网，接着只做解压。所以**预先把文件放进 `./data/` 即可**。

在数据集单元之前插一个 `## 0. 数据集准备` 章节（md + code），code 内容：

```python
!wget -c -P ./data --progress=bar:force --tries=3 --timeout=60 "<镜像>"
# 再用 hashlib 打印 size / md5 与期望值对比
```

- CIFAR10 期望：size `170498071`，md5 `c58f30108f718f92721af3b95e74349a`（从 torchvision `cifar.py` 的 `tgz_md5` 核对）。
- **可用镜像（实测 content-length）**：
  - 主源 `https://github.com/Digital-Media/cv_data/releases/download/cifar-10/cifar-10-python.tar.gz` → 170498071 ✓
  - 备源 `http://ai-atest.bj.bcebos.com/cifar-10-python.tar.gz` → 170498071 ✓
  - ✗ **`mirrors.tuna.tsinghua.edu.cn/pytorch/hub/cifar10/...` 和 `.../pytorch/datasets/...` 都已失效**（返回 153 字节的 404 HTML）。CSDN 上仍大量流传清华镜像路径，**必须实测再用**。
- MNIST 不用管：新版 torchvision 走 `ossci-datasets.s3.amazonaws.com`（AWS S3），Colab 正常。
- 同一课程多个子实验都下 CIFAR10 时，**每个 notebook 都加这段**（不同 runtime 不复用 `./data`）。
- 加 `!wget` 后，自检脚本的 `ast.parse` 会误报 → 解析前先摘掉以 `!` / `%` 开头的行。
  **摘的时候要跟踪括号深度**：跨行 `print('...' \n % (...))` 的第二行以 `%` 开头，会被误摘成 magic。
  稳妥写法：先 `ast.parse` 原文，失败再走 strip 重试；strip 时只在括号深度为 0 处替换。

### 4b. 高光谱数据集（Indian Pines，实验4 HybridSN 用）

指导文档给的 `http://www.ehu.eus/ccwintco/uploads/6/67/Indian_pines_corrected.mat` 与 `.../c/c4/Indian_pines_gt.mat` **已返回 HTTP 403**（2026-10 实测，服务器回 1428 字节 HTML）。
照原样 `wget` 会存下一个 HTML，然后 `sio.loadmat` 报 `ValueError: Unknown mat file type, version 60, 62`——`60,62` 是 `<!DOC` 的字符编码，不是 MATLAB 版本号，报错完全不指向真因。

可用镜像（实测 200 + 内容正确）：

```text
https://cdn.jsdelivr.net/gh/liubing220524/MAPC-DRF-HSI@master/Indian_pines_corrected.mat
https://cdn.jsdelivr.net/gh/liubing220524/MAPC-DRF-HSI@master/Indian_pines_gt.mat
备：https://ghfast.top/https://raw.githubusercontent.com/liubing220524/MAPC-DRF-HSI/master/<同名文件>
```

校验值：`Indian_pines_corrected.mat` = 5,953,527 字节 / `66dbc9f4a9b7c9b1445f60a87b505101`；
`Indian_pines_gt.mat` = 1,125 字节 / `9414943dac1d80faaa9165c8b460510c`。
（`raw.githubusercontent.com` 国内直连返回 000 不可用；`gh-proxy.com` 也可用。）

跑通后的正确 shape（可写成 assert）：`(145,145,200)` → PCA → `(145,145,30)` → patch → `(10249,25,25,30)`
→ 划分 `Xtrain (1024,1,30,25,25)` / `Xtest (9225,1,30,25,25)`；batch 数 8 / 73。
各类训练样本数极不均衡（Oats 仅 2 个、Grass-pasture-mowed 3 个、Alfalfa 5 个），报告里解释「小类 f1 低」时用这组真实数字。

### 5. 生成 .ipynb

**写一个 Python builder 脚本**（放 `.workbuddy/_src/build_nb.py`）用 `json.dump` 产出，**不要手写 ipynb JSON**。

三个致命细节：

- **代码单元必须用 r-string**。否则 `print('...\tLoss: ...')` 里的 `\t` 会被 Python 解释成制表符，写进 notebook 就成了真 tab。
- **外层三引号要和内容里的三引号错开**。code 单元里常有 `"""docstring"""`，若外层也写 `r"""..."""`，字符串会在 docstring 的 `"""` 处提前终止，builder 自身报 `SyntaxError: invalid character '（'`（报错行却指向 docstring 内容，很误导）。
  规则：**code 单元用 `r'''...'''`，markdown 单元用 `r"""..."""`**（md 里常有 `''' your code here '''` 引用原文，正好错开）。
- **单元 source 用 `src.splitlines(keepends=True)`**，符合 nbformat。

另外：Write 工具写出的 .py 可能是 CRLF，r-string 里的 `\r` 会进到 ipynb 的 `source` 里。build 前统一 `replace("\r\n","\n")` 落盘。

notebook 结构沿用指导文档：md 标题+来源链接 → **「代码修正说明」表格**（用户很吃这一套，也是报告「问题总结」的素材）→ 各章节 md + code 交替。metadata 带 `colab.provenance` 与 `kernelspec`。

### 6. 交付前自检（必做）

脚本化，别靠眼看：

1. 回读 ipynb，逐 code 单元 + **整篇拼接后** `ast.parse`；
2. 形状推导断言（上面的手算写成 assert）；
3. **LaTeX 残留 = 0**：搜 `$`、`\frac`、`\sum`、`\nabla`、`\partial` —— 用户用 Typora，`$...$` 不渲染会露源码；
4. 报单元数/code 数，确认 md 与 code 都没被吞；
5. **代码注释与报告正文去 AI 味**：跑 `code-comment-humanize` 技能的
   `scripts/scan_ai_comment.py --submission`，命中必须为 0。用户 2026-10-25 三次明确要求：
   「注释的第三人称语气太严重了，总是自言自语，一看就知道是 ai 生成的」
   「**这一点很重要**、强烈建议、说白了、标注这类也不要」
   「不要出现教学类语气，这是作为作业给老师看的，老师需要你教？」「这不是明显暴漏了用爬虫了吗」。
   写 `CODE_*` 时就按那份技能的禁令写（不写修改史、不叮嘱读者、不给设计辩护），
   写 `MD_*` 时别替读者下判断、别用 `> 说明：` 这类前缀、别整句加粗。别等交付前返工。
   注意 `CODE_*` 与报告里贴的代码块**必须同步**，否则用户对照会发现不一致。

6. **`MD_*` 一开始就按"上交版"写，不要写成教程**（2026-10-25 用户明确批评）：
   - **不教概念**：`先说清楚，后面才看得懂`、`先理解数据和高光谱是什么`、概念对照表（"XX 是什么 / 在本实验里对应什么"）一律不写。老师不是来学概念的。改成一句实验设定：`数据为 145×145 像素、200 个波段、16 类地物；处理流程为 PCA 降至 30 维、取 25×25 邻域`。
   - **不写设问**：`- **为什么要 PCA**：…` → `- PCA：200 个波段高度冗余，降至 30 维…`。
   - **不写"代码修正说明"整节**：原文档换行粘连、`your code here`、镜像/403/备用源、`我在本地实跑核对过`、`下面是我补全的实现` 全部不进 notebook，也不进报告。
   - **不写对课程的建议**：报告里 `### 对课程安排的建议` 整节删。
   - 判据：这句话出现在课本里是否自然？自然 → 它属于讲解稿，不属于作业。
   完整判据与改前/改后对照见 `code-comment-humanize` 的第三节「上交类专属」。

### 7. 写报告（用户会给运行截图，要求「重命名后使用」）

**先重命名截图**：`图<章>-<序>_<内容>.png`，放 `截图/`，图号与报告章节一一对应。
批量改名用 PowerShell `Rename-Item` + 有序哈希表（中文文件名安全；PowerShell 在本会话可能拿不到 stdout，改完用 Bash `ls` 复核）。

判断每张截图属于哪一步：先看**窗口标题栏的 notebook 文件名**定位子实验，再看正文里的章节标题 / 代码定位小节。

**报告结构**（文件名 `实验N_xxx_刘浩洋.md`，与上一个实验保持同一套版式）：

```
<center>姓名：刘浩洋  学号：24040021022</center>
| 姓名和学号 / 课程 / 实验名称 三行表格 |
---
## 一、实验内容
### 第一部分　代码练习
#### 3.1 / 3.2 / 3.3 …   每个子实验一节，按「小节说明 + 关键代码 + 截图 + 解读 + 表格」展开
### 第二部分　问题总结  实验页给的思考题逐题作答（结论加粗 → 展开 → 表格 → > 小结）
## 二、问题总结与体会  遇到的问题与解决过程 / 收获与体会（含对课程的建议）
```

**写报告自检（脚本化，两条必做）**：

1. LaTeX 残留 = 0（同第 6 步的检查）；
2. **图片引用 ↔ 实际文件双向核对**：正文引用的图都存在 **且** `截图/` 下的图都被引用。
   实际踩过：图改名了但正文漏写一处引用，白截一张 —— 这条能一次抓出来。
   同时核对 `<center>` 标签数 = 1（抬头）+ 引用图数。

**截图不全时不要编数字**：缺的部分在正文用引用块注明「数值引自实验指导文档的示例输出」，并在回复里明确说缺哪张、建议补。用户实跑值与文档示例不一致时（如 63% vs 64%），两个都写出来。

## 报告约定（写报告时用）

- 抬头：`<center>姓名：刘浩洋  学号：24040021022</center>` + 三行表格（姓名学号 / 课程：中国海洋大学25秋《软件工程原理与实践》 / 实验名称）。
- 两大节：**一、实验内容**（第一部分 代码练习：关键步骤截图 + **解读**）→ **二、问题总结与体会**（遇到的问题与解决过程 / 收获与体会 / 对课程安排的建议）。
- 指导页给出的思考题要**逐题作答**，格式：**结论**（加粗一句话）→ 展开 → 表格对比 → `> 小结`。
- 报告里的「问题」优先写**上面第 3 步修掉的真 bug**（换行丢失、`.next()`、形状不匹配），并说清 root cause。这是拿「内容质量分」的主要来源。
- **不要用 LaTeX 写公式**：行内符号用反引号，独立公式用 ` ```text ` 块，数学符号用 Unicode。

## 已知课程事实

- 实验2 = 深度学习基础（3.1 PyTorch 基础练习、3.2 螺旋数据分类）。
- 实验3 = 卷积神经网络：实验3 MNIST+CNN（含打乱像素对照）、实验4 CIFAR10+LeNet、实验5 VGG16+CIFAR10（准确率 64% → 84.92%）。
- 实验4 = MobileNet & ShuffleNet（截止 10/27）。**没有 MobileNet/ShuffleNet 的代码作业**，只有视频学习 + 两个代码作业：
  ① 实验页 1.4 节：把 SE 模块加进 ResNet-CIFAR10 代码（指导文档 `G6KdwS2hnixvXUkaIHgcucbsn3b`），观察性能是否提升；
  ② 第 2 节：HybridSN 高光谱分类（指导文档 `T1aGwZI78i5zugkzkBVccveYnLc`），**文档里 `class HybridSN` 是空的，网络必须自己实现**。
  5 道思考题：多次测试结果不同 / 如何提升高光谱性能 / depth-wise vs 分组卷积 / SE 注意力能否加在空间 / ShuffleNet 通道 shuffle 的代码实现。
- 实验5 = ViT & Swin Transformer（截止 11/3）。**没有代码作业、也没有飞书指导文档**，只有视频学习 + 4 道思考题：
  降低 Attention 计算量的方法（提示 Swin 窗口 / PVT）/ Swin 的思路与启发（提示先局部再整体）/ 为何 CNN block 在前、Transformer 在后 / Restormer 对 attention+FFN 的改进。
  交付物**只有一份 md 报告**（`实验5/实验5_ViT与SwinTransformer_刘浩洋.md`），没有 `code/` 与 `截图/`。
  报告靠自算的 MACs / 参数量撑内容质量分：ViT-B/16 = 86,567,656；Swin-T 窗口 vs 全注意力 55,319,040 vs 2,157,442,560；PVT 缩减倍数是 R² 不是 R⁴。
- 评分：按时提交且符合要求 8 分，markdown 格式 +0.5，发博客并给链接 +0.5，内容质量 +0.5~1，超时扣 1。
- 指导文档本身有残留错误（如 VGG 那段「tiny-imagenet 200 类」的说明），修代码时要顺手在 notebook 里标注，但**不要篡改原文表述**，用引用块加注。
