---
name: win-desktop-auto-capture
description: 在 Windows 上全自动接管鼠标键盘操作桌面程序（SSMS、VS Code 终端、记事本、聊天客户端、任意 GUI），在执行每一步的关键位置自动截图，并把截图裁成报告可用尺寸，最后生成实验报告。也覆盖另一条路：不激活窗口、不抢焦点，用程序自己的接口（浏览器 DevTools 协议、COM、无头截图）在后台把页面/文档跑出来并出图。当用户说「全自动完成某实验/作业并截图」「自动跑这些题然后截图写报告」「不想手动复制粘贴截图」「帮我把操作跑一遍并留下截图」「打开某个软件点几下/输入内容/发一条消息」「不激活窗口截图」「后台打开网页截图」「别抢我焦点」时使用。关键词：自动截图、接管鼠标键盘、UI 自动化、启动应用、实验报告自动生成、PrintWindow、批量截图、SSMS 自动执行、自动点按钮、点击没反应、后台截图、不激活、无头浏览器、headless、CDP、DevTools 协议、遮蔽截图。
---

# Windows 桌面任务：自动操作 + 关键处截图 + 报告生成

两条路线，先选路线再动手：

- **前台模式**（本文件的主体）：模拟鼠标键盘，什么 GUI 都能操作，代价是必须把窗口抢到前台。
- **后台模式**（见「第二条路线：不激活窗口」）：另起同类进程、走程序自己的接口，完全不碰窗口，代价是只对带接口的程序有效。

已在一个真实场景验证过：驱动 SSMS 自动执行 24 条 SQL 并逐条截图，裁剪成与手工截图同尺寸的局部图，用于数据库实验报告。

## 什么时候用

- 用户已完成一部分任务，剩下的「不想手动一条条复制粘贴再截图」。
- 任务是**在 GUI 程序里反复做同一套动作**（输入文本 → 按执行 → 看结果 → 截图）。
- 交付物是**带截图的实验报告/作业报告**。

不适用：纯命令行批处理（那是普通 bash 脚本的事）、没有 GUI 的程序、需要人判断中间结果的探索性操作。

## 核心判断：前台模式里必须驱动 GUI

报告要求「输入原文 + 执行结果」出现在同一张图里，意味着**屏幕上必须真的有一个窗口显示它**。后台执行（如 pyodbc 直接跑 SQL）不会产生任何可视化结果，就没有可截的东西。

所以架构是：

```
蓝图 JSON（任务清单） → runner.py → winui.py（按键 + 截图） → 裁剪 → 报告骨架
```

如果是「验证逻辑对不对」而不是「要截图」，直接用对应的后台接口，别用这套。

## 第二条路线：不激活窗口（后台模式）

上面那套是**前台模式**：靠模拟输入驱动，每一步都要把窗口抢到前台。如果用户的诉求是
「别打扰我正在用的窗口」「后台跑完给我张图」，前台模式从第一步就不合适。

这种情况换**后台模式**：另起一个同类进程，用程序自己的接口干活，截图由接口出。

| | 前台模式 | 后台模式 |
|---|---|---|
| 驱动方式 | `keybd_event` + 鼠标点击 | 程序自己的协议（CDP / COM / CLI） |
| 窗口状态 | 必须在前台 | 完全不碰窗口 |
| 能截被遮挡的窗口 | 能（PrintWindow） | 能（渲染进程直接出图） |
| 适用程序 | 任意 GUI | 只有带接口的程序 |
| 操作的是用户那个窗口吗 | 是 | **不是**，是另开的副本 |

判据一句话：**要「用户屏幕上那个窗口」里的东西 → 前台模式；只要「这个程序能产出的结果」→ 后台模式。**

### 先记住这条实测：别指望 PostMessage 操作 Chromium

Windows 把真实输入（`SendInput` / `keybd_event`）只投给**前台窗口**，没有「投给指定窗口」的开关。
绕过它的唯一办法是直接发窗口消息，但只有传统 Win32 控件认：

- 记事本的 `WM_SETTEXT`、SSMS 的结果表格 —— 认
- Edge / Chrome / Electron / WebView2 / UWP —— **不认**

