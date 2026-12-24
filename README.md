# doc-review

在本地网页上审阅 `.md`、`.Rmd`、`.tex` 和 `.html` 文档，供人和 agent 一起改稿。任何能运行命令的 agent 都能用，做法见 `doc_review/skill/SKILL.md`。

## 安装

装了 [weft](https://github.com/HyCircle/weft) 的，运行 `weft add doc-review`，命令和技能一起装好，更新时重跑。

单独安装，更新时也重跑这几行（第一行会重新安装）：

```sh
uv tool install --reinstall git+https://github.com/HyCircle/doc-review
skill=$(echo "$(uv tool dir)"/doc-review/lib/python*/site-packages/doc_review/skill)
for d in ~/.claude/skills ~/.codex/skills; do mkdir -p $d && ln -sfn "$skill" $d/doc-review; done
```

技能在新会话生效。

审 `.md` 和 `.html` 不用再装别的。审 `.Rmd` 需要 R 与 knitr。

审 `.tex` 需要 TeX（TeX Live、MacTeX、MiKTeX 等）和 [latexml-oxide](https://github.com/dginev/latexml-oxide)，后者连同转换 PDF 图的工具这样装：

- **Ubuntu、Debian**：从[发布页](https://github.com/dginev/latexml-oxide/releases)下载 `.deb`，运行 `sudo apt install ./latexml-oxide_*.deb`，会一并装上 TeX Live。想用自己的 TeX，就下载 `linux-gnu.tar.gz`，把里面的 `latexml_oxide` 放进 `PATH`，再运行 `sudo apt install imagemagick mupdf-tools poppler-utils ghostscript`。
- **macOS**：`brew install dginev/tap/latexml-oxide`
- **Windows**：从发布页下载 `windows-msvc.zip`，把 `latexml_oxide.exe` 放进 `PATH`；要显示 PDF 图，再装 MuPDF 和 ImageMagick。

## 功能

- **评论**：选中文字后点鼠标旁的评论图标，或点段落左边的图标评论整段。agent 也能在原文上提问。
- **逐条处理**：顶栏的上下箭头依次走过等你处理的评论，即最后一句是 agent 说的那些。关闭或回复一条后自动到下一条，底部可以撤销。
- **选中一条评论**：它的卡片、对应的正文和它管的其他改动一起突出显示。点空白处或按 Esc 收起。
- **目录**：左侧列出各节，数字是该节等你处理的评论数。窗口窄时不显示。
- **缩略图**：右侧是全文缩略图，左边的色条是改动，右边的标记是评论，亮黄色的等你处理。点标记到那条评论，点或拖其余位置可以滚动。
- **评论编号**：卡片上的 `#3` 就是命令行和 notes 里用的编号，和 agent 讨论时直接说「3 号评论」。
- **修订标记**：每轮只标出改动，绿色是新加，红色是删去，可逐段隐藏。中文逐字比较，西文逐词比较。以前遗留的改动左边是灰色点线。
- **评论的位置**：黄色下划线标出被评论的文字，段落右侧的点线表示评论整段。
- **文件头**：`.md` 开头的 `---` 部分显示为一小块，每个字段都能评论，改动照样标出。
- **接受**：每处改动都对应至少一条评论，对应的评论全部关闭就算接受，重新打开则恢复标记。
- **接受的单位**：一个段落、一个列表项或表格的一行。有跨行单元格的表格整张算一处。
- **样式**：`.html` 自带的 `<style>` 会沿用，只作用于正文；外部样式表不载入。
- **LaTeX**：`.tex` 给主文件，`\input` 的内容和参考文献一起显示。章节、公式、图表和文献的编号顺延不算改动，引用换了对象才算。转换器不认识的命令和没转成的图用红色虚线框出，命令行也会列出。页面只供审阅，不是 PDF 的版式。
- **一条评论管多处改动**：完整卡片停在其中一处，其余各处放一张小卡。点小卡、点改动或用卡片上的箭头，卡片就移过去。
- **夜间模式**：默认跟随系统，顶栏的按钮可以切换，选择会记住。文档自带颜色时正文保持白底，除非它的样式声明了深色（`color-scheme: light dark` 或 `prefers-color-scheme: dark`）。
- **存储**：项目有 `.workflow/` 时存在 `.workflow/review/`，否则存在 `.doc-review/`，两处都自带忽略规则，不进 git。每份文档一个 `state.json`。
- **服务**：全机共用一个，`round` 按需自动启动，更新代码后自己重启。`http://localhost:28765` 列出所有项目的审阅；端口被占用时用环境变量 `DOC_REVIEW_PORT` 换一个。同一个 Tailscale 网络里的设备用 `http://<机器名>:28765` 打开，功能相同，不用登录；其他来源的连接和其他网站发来的请求都会拒绝。项目清单和日志在 `~/.local/state/doc-review/`。

需要 Python 3.10+，pandoc 随包自带。支持 Linux、macOS 和 Windows，Windows 上用 `weft add` 安装，并先打开「开发者模式」。目前供单人使用。

测试：`uv run --no-project --with filelock --with pypandoc-binary --with psutil --with pytest pytest -q`
