---
name: doc-review
description: 让用户在本地网页上审阅 .md、.Rmd 或 .html 文档：用户在原文上评论，agent 改稿后以修订标记显示改动，关闭评论即接受改动。用户要审文档、读审阅评论或继续下一轮时使用。
---

# 文档审阅

命令是本技能所在仓库根目录的 `doc-review`，只需 Python 3.10+ 和 pandoc；`.Rmd` 还需 R 与 knitr。

## 一轮的步骤

1. 开始审阅：`doc-review round DOC`。`.Rmd` 需要先载入包时加 `--setup 'R 代码'`，以后各轮沿用。
2. 开服务：后台运行 `doc-review serve 项目目录`，把打印的地址给用户。同一项目的文档共用一个服务。
3. 用户说审完了，运行 `doc-review comments DOC`，只会列出未关闭的评论。
4. 和用户商定后改源文件，写一份 notes，运行 `doc-review round DOC --notes notes.json`。页面会自动刷新。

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
- `covers` 是改动编号。先不带 notes 运行一次 `round` 就会打印编号，此时什么都不保存。
- 每处改动都要有一条未关闭的评论说明它。评论所在的段落有改动时会自动对应，其余要写进 `covers`。
- 主动改的地方用 `text` 加 `covers` 说明原因。
- 需要用户判断的地方用 `at` 加 `text` 提问，`at` 必须在全文只匹配一处。只在需要判断时提问。

不改稿、只回复一条：`doc-review reply DOC 3 "……"`。