实测：向 Edge 主窗口 `PostMessage` 了 `F6`（聚焦地址栏）再逐个 `WM_CHAR` 打 `bilibili.com`，
地址栏像素变化 **0.0000%**，前台窗口全程没变。Chromium 的文字输入走渲染进程的真实事件管线，
合成消息在窗口过程那层就被丢了。所以「对浏览器不激活还能操作」只剩走它的调试协议一条路。

### 有接口的程序怎么开

| 类型 | 接口 | 打开方式 |
|---|---|---|
| Chromium 浏览器 | CDP | `--remote-debugging-port=9222` |
| Electron 应用 | CDP（多数认） | 同上，个别应用会过滤参数 |
| Tauri / WebView2 | CDP（底层是 WebView2） | 先设 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=9222` |
| Firefox | 不是 CDP | WebDriver BiDi（`--marionette`）或 `firefox --screenshot` |
| Office / WPS | COM | `New-Object -ComObject Excel.Application`，`Visible=$false` 照样算、照样导出图 |
| Android | adb | `adb exec-out screencap -p`、`adb shell input tap` |
| 传统 Win32 | 窗口消息 / UIA | `WM_SETTEXT`、`InvokePattern`；没有协议，只能这么办 |

`scripts/cdp_shot.py` 把浏览器这条路封好了，只依赖标准库（WebSocket 客户端是手写的，不用装包）：

```bash
python scripts/cdp_shot.py shot out.png "https://example.com"
python scripts/cdp_shot.py shot out.png "https://search.bilibili.com/all?keyword=XXX" --wait ".video-list" --delay 1.5
python scripts/cdp_shot.py shot out.png "https://example.com" --full        # 整页长图
python scripts/cdp_shot.py shot out.png "https://example.com" --js-file act.js
python scripts/cdp_shot.py eval "document.title" --url "https://example.com"
```

实现上有四个坑，改脚本前先知道：

- **端口别写死 9222**。用 `--remote-debugging-port=0` 让系统分配，真实端口去读 profile 目录下的 `DevToolsActivePort`；固定端口会撞上别的实例，也会被上次没退干净的进程占住。
- **`DevToolsActivePort` 落盘早于 HTTP 端点就绪**。刚启动那一两百毫秒里连 `/json/list` 会被直接重置，必须吞异常重试，否则报 `WinError 10054`。
- **中文参数会被 GBK 控制台打坏**。JS 里的中文走 `--js-file` 读 UTF-8 文件，别塞命令行。
- 截图用 `Page.captureScreenshot`，拿的是渲染结果而不是屏幕像素，所以被遮挡、被最小化都不影响。

### 后台模式的三个边界，用之前先讲清

1. **不是同一个窗口。** 副本里没有用户当前的标签页、滚动位置、打了一半的表单。
2. **新 profile 没有登录态。** 实测截 bilibili 搜索结果页拿到的是未登录版（右上角「登录」）。要登录态就把 profile 复制出来指给 `--profile`，但新版 Chromium 的 Cookie 有应用绑定加密，能不能解取决于版本，别承诺。
3. **单实例程序开不了副本。** 微信、QQ 这类一启动就唤起已有进程，这条路直接失效。

`--headless=new` 不产生任何窗口，是首选；`--show` 是「有窗口但挪到屏幕外」，
实测启动瞬间前台仍会变成无标题的过渡窗口、退出后恢复——要绝对不碰焦点就用无头。

验收「没打扰」的办法只有一条：启动前后各读一次 `GetForegroundWindow`，句柄必须一致。
再顺手按 z 序算一下目标窗口的遮挡率——遮挡 100% 还能出图，才说明拿的确实是渲染结果，
不是屏幕像素。

## 第 0 步：把目标程序启动起来、弄到前台

任务经常是「打开某个软件，点几下，输入点东西」。这一步看着最简单，翻车率最高。

### 先探，再启，最后才考虑重启

```
Get-Process <名字>                     有没有在跑
python scripts/winui.py list           有没有窗口（只列可见的）
```

`list` 没有不等于没开——很多应用启动后缩在托盘，主窗口是隐藏的。枚举隐藏窗口：

```powershell
# 拿到 pid 后，用 EnumWindows + GetWindowTextW + IsWindowVisible 逐个打印
# 输出会形如  21220|10488480|hid|Chrome_WidgetWin_1|WorkBuddy
```

拿到 hwnd 后 `ShowWindow(hwnd, SW_RESTORE)` 就能把它弄出来。

### 不要用「杀掉重启」来解决任何问题

这是本技能最贵的一条教训。杀进程看起来能重置状态，代价往往是：

- **僵尸进程**。进程被杀到一半卡住，`tasklist` 里还在（68 KB、状态 `Unknown`），
  `Get-Process -Id` 报「找不到进程」，`Stop-Process` / `taskkill /F` / WMI `Terminate`
  全部返回「拒绝访问」，**连提权都杀不掉**。
- **单实例锁**。僵尸占着锁，之后每次启动都在初始化之前退出：不写日志、不出窗口、
  退出码 0。想验证这一点，看它自己的 startup 日志目录有没有**新文件**——没有新文件
  就说明进程死在日志初始化之前。
- **恢复只能重启机器**。这不是理论，是实测：一个 11 月 18 日留下的僵尸，
  让整个应用彻底打不开，直到重启电脑。

正确的顺序是：先看窗口在不在 → 在就还原/激活 → 不在才 `Start-Process`。

### 强拉出来的隐藏窗口可能是全黑的

`ShowWindow` 能把隐藏窗口显示出来，但一个从未在前台显示过的 Chromium 窗口
可能只有外框、内容区全黑，PrintWindow 和屏幕抓图都拿到黑图。这是渲染没初始化，
不是截图方法的问题。遇到黑图先别怀疑代码，按上面那条走——用应用自己的方式唤起窗口
（托盘图标、命令行参数、URL 协议），而不是强拉。

### 启动时的三个细节

```powershell
Start-Process 'F:\App\App.exe' -WorkingDirectory 'F:\App'   # 工作目录要设成应用自己的
```

- **带 `-WorkingDirectory`**。有些 Electron 应用按相对路径加载资源，从别处启动会起不来。
- **启动后等**。冷启动 10–25 秒是常态，别 3 秒看不到窗口就下结论。
- **查注册表协议**。`HKCR\<app>\shell\open\command` 能告诉你官方的唤起方式，
  某些应用只有走协议才会把窗口建出来。

### 直接从工具进程里 spawn，进程会 exit 0 静默死掉

实测哔哩哔哩桌面端（Electron 1.17.1）：`Start-Process` 返回成功、`Popen` 拿到 pid，
14 秒后 `ExitCode=0`，stdout/stderr 全空，`Roaming\<app>` 日志目录没有一条新写入，
`tasklist` 查不到、也没有单实例锁文件。不是崩溃，是进程建出来就终止了。

用 notepad 做同样的启动能正常存活，所以不是这台机器的通用调用通道坏了。

判据：**对照组能起、目标应用 exit 0 且无任何日志写入** → 问题在进程树的继承限制，
不在应用。Electron 要拉 GPU / renderer / utility 一串子进程，受限时主进程自己退出。

绕法：让 explorer 替你启动，进程就不在工具进程树里。

```powershell
Start-Process -FilePath "explorer.exe" -ArgumentList "`"D:\Program Files\bilibili\哔哩哔哩.exe`""
```

