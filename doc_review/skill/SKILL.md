---
name: doc-review
description: 让用户在本地网页上审阅 .md、.Rmd、.tex 或 .html 文档：用户在原文上评论，agent 改稿后以修订标记显示改动，关闭评论即接受改动。写好或大改了一份需要用户通读的文档（设计、ADR、报告、教程等），或用户要审文档、读审阅评论、继续下一轮时使用。几句话能说清的内容和小改动直接在对话里说。
---

# 文档审阅

命令是 `doc-review`，依赖 pandoc；`.Rmd` 还需 R 与 knitr，`.tex` 还需 `latexml_oxide`。

## 一轮的步骤

1. 开始审阅：`doc-review round DOC`，把它打印的地址给用户。`.Rmd` 需要先载入包时加 `--setup 'R 代码'`，以后各轮沿用。`.tex` 给主文件；`round` 列出的转换警告涉及正文或图时，告诉用户哪里显示不全。
2. 用户说审完了，运行 `doc-review comments DOC`，列出等你处理的评论。要看全部评论（包括已关闭的）时加 `--all`。
3. 和用户商定后改源文件，写一份 notes，运行 `doc-review round DOC --notes notes.json`。页面会自动刷新。

网页由全机共用的一个服务显示，`round` 会按需启动它。`round` 提示页面没有运行时（例如命令在沙箱里），审阅已经保存，请用户在自己的终端运行它给出的 `doc-review serve` 命令。

用户在网页上关闭评论。对应的改动随之接受，成为下一轮对比的底版。

## notes.json

```json
[
  {"thread": 3, "reply": "已改成……", "covers": [1, "4-6"]},
  {"text": "顺手统一了术语", "covers": [2]},
  {"at": "exact words from the text", "text": "这里要不要写明单位？"}
]
```

- `thread` 是评论编号，与网页卡片上的 `#3`、`comments` 的输出一致。和用户说到某条评论时也用它。
- `covers` 是改动编号。运行 `round` 时，还没有评论说明的改动会连同编号列出来，此时什么都不保存；补进 notes 再运行一次。
- 每处改动都要有一条未关闭的评论说明它。评论所在的段落有改动时会自动对应，其余要写进 `covers`。
- 主动改的地方用 `text` 加 `covers` 说明原因。
- 需要用户判断的地方用 `at` 加 `text` 提问，`at` 必须在全文只匹配一处。只在需要判断时提问。

不改稿、只回复评论时，同样写进 notes 再运行 `round`。
