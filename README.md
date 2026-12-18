# 课程复习笔记与专题资料库

统一的多课程复习笔记与专题资料静态站点，支持在线预览、一键下载与推送自动更新。

- **在线主页（GitHub Pages，推送自动更新）**：<https://can1017.github.io/course-notes/>
- **已收录课程**：
  1. **《算法分析与设计》**：四合一复习全书汇总 + 核心考点精讲 + 平时作业原题精解 + 模拟预测卷与解析 + 速记小抄（Markdown 驱动，推送自动调用 [`cn-doc-typeset`](https://github.com/Can1017/cn-doc-typeset) 重编 PDF）
  2. **《中国式现代化的理论与实践》**：核心专题论述汇编（13 页，全 11 专题 + 关键词索引 + 文献案例数据 + 导论过渡结语参考）

## 如何新增课程或更新资料

1. **新增一门课程 / 一份 PDF**：
   - 将 `.md` 或 `.pdf` 放入 `courses/<course-id>/`；
   - 在 `courses.json` 中登记一条配置（Markdown 源码设 `"buildFromMd": true`，现成 PDF 设 `"buildFromMd": false`）；
   - 更新 `CHANGELOG.md` 后 `git push`，GitHub Actions 约 1 分钟内自动完成编译并发布。
2. **本地一键编译与打包**：
   ```bash
   python3 scripts/build_site.py --rebuild-pdfs
   ```
3. **可选开启 Cloudflare 同步**：在仓库 `Settings → Secrets and variables → Actions` 配置 `CLOUDFLARE_API_TOKEN` 与 `CLOUDFLARE_ACCOUNT_ID` 即可在每次推送时自动同步至 Cloudflare Workers Static Assets。