调用后等 8 秒，`winui.py list` 能看到目标标题就说明起来了。这条也解释了为什么
「同一个 exe 手动双击能开、脚本调就打不开」。

### 输入类操作：先最大化并稳定，再点输入框

`send_text(maximize=True)` 内部会先 `bring_front` 最大化，窗口一重排，之前点好的
输入框焦点就丢了，粘贴打在空气上。顺序必须是：

1. `bring_front(hwnd, maximize=True)` → 等 1 秒
2. 按**最大化后**的截图重新量输入框坐标 → `click_png`
3. `send_text(..., maximize=False)`，不要再改窗口尺寸

## 快速上手（四步）

脚本在 `scripts/`，全部只依赖标准库 + Pillow。

### 1. 探明目标窗口

```bash
python scripts/winui.py list
```

列出所有可见窗口的句柄、位置尺寸、类名、标题。找到目标程序**标题里的稳定关键字**（不要用类名——Electron/WPF 应用的类名是随机 GUID）。

### 2. 校准裁剪色

```bash
python scripts/runner.py probe 蓝图.json
```

只截一张当前整窗图，存为 `_probe.png`。用取色器在这张图上量三个颜色写进蓝图的 `crop` 字段：

| 字段 | 量哪里 | 作用 |
|---|---|---|
| `frame` | 窗口外框/标题栏底色 | 确定边框宽度、状态栏上沿 |
| `band` | 内容区顶部那条标签栏底色 | **裁切起点**，决定菜单栏/工具栏是否被裁掉 |
| `gutter` | 内容区左侧的分隔线颜色 | 定位左侧面板边界 |

