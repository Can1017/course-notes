#!/usr/bin/env python3
"""Multi-course review portal builder:
1. Optional PDF rebuild via cn-doc-typeset for Markdown-backed docs (and compendium auto-assembly).
2. Compiles Markdown-backed docs into clean Web-Reading HTML fragments + structured TOC via Pandoc.
3. Bundles self-hosted PDF.js and KaTeX assets into dist/vendor/ (zero third-party CDN reliance).
4. Packages static PDFs + web articles + manifest.json + web/index.html into dist/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html as html_lib
import json
import os
import pathlib
import re
import shutil
import subprocess
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent

CALLOUT_LABELS = {
    "NOTE": ("note", "注"),
    "TIP": ("tip", "提示"),
    "IMPORTANT": ("important", "重要"),
    "WARNING": ("warning", "注意"),
    "CAUTION": ("caution", "警示"),
}


def find_pandoc() -> str:
    env_bin = os.environ.get("PANDOC_BIN", "").strip()
    if env_bin and pathlib.Path(env_bin).is_file():
        return env_bin
    which = shutil.which("pandoc")
    if which:
        return which
    try:
        import pypandoc  # type: ignore

        return pypandoc.get_pandoc_path()
    except Exception:
        pass
    raise FileNotFoundError("pandoc not found; install pandoc or pypandoc-binary")


def strip_frontmatter(text: str) -> str:
    m = re.match(r"^---\n.*?\n---\n+", text, flags=re.S)
    return text[m.end():].strip() if m else text.strip()


def shift_headings(text: str, delta: int) -> str:
    out = []
    in_code = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
        if not in_code and re.match(r"^#{1,5}\s", line):
            line = "#" * delta + line
        out.append(line)
    return "\n".join(out)


def replace_numbers(text: str, prefix: str, mapping: dict[int, int]) -> str:
    keys = "|".join(str(k) for k in sorted(mapping.keys(), reverse=True))
    pat = re.compile(rf"(?<!原教材)(?<!教材)({prefix}\s*)({keys})(?!\.\d|\d)")
    return pat.sub(lambda m: f"{m.group(1)}{mapping[int(m.group(2))]}", text)


def assemble_algorithm_compendium(course_dir: pathlib.Path, out_md: pathlib.Path) -> None:
    """Re-generate Algorithm 4-in-1 compendium Markdown directly from its 4 modules."""
    p0 = strip_frontmatter(
        (course_dir / "04_考前指南与速记/算法分析与设计_考纲总览与考前速记小抄.md").read_text(encoding="utf-8")
    )
    p0 = shift_headings(p0, 1)
    p0 = p0.replace("## 三、考前两页终极速记小抄", "## 三、考前核心速记小抄")
    p0 = "# 导读篇　知识范围、答题规范与速记卡\n\n" + p0

    p1 = strip_frontmatter(
        (course_dir / "01_复习资料/算法分析与设计_核心考点精讲.md").read_text(encoding="utf-8")
    )
    p1 = p1.replace("(figures/", "(01_复习资料/figures/")
    p1 = replace_numbers(p1, "表", {1: 3, 2: 4, 3: 5})

    p2 = strip_frontmatter(
        (course_dir / "02_作业精解/算法分析与设计_平时作业标准精解.md").read_text(encoding="utf-8")
    )
    p2 = p2.replace("(figures/", "(02_作业精解/figures/")
    p2 = replace_numbers(p2, "表", {1: 6, 2: 7, 3: 8})
    p2 = replace_numbers(p2, "图", {1: 10})
    p2 = p2.replace(
        "# 第一部分　作业一原题与标准精解（基础知识、分治策略）",
        "# 作业一　原题与标准精解（基础知识、分治策略）",
    )
    p2 = p2.replace(
        "# 第二部分　作业二原题与标准精解（动态规划、贪心策略、回溯法）",
        "<!-- pagebreak -->\n\n# 作业二　原题与标准精解（动态规划、贪心策略、回溯法）",
    )

    p3 = strip_frontmatter(
        (course_dir / "03_模拟预测卷/算法分析与设计_期末闭卷模拟预测卷与解析.md").read_text(encoding="utf-8")
    )
    p3 = p3.replace("(figures/", "(03_模拟预测卷/figures/")
    p3 = replace_numbers(p3, "表", {1: 9})
    p3 = replace_numbers(p3, "图", {1: 11})
    p3 = p3.replace(
        "# 第一部分　期末闭卷模拟预测卷（满分 100 分）",
        "# 模拟预测卷　期末闭卷仿真试题（满分 100 分）",
    )
    p3 = p3.replace(
        "# 第二部分　参考答案与评分采分点",
        "# 模拟预测卷解析　参考答案与评分采分点",
    )
    note_m = re.match(r"^(> \[!NOTE\]\n> .*?\n)\n+(# 模拟预测卷.*)", p3, flags=re.S)
    if note_m:
        p3 = note_m.group(2).replace("\n\n## 一、", f"\n\n{note_m.group(1)}\n## 一、", 1)

    tz_bj = dt.timezone(dt.timedelta(hours=8))
    today = dt.datetime.now(tz_bj).strftime("%Y-%m-%d")
    frontmatter = f"""---
