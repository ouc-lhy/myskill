---
name: qt6-mingw-nonascii-path-build
description: 在 Windows 上构建 Qt6 + MinGW + CMake 工程时，若工程路径含中文/非 ASCII 字符，moc 与 g++ 会失败（moc: Cannot create … No such file or directory / fatal error: #include … No such file or directory）。本技能给出用 NTFS 目录联接（junction）做 ASCII 别名的绕行方案，并包含 windeployqt 失效时按导入表精确部署 Qt 运行库（不复制系统 DLL）的做法。触发词：moc Cannot create、中文路径编译失败、non-ASCII path、Qt6 构建失败、windeployqt Unable to find the platform plugin、Qt 程序缺 DLL 打不开。
agent_created: true
---

# Qt6 + MinGW 工程位于非 ASCII 路径时的构建与部署

## 何时用

Windows 上，用 **MinGW 版 Qt6** + CMake/Ninja 构建工程，而工程路径（或任一上级目录）含中文等非 ASCII 字符时，会出现下面任一错误：

```
moc: Cannot create <…>/moc_xxx.cpp. Error: No such file or directory
```
```
fatal error: ../../../../…/src/mainwindow.h: No such file or directory
    9 | #include "../../../../…/src/mainwindow.h"
```

注意两个易误判的点：

- 报错路径显示成乱码（如「软件测试」显示为「杞欢娴嬭瘯」）**往往只是控制台按 OEM 代码页（936）渲染 UTF-8 字节**，不代表工具真的收到了乱码路径。先确认真正的失败点再用结论。
- `uic` 能成功把 `ui_xxx.h` 写进中文目录，但 `moc` 不能 —— 所以「uic 成功」不能证明中文路径没问题。

## 根因

- 系统 ACP/OEMCP = 936（GBK），而 CMake 传给工具链的是 UTF-8 路径字节。
- `moc.exe` 无法在非 ASCII 目录下**创建**输出文件。
- MinGW `g++` 无法解析源码里 `#include` 的非 ASCII 路径（读取命令行参数给的中文路径没问题，`#include` 里的不行）。

只把 build 目录改成 ASCII **不够** —— 源码路径仍是中文，g++ 仍会失败。必须让**源码路径也是 ASCII**。

## 诊断步骤

```powershell
# 1) 确认代码页
(Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Nls\CodePage').ACP

# 2) 单独验证 moc 是否受路径影响（输出目录换成纯 ASCII 再试）
& "<Qt>/bin/moc.exe" -o "C:\probe\zz.cpp" "<中文路径>/src/xxx.h"

# 3) 看生成的 moc 文件里 #include 的实际内容（用支持 UTF-8 的编辑器/读取工具）
#    若内容是正确的中文路径 → 失败在 g++；若本身是乱码 → 失败在 moc 收参
```

## 解决方案：ASCII 目录联接（junction）

源码**只有一份**，不复制；构建时从 ASCII 别名进入即可。

```powershell
# 一次即可：把整个工作区挂到 ASCII 别名下
New-Item -ItemType Junction -Path C:\qt-lab-src `
         -Target "<含中文的工作区绝对路径>"

# 编译、IDE 打开都用别名路径
cmake -S C:\qt-lab-src\<Project> -B C:\qt-lab-build\<Project> -G Ninja `
      -DCMAKE_BUILD_TYPE=Release `
      -DCMAKE_PREFIX_PATH="<Qt>/6.5.3/mingw_64" `
      -DCMAKE_CXX_COMPILER="<Qt>/Tools/mingw1120_64/bin/g++.exe"
cmake --build C:\qt-lab-build\<Project>
```

要点：