`band` 是最关键的一个。第一版裁剪切到菜单栏，就是因为起点取成了「边框结束处」而不是「标签栏第一行」。判断标准：**看用户手工截的图，首行是什么，就从那开始**。

不知道量的颜色就都留空，退化为只裁掉最外面的边框（`auto_trim` 会跳过缺失项）。

### 3. 写蓝图

```json
{
  "window": { "title": "SQL Server Management Studio" },
  "app": "ssms",
  "outdir": "截图",
  "wait": 2.0,
  "maximize": false,
  "tasks": [
    {
      "file": "4-1-(2)_主键重复",
      "desc": "四-1 第(2) 重复主键插入",
      "section": "三、实验内容一：实体完整性",
      "input": "USE school; GO INSERT ...",
      "code": "INSERT Stu_Union VALUES (...);",
      "note": "主键唯一性被违反，报 2627。"
    }
  ]
}
```

| 字段 | 说明 |
|---|---|
| `window.title` | 标题关键字，不区分大小写 |
| `window.class` | 类名关键字，适合标题会变的程序（见下） |
| `app` | `ssms` / `vscode` / `notepad` / `raw`，决定按键序列与默认裁剪色 |
| `wait` | 每条任务执行后等几秒（慢查询要加） |
| `maximize` | 是否把窗口最大化再截。**默认 false**：报告截图要窗口原始尺寸，全屏会把内容拉得太散；只有当内容显示不全时才设 true |
| `tasks[].file` | 截图文件名（不含扩展名），也是报告里的图名 |
| `tasks[].desc` | 题干，报告里当小节标题 |
| `tasks[].section` | 归属章节，值变化就开新章；不写归到默认章节 |
| `tasks[].input` | **实际发送给程序的内容**，需自带幂等守卫 |
| `tasks[].code` | **报告里展示的代码**，可与 input 不同（见下） |
| `tasks[].note` | 报告里图下的一段说明 |

**`title` 还是 `class`**：优先用 `title`，但要注意它可能随界面语言、当前打开的文件变化。实测踩过：中文系统上记事本标题是 `无标题 - Notepad`（英文），按「记事本」搜不到；这种情况下用 `window.class: "Notepad"` 更稳。选之前先跑 `winui.py list` 看清实际值。

完整示例见 `references/blueprint.example.json`。

**为什么要有 `input` 和 `code` 两个字段**：跑脚本要能重复执行，所以 `input` 里得塞 `IF OBJECT_ID(...) DROP ...` 这类守卫；但报告里展示这些守卫很难看，且不是题目的原貌。`code` 就是给报告用的干净版本。

先看清单再跑：

```bash
python scripts/runner.py plan 蓝图.json
```

### 4. 跑 + 生成报告

```bash
python scripts/runner.py run  蓝图.json          # 全部
python scripts/runner.py run  蓝图.json --from 5  # 从第 5 条接着跑
python scripts/runner.py cap  蓝图.json 3         # 只跑第 3 条（调试用）
```

```bash
python scripts/build_report.py 蓝图.json 报告.md \
    --title "数据库系统原理 实验四 实验报告" \
    --name 刘浩洋 --sid 24040021022 --date "2026 年 11 月 18 日"
```

生成的是**骨架**：目的/环境/内容/体会四部分框架 + 每题题干、代码块、图片、note，其余留 TODO。正文的机制说明由模型补写，脚本不猜。