title: 《算法分析与设计》期末复习全书汇总
subtitle: 知识速记 · 核心精讲 · 平时作业原题精解 · 闭卷模拟预测卷
author: 课程复习整理
org: 北京大学软件与微电子学院 · 2026 秋
date: {today}
preset: notes
cover: true
---

"""
    combined = frontmatter + "\n\n<!-- pagebreak -->\n\n".join([p0, p1, p2, p3]) + "\n"
    out_md.write_text(combined, encoding="utf-8")
    print(f"[compendium] Generated {out_md.relative_to(ROOT)} ({len(combined.splitlines())} lines)")


def rebuild_markdown_docs(config: dict, skill_dir: pathlib.Path, python_cmd: list[str]) -> None:
    build_script = skill_dir / "scripts" / "build_doc.py"
    if not build_script.exists():
        raise FileNotFoundError(f"build_doc.py not found at {build_script}")

    for course in config.get("courses", []):
        comp = course.get("compendium")
        if comp and comp.get("type") == "algorithm-4in1":
            assemble_algorithm_compendium(ROOT / comp["dir"], ROOT / comp["outputMd"])

        for doc in course.get("docs", []):
            if not doc.get("buildFromMd"):
                continue
            md_path = ROOT / doc["md"]
            cmd = python_cmd + [str(build_script), str(md_path), "--format", "pdf"]
            if doc.get("balance"):
                cmd.append("--balance")
            print(f"[build] {' '.join(cmd)}")
            subprocess.run(cmd, check=True, cwd=str(skill_dir))
            pdf_path = ROOT / doc["pdf"]
            if pdf_path.exists():
                os.chmod(pdf_path, 0o644)


def preprocess_md_for_web(md_text: str) -> str:
    """Convert GitHub alerts into Pandoc fenced divs and pagebreaks into subtle web dividers."""
    body = strip_frontmatter(md_text)
    lines = body.splitlines(keepends=True)
    out: list[str] = []
    i = 0
    in_fence = False
    while i < len(lines):
        stripped = lines[i].strip()
        if re.match(r"^(`{3,}|~{3,})", stripped):
            in_fence = not in_fence
            out.append(lines[i])
            i += 1
            continue
        if not in_fence and re.match(r"^(?:<!--\s*pagebreak\s*-->|\\newpage|\\pagebreak)\s*$", stripped, re.I):
            out.append('\n<div class="doc-pagebreak" aria-hidden="true"></div>\n\n')
            i += 1
            continue
        m = (not in_fence) and re.match(r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", stripped)
        if m:
            kind = m.group(1)
            cls, label = CALLOUT_LABELS[kind]
            block_lines: list[str] = []
            i += 1
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                block_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = "".join(block_lines).strip()
            out.append(
                f'\n::: {{.callout .callout-{cls}}}\n'
                f'<span class="callout-label">◆ {label}</span> {inner}\n'
                f':::\n\n'
            )
        else:
            out.append(lines[i])
            i += 1
    return "".join(out)


def _html_to_plain_text(fragment: str, max_len: int = 0) -> str:
    """Strip HTML tags & noisy LaTeX commands to produce clean searchable plain text."""
    text = re.sub(r"<span class=\"callout-label\">.*?</span>", "", fragment, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html_lib.unescape(text)
    for tex, rep in (
        (r"\text{", ""), (r"\mathrm{", ""), (r"\mathbf{", ""),
        (r"\log", "log"), (r"\times", "×"), (r"\le", "≤"), (r"\ge", "≥"),
        (r"\to", "→"), (r"\in", "∈"), (r"\cap", "∩"), (r"\cup", "∪"),
        (r"\Theta", "Θ"), (r"\Omega", "Ω"), (r"\cdot", "·"),
    ):
        text = text.replace(tex, rep)
    text = re.sub(r"\\[a-zA-Z]+", " ", text)
    text = re.sub(r"[{}$]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    if max_len > 0 and len(text) > max_len:
        return text[:max_len].rstrip() + "…"
    return text


def _stable_heading_id(plain_title: str, seen: dict[str, int]) -> str:
    """Generate a deterministic, insertion-stable HTML anchor ID from heading text."""
    norm = re.sub(r"\s+", " ", plain_title).strip().lower()
    base = "s-" + hashlib.sha1(norm.encode("utf-8")).hexdigest()[:8]
    cnt = seen.get(base, 0) + 1
    seen[base] = cnt
    return base if cnt == 1 else f"{base}-{cnt}"


def wrap_exam_answers_collapsible(html_body: str, doc_type: str) -> str:
    """Wrap the reference-answer section (and each per-question H2 answer) in collapsed <details>."""
    if doc_type not in ("exam", "handbook"):
        return html_body
    pat = re.compile(
        r'(<h1\b[^>]*>[^<]*(?:参考答案与评分采分点|模拟预测卷解析)[^<]*</h1>)',
        flags=re.S,
    )
    m = pat.search(html_body)
    if not m:
        return html_body
    start = m.start()
    before = html_body[:start]
    answers_html = html_body[start:]

    # Also wrap each per-question <h2> answer inside its own collapsible <details class="exam-q-answer">
    h2_matches = list(re.finditer(r'(<h2\b[^>]*>[\s\S]*?</h2>)', answers_html))
    if h2_matches:
        parts = [answers_html[:h2_matches[0].start()]]
        parts.append(
            '<div class="exam-q-toolbar">'
            '<span class="exam-q-tip">可逐题点击展开核对答案，避免提前剧透后续题目</span>'
            '<button type="button" class="exam-q-toggle-all" data-action="expand-all">展开全部解析</button>'
            '</div>'
        )
        for idx, hm in enumerate(h2_matches):
            seg_start = hm.start()
            seg_end = h2_matches[idx + 1].start() if idx + 1 < len(h2_matches) else len(answers_html)
            seg_html = answers_html[seg_start:seg_end]
            h2_plain = _html_to_plain_text(hm.group(1), max_len=80)
            parts.append(
                '<details class="exam-q-answer">\n'
                f'  <summary class="exam-q-summary"><span class="exam-q-title">{html_lib.escape(h2_plain)}</span>'
                '<span class="exam-q-hint"><span class="ea-closed">展开本题解析</span><span class="ea-open">收起</span></span></summary>\n'
                f'  <div class="exam-q-body">{seg_html}</div>\n'
                '</details>\n'
            )
        answers_inner = "".join(parts)
    else:
        answers_inner = answers_html

    wrapped = (
        '<details class="exam-answers" id="exam-answers">\n'
        '  <summary class="exam-answers-summary">\n'
        '    <span class="exam-answers-title">参考答案与评分采分点</span>\n'
        '    <span class="exam-answers-badge">'
        '<span class="ea-closed">自测默认折叠 · 点击展开</span>'
        '<span class="ea-open">已展开 · 点击收起</span>'
        '</span>\n'
        '  </summary>\n'
        '  <div class="exam-answers-body">\n'
        f'{answers_inner}\n'
        '  </div>\n'
        '</details>'
    )
    return before + wrapped


def compile_markdown_to_web_html(
    md_path: pathlib.Path,
    course_id: str,
    doc_id: str,
    doc_type: str,
    dist_dir: pathlib.Path,
    pandoc_bin: str,
) -> tuple[str, list[dict], list[dict]]:
    """Compile Markdown to clean HTML fragment with Scheme-D callouts, deduplicated assets, TOC & search sections."""
    md_src = preprocess_md_for_web(md_path.read_text(encoding="utf-8"))
    proc = subprocess.run(
        [
            pandoc_bin,
            "--from=markdown+tex_math_dollars+pipe_tables+fenced_divs+task_lists+raw_html",
            "--to=html5",
            "--katex",
            "--no-highlight",
        ],
        input=md_src,
        text=True,
        capture_output=True,
        check=True,
    )
    html_body = proc.stdout

    # Copy any local figure images referenced in HTML into dist/articles/<course_id>/assets/
    # Deduplicate across docs (e.g. core-notes / homework / mock-exam / full-handbook) by content SHA-256
    assets_dir = dist_dir / "articles" / course_id / "assets"
    md_dir = md_path.parent

    def _rewrite_img(match: re.Match) -> str:
        prefix, raw_src, suffix = match.group(1), match.group(2), match.group(3)
        if raw_src.startswith(("http://", "https://", "data:", "/")):
            return match.group(0)
        decoded = urllib.parse.unquote(raw_src)
        src_file = (md_dir / decoded).resolve()
        if not src_file.is_file():
            return match.group(0)
        assets_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(src_file.read_bytes()).hexdigest()[:10]
        rel_key = f"{digest}_{src_file.name}"
        dst_file = assets_dir / rel_key
        if not dst_file.exists():
            shutil.copy2(src_file, dst_file)
            os.chmod(dst_file, 0o644)
        url_rel = f"articles/{course_id}/assets/{urllib.parse.quote(rel_key)}"
        return f'{prefix}{url_rel}{suffix}'

    html_body = re.sub(r'(<img\b[^>]*?\bsrc=")([^"]+)(")', _rewrite_img, html_body)
    html_body = re.sub(r"<img\b(?![^>]*\bloading=)", '<img loading="lazy"', html_body)

    # Wrap tables for clean mobile horizontal scroll
    html_body = re.sub(r"(<table\b[\s\S]*?</table>)", r'<div class="table-wrap">\1</div>', html_body)

    # Assign deterministic, insertion-stable heading IDs and build structured TOC (H1-H3)
    toc: list[dict] = []
    seen_ids: dict[str, int] = {}

    def _index_heading(m: re.Match) -> str:
        level = int(m.group(1))
        attrs = m.group(2) or ""
        inner_html = m.group(3)
        plain = re.sub(r"<[^>]+>", "", inner_html)
        plain = html_lib.unescape(re.sub(r"\s+", " ", plain)).strip()
        for tex, rep in ((r"\log", "log"), (r"\times", "×"), (r"\le", "≤"), (r"\ge", "≥"), (r"\to", "→")):
            plain = plain.replace(tex, rep)
        hid = _stable_heading_id(plain or f"h{level}", seen_ids)
        if plain:
            toc.append({"id": hid, "level": level, "text": plain})
        clean_attrs = re.sub(r'\s+id="[^"]*"', "", attrs)
        return f'<h{level}{clean_attrs} id="{hid}">{inner_html}</h{level}>'

    html_body = re.sub(r"<h([1-3])([^>]*)>([\s\S]*?)</h\1>", _index_heading, html_body)

    # Extract FULL plain text per section for complete full-text search indexing
    sections: list[dict] = []
    heading_spans = list(re.finditer(r'<h([1-3])[^>]*\bid="(s-[^"]+)"[^>]*>([\s\S]*?)</h\1>', html_body))
    for idx, hm in enumerate(heading_spans):
        lvl = int(hm.group(1))
        hid = hm.group(2)
        title_plain = html_lib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", hm.group(3)))).strip()
        for tex, rep in ((r"\log", "log"), (r"\times", "×"), (r"\le", "≤"), (r"\ge", "≥"), (r"\to", "→")):
            title_plain = title_plain.replace(tex, rep)
        body_start = hm.end()
        body_end = heading_spans[idx + 1].start() if idx + 1 < len(heading_spans) else len(html_body)
        full_body = _html_to_plain_text(html_body[body_start:body_end], max_len=0)
        if title_plain:
            sections.append({
                "id": hid,
                "level": lvl,
                "title": title_plain,
                "body": full_body,
            })

    # Wrap reference answers for mock exam / handbook into collapsible self-test block
    html_body = wrap_exam_answers_collapsible(html_body, doc_type)

    out_file = dist_dir / "articles" / course_id / f"{doc_id}.html"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(html_body, encoding="utf-8")
    os.chmod(out_file, 0o644)
    return f"articles/{course_id}/{doc_id}.html", toc, sections


def copy_vendor_assets(dist_dir: pathlib.Path) -> None:
    """Bundle minimal self-hosted PDF.js & KaTeX files into dist/vendor/."""
    nm = ROOT / "node_modules"
    vendor = dist_dir / "vendor"

    # 1. KaTeX (CSS + JS + woff2 fonts only)
    katex_src = nm / "katex" / "dist"
    if not (katex_src / "katex.min.js").is_file():
        raise FileNotFoundError("Missing node_modules/katex; run `npm install` first.")
    katex_dst = vendor / "katex"
    (katex_dst / "fonts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(katex_src / "katex.min.css", katex_dst / "katex.min.css")
    shutil.copy2(katex_src / "katex.min.js", katex_dst / "katex.min.js")
    for wf in (katex_src / "fonts").glob("*.woff2"):
        shutil.copy2(wf, katex_dst / "fonts" / wf.name)

    # 2. PDF.js (ESM build + worker + cmaps + standard_fonts for bulletproof CJK PDFs)
    pdfjs_src = nm / "pdfjs-dist"
    if not (pdfjs_src / "build" / "pdf.min.mjs").is_file():
        raise FileNotFoundError("Missing node_modules/pdfjs-dist; run `npm install` first.")
    pdfjs_dst = vendor / "pdfjs"
    pdfjs_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pdfjs_src / "build" / "pdf.min.mjs", pdfjs_dst / "pdf.min.mjs")
    shutil.copy2(pdfjs_src / "build" / "pdf.worker.min.mjs", pdfjs_dst / "pdf.worker.min.mjs")
    if (pdfjs_src / "cmaps").is_dir():
        shutil.copytree(pdfjs_src / "cmaps", pdfjs_dst / "cmaps", dirs_exist_ok=True)
    if (pdfjs_src / "standard_fonts").is_dir():
        shutil.copytree(pdfjs_src / "standard_fonts", pdfjs_dst / "standard_fonts", dirs_exist_ok=True)


def pdf_page_count(pdf_path: pathlib.Path) -> int | None:
    try:
        from pypdf import PdfReader  # type: ignore

        return len(PdfReader(str(pdf_path)).pages)
    except Exception:
        pass
    try:
        raw = pdf_path.read_bytes()
        return len(re.findall(rb"/Type\s*/Page\b", raw))
    except Exception:
        return None


def human_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    return f"{num_bytes / 1024:.0f} KB"


def parse_changelog(changelog_path: pathlib.Path) -> list[dict]:
    if not changelog_path.exists():
        return []
    entries = []
    cur = None
    for line in changelog_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if cur:
                entries.append(cur)
            cur = {"heading": line[3:].strip(), "items": []}
        elif cur is not None and line.lstrip().startswith("- "):
            item = re.sub(r"\*\*(.*?)\*\*", r"\1", line.lstrip()[2:].strip())
            item = item.replace("`", "")
            cur["items"].append(item)
    if cur:
        entries.append(cur)
    return entries


def git_short_sha(repo_dir: pathlib.Path = ROOT) -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=str(repo_dir), stderr=subprocess.DEVNULL
        )
        return out.decode().strip()
    except Exception:
        return "local"


def tool_version(cmd: list[str]) -> str:
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True).splitlines()
        return out[0].strip() if out else ""
    except Exception:
        return ""


def build_dist(config: dict, dist_dir: pathlib.Path, repo_url: str, skill_dir: pathlib.Path | None = None) -> None:
    if dist_dir.exists():
        shutil.rmtree(dist_dir)
    pdfs_dir = dist_dir / "pdfs"
    pdfs_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(ROOT / "web" / "index.html", dist_dir / "index.html")
    (dist_dir / ".nojekyll").write_text("", encoding="utf-8")
    copy_vendor_assets(dist_dir)

    pandoc_bin = find_pandoc()
    tz_bj = dt.timezone(dt.timedelta(hours=8))
    now_str = dt.datetime.now(tz_bj).strftime("%Y-%m-%d %H:%M (UTC+8)")

    total_docs = 0
    total_pages = 0
    total_articles = 0
    out_courses = []
    search_index: list[dict] = []

    for course in config.get("courses", []):
        out_docs = []
        course_pages = 0
        for doc in course.get("docs", []):
            src_pdf = ROOT / doc["pdf"]
            if not src_pdf.exists():
                raise FileNotFoundError(f"Missing PDF: {src_pdf}. Run with --rebuild-pdfs first.")
            dst_pdf = pdfs_dir / doc["slug"]
            dst_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_pdf, dst_pdf)
            os.chmod(dst_pdf, 0o644)

            size_bytes = src_pdf.stat().st_size
            pdf_sha = hashlib.sha256(src_pdf.read_bytes()).hexdigest()[:12]
            pages = pdf_page_count(src_pdf) or 0
            total_docs += 1
            total_pages += pages
            course_pages += pages

            entry = {
                "id": doc["id"],
                "featured": bool(doc.get("featured")),
                "docType": doc.get("docType", "notes"),
                "badge": doc.get("badge", ""),
                "title": doc["title"],
                "subtitle": doc.get("subtitle", ""),
                "pdfUrl": f"pdfs/{doc['slug']}",
                "downloadName": doc["downloadName"],
                "sizeBytes": size_bytes,
                "sizeText": human_size(size_bytes),
                "pdfSha256": pdf_sha,
                "pages": pages,
                "note": doc.get("note", ""),
                "tags": doc.get("tags", []),
            }
            if doc.get("pdfOutline"):
                entry["pdfOutline"] = doc["pdfOutline"]
            if doc.get("md"):
                md_path = ROOT / doc["md"]
                entry["sourceUrl"] = f"{repo_url}/blob/main/{doc['md']}"
                if md_path.is_file():
                    html_url, toc, sections = compile_markdown_to_web_html(
                        md_path, course["id"], doc["id"], entry["docType"], dist_dir, pandoc_bin
                    )
                    entry["htmlUrl"] = html_url
                    entry["toc"] = toc
                    total_articles += 1
                    # Index full section text for global instant search (skip compendium duplicates; index handbook as 1 doc entry)
                    if entry["docType"] == "handbook":
                        search_index.append({
                            "courseId": course["id"],
                            "courseName": course["name"],
                            "courseTheme": course.get("theme", "indigo"),
                            "docId": doc["id"],
                            "docTitle": doc["title"],
                            "docBadge": doc.get("badge", ""),
                            "sectionId": "",
                            "level": 0,
                            "title": doc["title"],
                            "body": doc.get("subtitle", ""),
                        })
                    else:
                        for sec in sections:
                            search_index.append({
                                "courseId": course["id"],
                                "courseName": course["name"],
                                "courseTheme": course.get("theme", "indigo"),
                                "docId": doc["id"],
                                "docTitle": doc["title"],
                                "docBadge": doc.get("badge", ""),
                                "sectionId": sec["id"],
                                "level": sec["level"],
                                "title": sec["title"],
                                "body": sec["body"],
                            })
            out_docs.append(entry)

        out_courses.append(
            {
                "id": course["id"],
                "name": course["name"],
                "category": course.get("category", ""),
                "theme": course.get("theme", "indigo"),
                "icon": course.get("icon", "book"),
                "summary": course.get("summary", ""),
                "docCount": len(out_docs),
                "totalPages": course_pages,
                "docs": out_docs,
            }
        )

    site_cfg = dict(config.get("site", {}))
    site_cfg["repoUrl"] = repo_url
    manifest = {
        "site": site_cfg,
        "stats": {
            "courseCount": len(out_courses),
            "docCount": total_docs,
            "totalPages": total_pages,
        },
        "updatedAt": now_str,
        "commit": git_short_sha(ROOT),
        "buildMeta": {
            "courseCommit": git_short_sha(ROOT),
            "skillCommit": git_short_sha(skill_dir) if (skill_dir and skill_dir.is_dir()) else "",
            "pandoc": tool_version([pandoc_bin, "--version"]),
        },
        "courses": out_courses,
        "changelog": parse_changelog(ROOT / "CHANGELOG.md"),
    }
    (dist_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (dist_dir / "search_index.json").write_text(
        json.dumps(search_index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(
        f"[dist] Built static portal in {dist_dir} "
        f"({len(out_courses)} courses, {total_docs} PDFs, {total_articles} web articles, "
        f"{len(search_index)} search sections, {total_pages} pages)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build multi-course PDFs and static portal dist/")
    parser.add_argument("--rebuild-pdfs", action="store_true", help="Recompile Markdown-backed PDFs via cn-doc-typeset")
    parser.add_argument(
        "--skill-dir",
        default=os.environ.get("CN_DOC_TYPESET_DIR", "/Users/lc/.gemini/config/skills/cn-doc-typeset"),
        help="Path to cn-doc-typeset repository",
    )
    parser.add_argument(
        "--python-bin",
        default="",
        help="Optional python executable (e.g. .venv/bin/python in CI); otherwise uses `uv run --with typst python3`",
    )
    parser.add_argument("--dist", default=str(ROOT / "dist"), help="Output directory for static site")
    parser.add_argument(
        "--repo-url",
        default=os.environ.get("REPO_URL", "https://github.com/Can1017/course-notes"),
        help="GitHub repository URL for source links",
    )
    args = parser.parse_args()

    config = json.loads((ROOT / "courses.json").read_text(encoding="utf-8"))

    skill_path = pathlib.Path(args.skill_dir)
    if args.rebuild_pdfs:
        py_cmd = [args.python_bin] if args.python_bin else ["uv", "run", "--with", "typst", "--with", "pymupdf", "python3"]
        rebuild_markdown_docs(config, skill_path, py_cmd)

    build_dist(config, pathlib.Path(args.dist), args.repo_url.rstrip("/"), skill_dir=skill_path)


if __name__ == "__main__":
    main()
