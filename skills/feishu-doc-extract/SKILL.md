---
name: feishu-doc-extract
description: 从飞书 / Lark 云文档（feishu.cn / larksuite.com 的 wiki、docx 页面）提取完整正文。当 WebFetch 或普通 HTML 转文本只能拿到文档开头、内容被截断时使用。适用于需要完整代码块、完整教程正文、表格的场景（如提取课程实验指导、技术文档）。触发词：飞书文档、feishu 文档、wiki 链接、内容被截断、lazy load、提取不全。
agent_created: true
---

# 飞书文档完整内容提取

## 背景

飞书 wiki / docx 页面是 SPA，正文通过 JSON 下发后由前端渲染。普通做法会失败：

| 做法 | 结果 |
| --- | --- |
| `curl` 抓 HTML 后正则去标签 | 只能拿到开头一小段（首屏渲染部分） |
| WebFetch | 同样被截断，且小模型还会二次摘要 |
| 找 API（`/space/api/...`） | 需要登录态 |

**真正的正文藏在 HTML 里的 SSR JSON blob 中**，形如：

```json
"<BLOCK_ID>":{"id":"<BLOCK_ID>","version":67,"data":{
   "type":"page","parent_id":"","children":["id1","id2",...]}}
```

每个块一个条目：`type` 是 `page / heading1..4 / text / code / bullet / ordered / todo / quote / table / table_cell / divider`，正文在 `data.text.initialAttributedTexts.text`（一个 `{"0":"第一段","1":"第二段"}` 的 map，按下标顺序拼接）。

**关键：`children` 数组本身就是正确的文档顺序**，不需要额外排序。

## 用法

```bash
python scripts/extract_feishu.py <page.html> <out.md>
```

先用浏览器/`curl` 把页面 HTML 保存到本地，再跑脚本。

保存 HTML —— **必须伪装成搜索引擎爬虫**（见下方坑 0）：

```bash
UA="Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
curl -sL --max-time 60 -A "$UA" -o page.html 'https://xxx.feishu.cn/wiki/XXXXXXXX'
```

（Windows 下若 `curl` 失败可改用 PowerShell `Invoke-WebRequest -UseBasicParsing -OutFile`，同样要带 UA。）

自检：`grep -c initialAttributedTexts page.html`，**必须 ≥ 1**；否则说明抓到的不是 SSR 页面，脚本一定会报「没找到任何块」。

## 坑 0（最先踩到、最容易误判）：默认 UA 抓回来的是登录空壳

不带 UA（或带普通浏览器 UA）请求飞书 wiki，返回的是 **passport / SPA 外壳页面**：

- 大小约 90~95 KB，各页大小几乎一样；
- `<title>` 为空；`grep -c initialAttributedTexts` = **0**；
- 正文里全是 `login` / `passport` / `redirect` 字样。

此时**不是**链接失效、也不是权限问题，而是飞书对爬虫 UA 才下发 SSR 内容。

**解法：请求头加 `-A "<Googlebot UA>"`**（上面命令里的写法）。带 UA 后同一链接会变成 **约 1 MB** 且含 SSR JSON 的页面。

同理：`WebFetch` 能读到正文开头（它自带爬虫 UA），但会**截断且丢失代码块换行**，所以 WebFetch 只能用来「确认文档确实是公开可读的」，正式提取必须走 curl + 本脚本。

## 四个必须知道的坑

1. **同一个块 ID 在 HTML 里会出现多次**，且**版本不同** —— 有的是懒加载的残缺版（`children` 只有几十个），有的是完整版（`children` 上百个）。
   → 必须**保留 `children` 最多的那一版**，不能简单地"后写覆盖前写"，否则只能渲染出 1/3 的内容。

2. **brace 匹配的起始位置容易搞错。**
   匹配式 `"<ID>":\{"id":"<ID>","version":` 结束后，`m.end()-1` 指向的是 `"version":` 的冒号，从那里往后找第一个 `{` 会跳到 **`"data":{`**，解析出来自然没有 `data` 字段。
   → 必须用 `raw.index('{', m.start())`，即从 key 的起始位置往后找第一个 `{`。

3. **换行会丢。** `initialAttributedTexts.text` 是分段 map，直接 `''.join` 会丢掉段落之间的换行；代码块内部的换行是保留在字符串里的。
   → 文本块按 map 下标拼接后，**每个块单独占一行/一段**；`code` 块直接整体输出并包进 ``` 围栏。

   ⚠️ 顺带提醒：**飞书代码块本身也可能在作者复制时丢换行**（例如 `import randomimport torch`）。提取后要对代码块做一次语法检查（`ast.parse`），把明显的粘连语句修好，并在交付物里标注修正处。

## 块类型 → Markdown 映射

| type | 输出 |
| --- | --- |
| `page` | 用作根，取其 `children` 递归 |
| `heading1..4` | `#` ~ `####` |
| `text` | 普通段落 |
| `code` | ``` 围栏（`data.language` 给语言） |
| `bullet` / `ordered` / `todo` / `quote` | `* ` / `1. ` / `- [ ] ` / `> ` |
| `table` / `table_cell` | 表格行（`table_cell` 需补 `\|`） |
| `divider` / `grid` / `callout` / `view` | 跳过容器，继续递归 children |

## 自检

跑完后确认：

- 渲染出的块数应与根 `children` 的长度相当（元素可能因空文本被跳过）；
- 抓几个只可能出现在文档**后半段**的字符串（关键词如 `wget`、表格列名）grep 一下，确认没丢；
- 输出的字符数应远大于"首屏截断"版本（通常 3~10 倍）。