## 关键技术点（改脚本前必须知道）

### 截图用 PrintWindow，不用屏幕拷贝

```python
user32.PrintWindow(hwnd, hdc_mem, 2)   # 第三个参数 2 = PW_RENDERFULLCONTENT
```

普通屏幕拷贝（`ImageGrab.grab` / `BitBlt` 屏 DC）要求窗口在最前，被遮挡就截到遮挡物。`PrintWindow` 让窗口自己往内存 DC 绘制，遮挡了也能截。

**那个 `2` 不能省**。默认参数下 WPF/Chromium 自绘窗口只画非客户区，编辑器区域全白。

**UWP / WinUI3 是例外**：内容由 DirectComposition 合成、不响应 `WM_PRINT`，截出来只有外框和骨架
（实测「设置」窗口整片空白，2536×1432 的图只有 13 KB）。这类窗口没有通用后台截图办法，
要么屏幕抓图（要求它在前台），要么改用应用自己的接口。

取像素时注意两点：

- `Image.frombuffer('RGBA', ..., 'raw', 'BGRA', 0, 1)` —— DIB 是 **BGRA** 顺序，写 RGB 会蓝红互换。
- `biHeight = -h` —— 负数表示 top-down，否则图上下颠倒。

**GDI 对象必须显式释放**（`DeleteObject` / `DeleteDC` / `ReleaseDC`）。进程句柄配额只有 1 万个，泄漏几十次后截图开始失败，且报错信息完全不指向根因。

### 按键用 keybd_event，不用 SendInput

`SendInput` 要求按位精确的 `INPUT` 结构体数组，`sizeof` 在 32/64 位下不同，Python 里手工构造很容易算错偏移，表现为 **error 87（参数错误）**。`keybd_event` 只吃四个整数参数，不会踩这个坑。

### 剪贴板写入必须 GMEM_MOVEABLE

```python
h = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)   # 0x0002
```

固定内存（`GMEM_FIXED`）会让 `SetClipboardData` 失败。另外 `GlobalAlloc` / `GlobalLock` 的 `restype` 要显式设成 `c_void_p`，否则 64 位下句柄被截成 32 位 int，报 `OverflowError`。

### 窗口最小化时的哨兵值

最小化状态下 `GetWindowRect` 返回 `(-32000, -32000, 237, 39)`。这是 Windows 的「已最小化」标记，不是真实坐标。

**后果**：任何「按尺寸过滤窗口」的代码（如 `if rect[2] < 300: continue`）都会把最小化的目标窗口漏掉，表现为「明明开着却找不到窗口」。截图前必须先 `ShowWindow(hwnd, SW_MAXIMIZE)`。

### DPI 感知

不声明 DPI 感知时，高缩放屏（150%/200%）上 `GetWindowRect` 返回虚拟坐标，与实际像素对不上，截图缺一块、点击错位。

```python
ctypes.windll.shcore.SetProcessDpiAwareness(2)
```

`click_rel` 里的坐标还要按 `GetDpiForWindow` 换算。

### 截图上的像素坐标 ≠ `click_rel` 的坐标

这一条单独列出来，因为它让整轮操作全部点空，而且现象很有迷惑性——点了没反应，
或者点到了隔壁控件（实测：点「输入框」点到了侧栏「项目」，整个视图被切走）。

两套坐标系：

| 来源 | 单位 | 150% 缩放下 |
|---|---|---|
| `capture()` 出来的 png | 物理像素 | 2250×1425 |
| `GetWindowRect` | 物理像素 | 同窗口 2250×1425 |
| `click_rel(cx, cy)` 的参数 | 96 DPI 的 CSS 像素 | 1500×950 |

换算只有一句：**`css = 截图像素 × 96 / dpi`**。按截图量出来就直接用新函数：

```python
winui.click_png(hwnd, 1061, 721)   # 截图上量的点，内部自动折成 CSS
```

症状对照：点击系统性偏左偏上一截 → 就是没除以缩放倍数。

### 点击前必须确认窗口真的在前台

`SetForegroundWindow` 从后台进程调用时经常**返回成功但不生效**。实测第一次点击
被「激活窗口」吃掉，前台从浏览器切到了目标程序，但界面一点没动。