- **build 目录也要 ASCII**（`C:\qt-lab-build\...`），不要放在别名目录内部 —— 避免 CMake 把路径规范化回中文原路径。
- 用 Qt Creator / CLion 时打开别名路径（`C:\qt-lab-src\<Project>`），否则会重现同样的错误。
- 脚本里用 `$PSScriptRoot` 推导真实路径，避免在 `.ps1` 里写中文常量（PowerShell 5.1 按 ANSI 读无 BOM 的 UTF-8 脚本，中文常量会乱）。
- 需要时提供 `build.ps1`：检查/重建 junction → 配置 → 编译 → 覆盖 `dist\`。

## 编译器版本必须与 Qt 匹配

MinGW 版 Qt 的预编译库有 ABI 绑定。**必须用 Qt 自带的那个 MinGW**：

```powershell
& "<Qt>/Tools/mingw1120_64/bin/g++.exe" -dumpversion   # 例如 11.2.0
```

若 PATH 里另有一个新旧不同的 MinGW（如 GCC 15.x），混用会在链接阶段大量 undefined reference。构建前把 Qt 自带 MinGW 的 `bin` 放到 PATH 最前，并显式传 `-DCMAKE_CXX_COMPILER`。

## 部署 Qt 运行库

`windeployqt` 有时直接失败：

```
windeployqt.exe : Unable to find the platform plugin.
```

（平台插件其实存在时也会报，属已知问题。）此时按**导入表精确部署**，既可靠又能控制哪些文件被分发：

```powershell
# 1) 先放插件（Qt Widgets/GUI 程序必需）
#    <Qt>/plugins/platforms/qwindows.dll            ← 必需，缺了会提示找不到平台插件
#    <Qt>/plugins/styles/qwindowsvistastyle.dll      ← Qt 6.5 的 Windows 样式插件
# 2) objdump -p 递归读依赖，只从 <Qt>/bin 与 <Qt>/Tools/mingw1120_64/bin 里取文件
# 3) 把 exe 与所有已复制的插件/dll 一起入队做递归，覆盖干净
```

**硬规则：系统 DLL 一律不要复制**（KERNEL32、USER32、GDI32、SHELL32、msvcrt、ADVAPI32、ole32、d3d11、dxgi、DWrite、UxTheme、dwmapi、WINMM、WS2_32…）。分发系统库是错误做法，且会在别的机器上出问题。判据：只在 `C:\Windows\System32` 里找到的依赖 → 跳过，不复制。

一个 Qt Widgets 程序的典型最小集合：

```
DayAfterTomorrowQt.exe
Qt6Core.dll  Qt6Gui.dll  Qt6Widgets.dll
libgcc_s_seh-1.dll  libstdc++-6.dll  libwinpthread-1.dll
platforms\qwindows.dll
styles\qwindowsvistastyle.dll
```

## 纯控制台程序（不链接 Qt）也照此办理

即使程序不涉及 moc、不链接 Qt，只要工作区路径含中文，也走同一套别名路径 —— 省得逐个判断哪些工具会踩坑：

```powershell
& "<Qt>/Tools/mingw1120_64/bin/g++.exe" -O2 -std=c++14 -static `
      -finput-charset=UTF-8 -fexec-charset=UTF-8 `
      "C:\qt-lab-src\程序.cpp" -o "C:\qt-lab-build\程序.exe"
```

- `-static`：把 libstdc++ / libgcc / libwinpthread 静态链进去，exe 单文件可跑，只依赖 `KERNEL32.dll`、`msvcrt.dll`。用 `objdump -p 程序.exe` 复核 DLL 列表。
- `-finput-charset/-fexec-charset=UTF-8`：源码里有中文字面量（如 `cout << "输入无效"`）时必须给，否则控制台输出乱码。
- 编好后把 exe 复制回中文工作区交付即可 —— **只有编译过程**需要 ASCII 路径。

## 配套的 Windows 控制台程序实用技巧

这些与路径无关，但在同一类“课程/实验小工具”场景里反复用到：

**验证中文输出**
- 用 Bash 工具（Git Bash）跑 exe 并直接看 stdout 最省事，管道按字节传，UTF-8 中文显示正常。
- PowerShell 5.1 下 `... | Out-File`、`>` 重定向会把中文写坏；要用就 `Start-Process -RedirectStandardOutput <file>`，再用 `[System.Text.Encoding]::UTF8` 读回。
- **绝不要在 `.ps1` 脚本里写中文常量**（无 BOM 的 UTF-8 脚本会被 PowerShell 5.1 按 ANSI 解码）。中文只放在被读取的数据文件里，脚本里只留 ASCII。

**让「双击」和「管道」都能用**

控制台程序既要能双击运行（看得到提示、窗口不闪退），又要能被 `echo 2023 8 31 | exe` 调用（提示不能污染输出），用 tty 检测分流：

```c
#if defined(_WIN32)
#include <io.h>
#define STDIN_IS_TTY() (_isatty(_fileno(stdin)) != 0)
#endif
```

- stdin 是终端 → 打印用法提示，再 `getline` 等一行输入，末尾「按回车键退出」（否则双击后窗口一闪而过）。
- stdin 不是终端 → 静默读，一个字都不多打印。

## 收尾自检清单

- [ ] 工程与 build 目录都在 ASCII 路径下
- [ ] `g++ -dumpversion` 与 Qt 自带的 MinGW 版本一致
- [ ] 构建产物存在，且首次运行不依赖 `PATH` 里的 Qt（发布目录已配齐 DLL 与插件）
- [ ] 发布目录里没有任何 `C:\Windows\System32` 来源的 DLL
- [ ] 中文源码文件用 `-finput-charset=UTF-8 -fexec-charset=UTF-8`（MSVC 用 `/utf-8`）编译
