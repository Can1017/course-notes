# 课程复习笔记与专题资料库

统一的多课程复习笔记与专题资料静态站点，支持「网页精读 × 原版 PDF 双页书桌」双模阅读、全站全文检索、章节/页码直达分享与推送自动构建发布。

- **在线主页（唯一权威发布版，推送自动更新）**：<https://can1017.github.io/course-notes/>
- **已收录课程**：
  1. **《算法分析与设计》**：五合一复习全书汇总 + 核心考点精讲 + 平时作业原题精解 + 往年真题专题 + 一套闭卷模拟卷与解析（分治、动态规划、贪心、回溯各 2 题，120 分钟，100 分，全部必答，网页端逐题折叠自测）+ 速记小抄（仓库仅托管 Markdown 原稿与配图，CI 锁定 [`doc-typeset`](https://github.com/Can1017/typeset-skills/tree/main/skills/doc-typeset) 版本自动编译唯一标准 PDF 并启用全局 + 分节局部智能分页）
  2. **《应用密码学》**：四合一复习全书汇总 + 核心考点精讲（全 15 讲、6 张原创教学配图，明确标注暂缺课件讲次）+ 计算证明与协议设计精解（含作业四 SM4 证明与安全网盘协议）+ 模拟预测卷与解析（19 道题独立折叠自测）+ 复习索引与速记卡
  3. **《中国式现代化的理论与实践》**：核心专题论述汇编（13 页原版 PDF 完整保留 + 忠实提取网页精读版，全 11 专题与关键词索引）

## 项目结构

```text
course-notes/
├── site.json                    # 站点全局配置与课程展示顺序
├── courses/
│   ├── algorithm/               # 算法分析与设计（独立课程目录）
│   │   ├── course.json          # 本门课文档清单、主题色与构建钩子
│   │   ├── assemble.py          # 四合一全书汇总组装脚本
│   │   └── 01_复习资料 ... 04_考前指南与速记/
│   └── chinese-modernization/   # 中国式现代化（独立课程目录）
│       ├── course.json
│       ├── 中国式现代化_核心专题论述汇编.md
│       └── 中国式现代化_核心专题论述汇编.pdf
├── scripts/
│   ├── build_site.py            # 通用多课程 PDF 编译、质量审计与静态站点构建器
│   └── new_course.py            # 一键初始化新课程目录的脚手架脚本
└── web/
    ├── index.html               # 阅读器页面骨架
    ├── styles.css               # 样式与 6 套课程主题色（indigo/crimson/jade/teal/amber/plum）
    └── app.js                   # 全文检索、网页精读与 PDF.js 双页书桌逻辑
```

## 3 步新增一门课程

1. **一键初始化课程目录与 `course.json`**：
   ```bash
   python3 scripts/new_course.py operating-systems --name "操作系统" --category "专业课" --theme teal
   ```
2. **编写 Markdown 或放入静态 PDF**：
   - 编辑新生成的 `courses/<course-id>/course.json` 与 `.md` 原稿（由 Markdown 自动编译设 `"buildFromMd": true` + `"balance": true`；现成静态 PDF 设 `"buildFromMd": false`）。
3. **本地构建验证并推送上线**：
   ```bash
   npm ci
   uv run --with typst --with pypdf --with pymupdf python3 scripts/build_site.py --rebuild-pdfs
   ```
   更新 `CHANGELOG.md` 后 `git push`，GitHub Actions 约 1 分钟内自动完成 PDF 编译、审计与上线。

## 版本与可复现性

- 为避免本机字体与云端字体差异导致双版本页码分歧，Markdown 驱动的 PDF 不纳入 Git 追踪，以 GitHub Pages 线上发布版作为唯一标准版；每次构建的 `courseCommit`、`skillCommit` 与各 PDF 的 `pdfSha256` 均记录于线上 `manifest.json`。


## 发布前检查

课程可设置 `aliases` 保留旧名称的搜索结果。小节改名后在 `sectionAliases` 中将旧锚点映射到新锚点。PDF 阅读进度按文件摘要保存，换版后优先分享网页章节链接。

试卷和合订本可用 `answerGroups` 声明各大题的题数，例如 `[8, 5, 4, 2]`。答案区使用二级标题分组，组内用一个有序列表或形如 `### 4.1 题目` 的三级标题。列表中的子项保留在同一张答案卡。构建时会检查实际题数，未设置该选项的资料仍按二级标题折叠。

```bash
python3 tests/check_site.py dist
python3 -m http.server 8000 --directory dist --bind 127.0.0.1
# 在另一终端使用已安装的 Chrome
uv run tests/reader.py http://127.0.0.1:8000/
```

带目录的文档可设置 `requireToc: true`。重建时检查缺字、越界、近乎全白和无效内部跳转。短页、疑似孤立标题和表格重叠列入人工复核清单。

### 排版工具路径

本地重建使用 [typeset-skills 中的 doc-typeset](https://github.com/Can1017/typeset-skills/tree/main/skills/doc-typeset)。可直接安装该技能，或指定 `--skill-dir`、`DOC_TYPESET_DIR`。二者均接受仓库根目录或 `skills/doc-typeset` 子目录。旧变量 `CN_DOC_TYPESET_DIR` 仍可用。命令行优先，其次是新变量、旧变量和自动发现的安装位置。

发布始终从原稿重建 PDF。升级时同步更新 `.github/workflows/deploy.yml` 中的完整 `SKILL_SHA`，发布后检查 `manifest.json` 的 `buildMeta.skillCommit`。