```python
user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0002 | 0x0001)  # HWND_TOPMOST，不移动不缩放
user32.SetForegroundWindow(hwnd)
assert winui.is_foreground(hwnd)      # 校验，别信返回值
```

`WindowFromPoint` 在 Chromium 上会返回子窗口（类名 `Chrome Legacy Window`），
这不代表点错了地方，用 `GetAncestor(hwnd, GA_ROOT)` 看根窗口是不是目标即可。

### 每一步都验证「有没有生效」

UI 自动化最大的浪费是：一步没生效，后面九步全打在空气上，最后才发现。

```python
h1 = winui.shot_sha1(hwnd, 'step1.png')
winui.click_png(hwnd, 202, 158)
h2 = winui.shot_sha1(hwnd, 'step2.png')
assert h1 != h2, '界面没变化：没点到，或者点击被别的窗口吃了'
```

sha1 相同就是没生效。相同的时候按这个顺序查：前台是不是它 → 坐标是不是 CSS →
窗口有没有被别的东西盖住。

**注意 PrintWindow 也会返回旧帧**：连续几次 `capture` 拿到完全相同的 sha1，
而屏幕上明明已经变了。这时候用 `ImageGrab.grab()` 截同一区域做对照，确认到底是
「界面没变」还是「截图是陈旧的」。

### 输入框和发送按钮：回车不一定是发送

聊天类、AI 客户端类应用，回车通常是**换行**，发送必须点那个按钮。判断标准很好找：

| 观察点 | 含义 |
|---|---|
| 占位符文字消失 / 出现光标 | 输入框已聚焦 |
| 发送按钮从灰色变深色 | 有内容了，可以点 |
| 回车后文字还在 | 回车只是换行，改点按钮 |

中文优先走剪贴板（`send_text`），逐字符 `keybd_event` 打不出中文。粘贴后
**必须靠截图确认文字进去了**再点发送——粘贴依赖焦点，焦点在别处等于什么都没发生。

点完发送，判断依据是：输入框被清空、消息出现在对话区、任务列表多一条。

### 每条任务只产出一张图

很多程序里，一个批次含多条语句会产生**多个结果面板叠在一起**。一张图里塞三块结果，读者无法分辨哪块对应哪句。

办法是把任务拆细：一件事拆成 `4-4-(8)a`、`4-4-(8)b`、`4-4-(8)c` 三条，每条只跑一个批次。

### 截图前先按 Esc

编辑器/IDE 的自动补全浮层会在执行后弹出，正好盖在结果区上。`app` 预设里的 `pre_shot: ["esc"]` 就是干这个的。

## 幂等：最容易重复踩的坑

脚本跑到一半失败、想重跑时，会撞上一堆「对象已存在」。`input` 里必须自带守卫：

| 报错 | 原因 | 守卫写法 |
|---|---|---|
| 2714 对象已存在 | 触发器/视图/规则建过了 | `IF OBJECT_ID('X','V') IS NOT NULL DROP VIEW X;` |
| 2627 重复键 | 数据插过了 | `IF NOT EXISTS (SELECT 1 FROM T WHERE k='v') INSERT ...` |
| 2601 唯一索引冲突 | 同上 | 同上 |
| 未找到对象 | 依赖的前置任务没跑 | 用 `--from` 按顺序补跑，不要跳 |

更狠的一招是**每条任务开头把状态重置干净**（清表、删对象），代价是任务之间不能有累积依赖。选哪种取决于题目是否依赖前一步的数据。

## 环境坑（这个工作区实测）

- **Bash 环境缺基本命令**：`ls` / `head` / `tail` / `sleep` / `dirname` 全部 `command not found`（PortableGit 精简版）。文件操作一律用 Python 的 `os.listdir` / `shutil.copy2`。
- **后台跑没有输出**：`run_in_background=True` 启动脚本会返回 `(no output)` 且两秒就结束。改成前台执行 + 输出重定向到 `_run.log` 再读。
- **PowerShell 5.1 处理中文路径失败**：改用 Python 直接写。
- **受限沙箱里两条路都会断**：低完整性令牌下 `PrintWindow` 返回 0 且 `GetLastError=5`
  （Access Denied，UIPI 拦的），连 `127.0.0.1` 上的调试端口也会被直接重置。
  现象很容易被误读成「代码写错了」，先确认这一条再改代码。
