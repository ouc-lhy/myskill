---
name: win-cmd-batch-test-driver
description: 在中文 Windows 上用纯 ASCII 的 .bat 驱动批量测试 —— 编译并反复运行别人（他组）提供的程序，从 txt 逐条读用例、比对期望值、导出结果 txt。当需要写批量测试脚本、批处理跑用例、黑盒/交叉测试驱动，或在 .bat 里遇到中文乱码、脚本卡死空转、rem 行被误解析、换行/编码不一致时使用。关键词：批量测试脚本、bat 批处理测试、黑盒测试、交叉测试、用例 txt、导出测试结果、cmd 中文乱码、cmd 卡死、chcp 65001。
---

# 中文 Windows 下用 .bat 做批量测试驱动

已在一个真实场景验证过：为「对面组」提供的 C++ 程序写批量黑盒测试（66 条用例），
驱动脚本 + 数据文件分离，一次跑通。

## 交付物结构

```
被测程序目录/
  程序源码.cpp        ← 只读，绝不修改
  程序.exe            ← 由脚本用 g++ 编译产生
  ui.txt              ← 全部中文文案，UTF-8，KEY=VALUE
  用例.txt            ← ID|输入|期望，一行一条
  批量测试.bat        ← 纯 ASCII 驱动
  测试结果.txt        ← 脚本生成的报告
```

命令行可覆盖默认文件名；`/r` 强制重新编译。

## 三条硬规则（违反任意一条都会踩坑）

### 1. .bat 必须纯 ASCII，中文一律放外部 `ui.txt`

cmd.exe 读取**含多字节字符的 UTF-8 .bat** 时按「字符数」而不是「字节数」推进读取位置，
后续行会被错位解析，中文会被当成命令执行。

```
:ui_ok
for /f "usebackq tokens=1,* delims==" %%a in ("%UIFILE%") do (
    set "K=%%a"
    if not "!K!"=="" if not "!K:~0,1!"==";" set "S_!K!=%%b"
)
```

用 `S_` 前缀避免和脚本自己的变量撞名；`;` 开头的行为注释。

### 2. `rem` 行里的 `| < > ^` 仍会被 cmd 解析

注释里写 `->` 会真的产生重定向。写 `gives`、`returns`，或用 `=`。
提交前务必扫描一遍：

```python
for i, line in enumerate(open(bat, encoding="ascii").read().splitlines(), 1):
    s = line.strip()
    if s.lower().startswith("rem") and any(c in s for c in "|<>^&"):
        print("SUSPECT", i, s)
```

### 3. 绝不依赖「字符串不再变化」来结束循环

**核心坑**：cmd 在 65001 代码页下对含多字节字符的字符串做 `%var:*needle=%` 替换后，
`if "!a!"=="!b!"` 判等会失效 —— 循环体里那句 `if "!h!"=="!_s!" goto :end` 永远不成立，
脚本静默空转；ASCII 字符串却没这个问题，所以很难怀疑到它。

现象：报告只写了表头/只处理了第一条用例就停住，或命令永不返回。

修法：把「反复剥前缀」写成**固定次数**，多跑几次是无害的（无匹配时替换返回原串）：

```
:norm
set "_s=!%~1!"
for /l %%p in (1,1,8) do set "_s=!_s:*: =!"
set "%~1=!_s!"
exit /b
```

## 编码对齐（比什么都重要）

**先探测，再动手**：

```bash
od -An -tx1 -N 32 程序源码.cpp      # 判断源码是 UTF-8(e8 af b7=请) 还是 GBK(c7 eb=请)
chcp                                 # 系统代码页，中文机通常 936
```

若源码是 GBK、而你的用例文件是 UTF-8（常见），**让被测程序输出 UTF-8** 来对齐，
而不是在 .bat 里做编码转换：

```bat
chcp 65001 >nul
g++ -O2 -std=c++14 -static -finput-charset=GBK -fexec-charset=UTF-8 源码.cpp -o 程序.exe
```

这样程序输出、用例文件、报告三者同编码，字符串比较才成立。
（若被测程序输出 GBK 而用例是 UTF-8，实际值必然乱码、比对全错。）

处理 .bat / 数据文件的换行：**一律 CRLF**。用 PowerShell 转换时不要用反引号转义
（`` `r`n `` 实测会被破坏成空格），改用：

```powershell
$lf = [string][char]10; $crlf = [string][char]13 + [string][char]10
$t = [System.IO.File]::ReadAllText($p, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText($p, $t.Replace($crlf,$lf).Replace($lf,$crlf),
    (New-Object System.Text.UTF8Encoding($false)))
```

## 每条用例的执行方式

用临时文件喂输入，避免管道/交互问题：

```bat
> "!INTMP!" echo(!INP!
"%EXE%" < "!INTMP!" > "!OUTTMP!" 2>&1
set "RAW="
set /p RAW=<"!OUTTMP!"
```

`echo(` 前缀能安全打印任意内容（不会出现 ECHO is off，也不加多余空格）。

## 判定规则（做成等价类友好）

程序通常把提示语和答案打在同一行。先剥掉提示（`call :norm`，取最后一个 `": "` 之后的内容），
然后：

- 结果以**数字**开头 → 当日期，必须与期望**完全相等**；
- 否则当**非法输入**处理 → 只要期望也不是日期就通过。

好处：程序换个报错文案不影响判定。逐条写进报告：`结果 用例 输入 期望 实际`，
末尾给分组汇总（用例数 / 参与判定 / 通过 / 失败 / 只运行 / 通过率）和结论。

期望值写 `-` 表示「只运行不比对」，用于规格未定义的异常输入（如 `cin` 失败导致变量未初始化的场景）。

## 收尾

- 删掉临时文件：`_bt_in.tmp` / `_bt_out.tmp`（脚本内 `del /q` 收尾）；
  调试探针文件命名带 `_` 前缀，收工后清掉。
- 脚本里的 `pause` 用 `if "%BT_NOPAUSE%"=="1" exit /b` 包一层，方便无人值守跑验证。
- **从头到尾不要修改对方的源码**，只编译。