- **控制台编码会把 `list` 打崩**：`winui.py list` 在 GBK 控制台上遇到标题里的零宽字符
  会抛 `UnicodeEncodeError: 'gbk' codec can't encode character '\u200b'`，前几行之后直接崩。
  PowerShell 里先设：

  ```powershell
  $env:PYTHONIOENCODING='utf-8'; [Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
  ```

## 交接检查清单

跑完、报告写完，交付前过一遍：

- [ ] 所有 `tasks[].file` 对应的 png 都存在，大小不是几十 KB 的碎图
- [ ] 抽查 3–5 张图，确认**没有**出现「本该成功却报错」的串图（比如建对象报 2714）
- [ ] 截图里的报错号与报告正文写的报错号一致（这是最容易错的地方）
- [ ] 报告里每个 `![]()` 路径都指向真实文件
- [ ] 报告没有 LaTeX 公式（用户用 Typora，`$...$` 不渲染）
- [ ] 正文说明不重复图里已呈现的内容

## 局限，要提前跟用户讲清

前台模式是 **UI 自动化**，不是程序接口调用。可靠性取决于界面状态：

- 界面主题/配色一变，裁剪坐标全部失效（要重新 probe 取色）
- 弹出一个未预期的对话框（如「是否保存」），后续按键全打到对话框上，整条链就错了
- 每步都要 sleep 等界面响应，速度比后台执行慢一个数量级（24 条任务约 10 分钟）

因此**任务清单别太长**，跑完立刻抽查。错了就修 `input` 再单条重跑（`cap` 或 `--from`），不要从头跑。

## 三条硬性红线

1. **不为拿窗口而杀进程。** 僵尸 + 单实例锁会让应用彻底打不开，恢复手段只有重启机器。
   先 `SW_RESTORE`、先托盘、先协议，最后才考虑换一种打开方式。
2. **坐标一律先确认坐标系。** 截图上的点用 `click_png`，`click_rel` 只吃 CSS 像素。
   点空一次就停下来查，不要连着点第二次、第三次。
3. **每步都用 sha1 验证。** 界面没变就是没生效，别假设「应该成功了」。

## 窗口识别：别只看标题

- 标题可能重复或误导。实测列表里有个标题叫 `Agent` 的窗口，看着像目标应用，
  实际是另一个 IDE（`GetWindowThreadProcessId` 一查就露馅）。
- 判断归属用：`GetWindowThreadProcessId` + `GetAncestor(GA_ROOT)` + 进程名，
  不要只靠标题字符串。
- 判断界面状态用可见特征，不要靠猜：占位符是否消失、按钮是灰还是深色、
  侧栏计数从 12 变 13、对话区有没有新气泡。这些都能在截图里看到，也都能写成断言。
- **点击可能开出新窗口，不是原地跳转。** 哔哩哔哩桌面端点搜索结果里的视频卡片，
  播放器开在一个独立 `Chrome_WidgetWin_1` 里（标题就是视频标题），被主窗口挡在后面。
  此时主窗口截图看起来「点了没反应」。判断办法：点完重新跑一次 `winui.py list`，
  比较窗口数量；或者看是不是多了一个标题等于目标内容的窗口。找不到就 `list`，
  别对着主窗口反复点。

## 托盘图标：Win11 上 `TB_GETBUTTON` 已经失效

需求形如「从右下角托盘退出某应用」时，先认清环境：Win11 的 `TrayNotifyWnd`
（在 `Shell_TrayWnd` 下）**不再包含 `ToolbarWindow32`**，只有一个
`Windows.UI.Composition.DesktopWindowContentBridge`。实测子窗口列表：

```
TrayNotifyWnd                       [2185,1528,2560,1600]
Windows.UI.Composition.DesktopWindowContentBridge
Windows.UI.Input.InputSite.WindowClass
```

也就是说 `TB_GETBUTTON` / `TB_HITTEST` 那一套枚举托盘图标的老办法**完全用不了**，
连图标个数都拿不到。只能退回像素：截屏 → 找图标 → 点坐标。

### 流程

1. 截右下角确认托盘区有没有目标图标。很多应用默认收在 `^` 里，看不见。
2. 点 `^` 展开。按钮在 `TrayNotifyWnd` 左侧边缘（2560 宽的屏上约 x=2204，y=1558），
   坐标从截图上量，别按比例猜。
3. 展开面板里每个图标只有一个 20×20 左右的图片，**没有标题、没有类名**，
   只能靠颜色和形状认。拿不准就裁出来放大 4 倍看：

   ```python
   im.crop((box)).resize((200, 200), Image.LANCZOS)
   ```

4. 右键图标 → 弹出菜单（里面有「设置 / 意见反馈 / 官网 / 退出应用」这类项）。
5. 点「退出应用」。

### 两个务必注意的点

- **截图必须用 `ImageGrab.grab()`，不能用 `PrintWindow`。** 托盘弹出面板和右键菜单
  不属于应用自己的窗口（托盘面板归 explorer，菜单是一个独立 popup），
  `PrintWindow(hwnd)` 截它们会得到空白。只有屏幕抓图能看到。
- **验证退出要同时看进程和窗口**，别只看窗口消失（可能只是收进托盘）：

  ```powershell
  tasklist /FI "IMAGENAME eq 哔哩哔哩.exe"      # 「没有运行的任务匹配指定标准」= 真退了
  ```

  进程名含中文时 `tasklist` 的输出在 PowerShell 里会乱码，但「没有匹配」这句是英文/可读的，
  判断时以它为准；更稳的是 `Get-Process | Where-Object { $_.ProcessName -match 'bili' }`。

- 终止进程用「托盘 → 退出应用」而不是 `Stop-Process`：后者跳过应用的清理逻辑，
  可能留下 `.runtime` 之类的锁文件，下次启动异常（参见第 0 步僵尸进程那条）。


## 文件

```
scripts/winui.py          通用底层：找窗口 / 激活 / 按键 / 剪贴板 / PrintWindow 截图 / 裁剪
                          click_rel 走 CSS 坐标，click_png 走截图像素坐标，
                          is_foreground 校验前台，shot_sha1 判断这一步有没有生效
scripts/runner.py         按蓝图执行任务并自动截图（含 ssms/vscode/notepad 预设）
scripts/cdp_shot.py       后台模式：起无头/离屏 Chromium 实例，走 CDP 打开页面、执行 JS、截图
scripts/build_report.py   生成报告 Markdown 骨架
references/blueprint.example.json   蓝图示例
```

## 已验证过的场景

| 场景 | 结果 |
|---|---|
| SSMS 里跑 24 条 SQL 并逐条截图，裁成报告图 | 通过 |
| Edge 打开网页、PrintWindow 截整窗、裁掉浏览器外壳只留正文 | 通过 |
| 从托盘还原聊天客户端 → 新建会话 → 输入文本 → 点发送 → 截会话结果 | 通过 |
| 强拉隐藏窗口后截到全黑；杀进程重启后应用再也起不来 | **反面案例，已写进第 0 步** |
| 哔哩哔哩桌面端：explorer 委托启动 → 搜索 → 按播放量排序 → 开独立播放窗口 → 拖到 00:31 截图 | 通过（直接 spawn 会 exit 0，已写进第 0 步） |
| 从右下角托盘展开 `^` → 右键图标 → 退出应用（Win11，无 ToolbarWindow32） | 通过（见「托盘图标」节） |
| 不激活窗口：无头 Edge 打开 bilibili 搜索页并截图，全程不产生窗口、前台句柄前后一致 | 通过（`cdp_shot.py`） |
| 不激活窗口：PrintWindow 截 100% 被遮挡的窗口（Clash Verge） | 通过 |
| UWP「设置」窗口用 PrintWindow 截 | **只有骨架**，见「UWP / WinUI3 是例外」 |
| 往 Edge 窗口 `PostMessage` 按键 | **无效**，Chromium 丢弃合成消息（见「别指望 PostMessage」） |
