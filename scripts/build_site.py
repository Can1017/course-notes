#!/usr/bin/env python3
"""Multi-course review portal builder (modular per-course architecture):
1. Loads site.json and discovers courses/*/course.json (respecting site.json courseOrder).
2. Runs optional per-course preBuild hooks (e.g. compendium assembly) and rebuilds Markdown-backed PDFs
   via doc-typeset (supporting --balance global + local per-section pagination).
3. Compiles Markdown-backed docs into Web-Reading HTML fragments with stable heading anchors,
   content-hash deduplicated figure assets, per-question collapsible exam answers, and full-text search index.
4. Bundles self-hosted PDF.js & KaTeX into dist/vendor/ and copies static frontend files from web/.
5. Prints a post-build PDF quality audit summary (pages, links, pagination warnings) when pymupdf is available.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html as html_lib
from html.parser import HTMLParser
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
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


def resolve_course_file(course_dir: pathlib.Path, rel_or_repo_path: str) -> pathlib.Path:
    """Resolve a path declared in course.json (prefers course-relative, falls back to repo-relative)."""
    cand = course_dir / rel_or_repo_path
    if cand.exists() or not rel_or_repo_path.startswith("courses/"):
        return cand
    return ROOT / rel_or_repo_path


def load_portal_config() -> dict:
    """Load site.json + courses/*/course.json (falls back to legacy courses.json if site.json absent)."""
    site_path = ROOT / "site.json"
    if not site_path.is_file():
        legacy = ROOT / "courses.json"
        if legacy.is_file():
            cfg = json.loads(legacy.read_text(encoding="utf-8"))
            for c in cfg.get("courses", []):
                c["_dir"] = ROOT / "courses" / c["id"]
            return cfg
        raise FileNotFoundError("Missing site.json (and legacy courses.json)")

    site_cfg = json.loads(site_path.read_text(encoding="utf-8"))
    courses_root = ROOT / "courses"
    discovered: dict[str, dict] = {}
    for cj in sorted(courses_root.glob("*/course.json")):
        c = json.loads(cj.read_text(encoding="utf-8"))
        cid = c.get("id") or cj.parent.name
        c["id"] = cid
        c["_dir"] = cj.parent
        discovered[cid] = c

    ordered: list[dict] = []
    seen: set[str] = set()
    for cid in site_cfg.get("courseOrder", []):
        if cid in discovered:
            ordered.append(discovered[cid])
            seen.add(cid)
    for cid in sorted(discovered):
        if cid not in seen:
            ordered.append(discovered[cid])

    return {"site": site_cfg, "courses": ordered}


def run_declarative_compendium(course_dir: pathlib.Path, comp: dict) -> None:
    """Zero-code compendium builder for courses declaring `compendium: {outputMd, title, parts}`."""
    parts_md = []
    for p in comp.get("parts", []):
        src = resolve_course_file(course_dir, p)
        parts_md.append(strip_frontmatter(src.read_text(encoding="utf-8")))
    tz_bj = dt.timezone(dt.timedelta(hours=8))
    today = dt.datetime.now(tz_bj).strftime("%Y-%m-%d")
    fm = (
        f"---\n"
        f"title: {comp.get('title', '课程复习全书汇总')}\n"
        f"subtitle: {comp.get('subtitle', '')}\n"
        f"author: {comp.get('author', '课程复习整理')}\n"
        f"date: {today}\n"
        f"preset: {comp.get('preset', 'notes')}\n"
        f"cover: true\n"
        f"---\n\n"
    )
    out_md = resolve_course_file(course_dir, comp["outputMd"])
    out_md.write_text(fm + "\n\n<!-- pagebreak -->\n\n".join(parts_md) + "\n", encoding="utf-8")
    print(f"[compendium] Generated {out_md.relative_to(ROOT)}")


def rebuild_markdown_docs(config: dict, skill_dir: pathlib.Path, python_cmd: list[str]) -> None:
    build_script = skill_dir / "scripts" / "build_doc.py"
    if not build_script.exists():
        raise FileNotFoundError(f"Missing {build_script}. Set DOC_TYPESET_DIR or --skill-dir to skills/doc-typeset.")

    for course in config.get("courses", []):
        cdir: pathlib.Path = course["_dir"]
        if course.get("preBuild"):
            hook = resolve_course_file(cdir, course["preBuild"])
            print(f"[preBuild] {hook.relative_to(ROOT)}")
            subprocess.run([sys.executable, str(hook)], check=True, cwd=str(cdir))
        elif course.get("compendium") and course["compendium"].get("parts"):
            run_declarative_compendium(cdir, course["compendium"])

        for doc in course.get("docs", []):
            if not doc.get("buildFromMd"):
                continue
            md_path = resolve_course_file(cdir, doc["md"])
            pdf_path = resolve_course_file(cdir, doc["pdf"])
            cmd = python_cmd + [str(build_script), str(md_path), "--format", "pdf"]
            if doc.get("balance"):
                cmd.append("--balance")
            print(f"[build] {' '.join(cmd)}")
            subprocess.run(cmd, check=True, cwd=str(skill_dir))
            if pdf_path.exists():
                os.chmod(pdf_path, 0o644)


def audit_built_pdfs(config: dict, skill_dir: pathlib.Path) -> None:
    """Print a concise PDF pagination & visual audit summary for every course PDF."""
    scripts_dir = skill_dir / "scripts"
    if not (scripts_dir / "pdf_audit.py").is_file():
        raise FileNotFoundError("缺少 PDF 检查工具")
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    from pdf_audit import audit as audit_pdf
    failures = []

    print("\n[audit] PDF quality summary:")
    for course in config.get("courses", []):
        cdir: pathlib.Path = course["_dir"]
        for doc in course.get("docs", []):
            pdf_path = resolve_course_file(cdir, doc["pdf"])
            if not pdf_path.is_file():
                continue
            rep = audit_pdf(pdf_path)
            for row in rep["pages"]:
                for warning in row["warnings"]:
                    if warning.startswith(("异常字符", "页面渲染近乎全白", "文内链接目标无效", "内容可能超出纸面", "可能缺字")):
                        failures.append(f"{doc['id']} p.{row['page']} {warning}")
            if doc.get("requireToc") and not rep["internal_links"]:
                failures.append(f"{doc['id']} 缺少目录跳转")
            warns = [
                f"p.{row['page']}:{'/'.join(row['warnings'])}"
                for row in rep["pages"]
                if row["warnings"]
            ]
            status = "OK (0 warnings)" if not warns else ", ".join(warns)
            print(
                f"  - {doc['id']}: {rep['total']} pages, {rep['links']} links -> {status}"
            )

    if failures:
        raise RuntimeError("PDF 发布检查失败\n" + "\n".join(failures))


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


class _AnswerItems(HTMLParser):
    """Return source offsets of top-level list items without flattening nested lists."""

    def __init__(self, source):
        super().__init__()
        self.lines = [0, *(m.end() for m in re.finditer("\n", source))]
        self.depth = 0
        self.starts = []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in ("ol", "ul"):
            self.depth += 1
        elif tag == "li" and self.depth == 1:
            line, col = self.getpos()
            self.starts.append(self.lines[line - 1] + col)

    def handle_endtag(self, tag):
        if tag in ("ol", "ul"):
            self.depth -= 1


def _question_parts(source, expected):
    """Split an opted-in answer group by numbered H3s or a single top-level OL."""
    subheads = list(re.finditer(r"<h3\b[^>]*>\s*(\d+\.\d+)\s", source))
    if subheads:
        offsets = [m.start() for m in subheads] + [len(source)]
        units = [(m[1], source[offsets[i]:offsets[i + 1]]) for i, m in enumerate(subheads)]
    else:
        ordered = re.fullmatch(r'\s*<ol\b[^>]*>(.*)</ol>\s*', source, re.S)
        if not ordered:
            raise ValueError("逐题自测需要三级题号或有序列表")
        body = ordered[1]
        offsets = _AnswerItems(source).starts
        parts = [n - ordered.start(1) for n in offsets] + [len(body)]
        units = [(f"第 {i + 1} 题", f'<ol start="{i + 1}">{body[a:b]}</ol>')
                 for i, (a, b) in enumerate(zip(parts, parts[1:]))]
    if len(units) != expected or (subheads and source[:offsets[0]].strip()):
        raise ValueError(f"答案分组异常，预期 {expected} 道，解析出 {len(units)} 道")
    return units


def _answer_card(label, body):
    return (
        '<details class="exam-q-answer">\n'
        f'  <summary class="exam-q-summary"><span class="exam-q-title">{html_lib.escape(label)}</span>'
        '<span class="exam-q-hint"><span class="ea-closed">展开本题解析</span><span class="ea-open">收起</span></span></summary>\n'
        f'  <div class="exam-q-body">{body}</div>\n'
        '</details>\n'
    )


def wrap_exam_answers_collapsible(html_body: str, doc_type: str, answer_groups=None) -> str:
    """Wrap the reference-answer section (and each per-question H2 answer) in collapsed <details>."""
    if doc_type not in ("exam", "handbook"):
        return html_body
    pat = re.compile(
        r'(<h1\b[^>]*>[^<]*(?:参考答案与评分采分点|模拟预测卷解析)[^<]*</h1>)',
        flags=re.S,
    )
    m = pat.search(html_body)
    if not m:
        if answer_groups:
            raise ValueError("缺少答案标题")
        return html_body
    start = m.start()
    before = html_body[:start]
    # Appendices are independent practice and must remain outside the scored answers.
    appendix = re.search(r'<h1\b[^>]*>\s*附录', html_body[start:])
    end = start + appendix.start() if appendix else len(html_body)
    answers_html = html_body[start:end]

    h2_matches = list(re.finditer(r'(<h2\b[^>]*>[\s\S]*?</h2>)', answers_html))
    if answer_groups and len(h2_matches) != len(answer_groups):
        raise ValueError("答案大题数量与配置不一致")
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
            if answer_groups:
                parts.append(hm.group(1))
                for label, body in _question_parts(answers_html[hm.end():seg_end], answer_groups[idx]):
                    parts.append(_answer_card(label, body))
            else:
                parts.append(_answer_card(_html_to_plain_text(hm.group(1), max_len=80), seg_html))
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
    return before + wrapped + html_body[end:]


def compile_markdown_to_web_html(
    md_path: pathlib.Path,
    course_id: str,
    doc_id: str,
    doc_type: str,
    dist_dir: pathlib.Path,
    pandoc_bin: str,
    answer_groups=None,
) -> tuple[str, list[dict], list[dict]]:
    """Compile Markdown to HTML fragment with Scheme-D callouts, deduplicated assets, TOC & full-text sections."""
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
    html_body = re.sub(r"(<table\b[\s\S]*?</table>)", r'<div class="table-wrap">\1</div>', html_body)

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

    html_body = wrap_exam_answers_collapsible(html_body, doc_type, answer_groups)

    out_file = dist_dir / "articles" / course_id / f"{doc_id}.html"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(html_body, encoding="utf-8")
    os.chmod(out_file, 0o644)
    return f"articles/{course_id}/{doc_id}.html", toc, sections


def copy_vendor_assets(dist_dir: pathlib.Path) -> None:
    """Bundle minimal self-hosted PDF.js & KaTeX files into dist/vendor/."""
    nm = ROOT / "node_modules"
    vendor = dist_dir / "vendor"

    katex_src = nm / "katex" / "dist"
    if not (katex_src / "katex.min.js").is_file():
        raise FileNotFoundError("Missing node_modules/katex; run `npm install` first.")
    katex_dst = vendor / "katex"
    (katex_dst / "fonts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(katex_src / "katex.min.css", katex_dst / "katex.min.css")
    shutil.copy2(katex_src / "katex.min.js", katex_dst / "katex.min.js")
    for wf in (katex_src / "fonts").glob("*.woff2"):
        shutil.copy2(wf, katex_dst / "fonts" / wf.name)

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

    # Copy all static frontend files from web/ and cache-bust styles.css / app.js with content hashes
    web_dir = ROOT / "web"
    asset_hashes: dict[str, str] = {}
    for item in web_dir.iterdir():
        if item.is_file() and not item.name.startswith("."):
            if item.name != "index.html":
                shutil.copy2(item, dist_dir / item.name)
                if item.suffix in (".css", ".js"):
                    asset_hashes[item.name] = hashlib.sha256(item.read_bytes()).hexdigest()[:8]
    index_html = (web_dir / "index.html").read_text(encoding="utf-8")
    for fname, h in asset_hashes.items():
        index_html = index_html.replace(f'href="{fname}"', f'href="{fname}?v={h}"')
        index_html = index_html.replace(f'src="{fname}"', f'src="{fname}?v={h}"')
    (dist_dir / "index.html").write_text(index_html, encoding="utf-8")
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
        cdir: pathlib.Path = course["_dir"]
        out_docs = []
        course_pages = 0
        for doc in course.get("docs", []):
            src_pdf = resolve_course_file(cdir, doc["pdf"])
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
                md_path = resolve_course_file(cdir, doc["md"])
                rel_md = md_path.relative_to(ROOT).as_posix()
                entry["sourceUrl"] = f"{repo_url}/blob/main/{rel_md}"
                if md_path.is_file():
                    html_url, toc, sections = compile_markdown_to_web_html(
                        md_path, course["id"], doc["id"], entry["docType"], dist_dir, pandoc_bin, doc.get("answerGroups")
                    )
                    entry["htmlUrl"] = html_url
                    entry["toc"] = toc
                    total_articles += 1
                    if entry["docType"] == "handbook":
                        search_index.append({
                            "courseId": course["id"],
                            "courseName": course["name"],
                            "aliases": course.get("aliases", []),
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
                                "aliases": course.get("aliases", []),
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
                "aliases": course.get("aliases", []),
                "sectionAliases": course.get("sectionAliases", {}),
                "category": course.get("category", ""),
                "theme": course.get("theme", "indigo"),
                "icon": course.get("icon", "book"),
                "summary": course.get("summary", ""),
                "docCount": len(out_docs),
                "totalPages": course_pages,
                "docs": out_docs,
            }
        )

    site_cfg = {k: v for k, v in config.get("site", {}).items() if k != "courseOrder"}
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


def resolve_skill_dir(explicit: str | None = None) -> pathlib.Path:
    """Allow a standalone installation or the multi-skill checkout."""
    if explicit:
        root = pathlib.Path(explicit).expanduser()
        candidates = [root, root / "skills/doc-typeset"]
    else:
        candidates = [pathlib.Path.home() / d / "doc-typeset" for d in (
            ".codex/skills", ".agents/skills", ".gemini/config/skills",
            ".claude/skills", ".cursor/skills",
        )]
        candidates.extend([
            ROOT.parent / "typeset-skills/skills/doc-typeset",
            ROOT.parent.parent / "typeset-skills/skills/doc-typeset",
            pathlib.Path.home() / ".gemini/config/skills/cn-doc-typeset",
        ])
    for candidate in candidates:
        if (candidate / "scripts/build_doc.py").is_file():
            return candidate.resolve()
    return candidates[0].resolve()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build multi-course PDFs and static portal dist/")
    parser.add_argument("--rebuild-pdfs", action="store_true", help="Recompile Markdown-backed PDFs via doc-typeset")
    parser.add_argument(
        "--skill-dir",
        default=os.environ.get("DOC_TYPESET_DIR") or os.environ.get("CN_DOC_TYPESET_DIR"),
        help="Path to skills/doc-typeset or typeset-skills repository",
    )
    parser.add_argument(
        "--python-bin",
        default="",
        help="Optional python executable (e.g. .venv/bin/python in CI); otherwise uses `uv run --with typst --with pymupdf python3`",
    )
    parser.add_argument("--dist", default=str(ROOT / "dist"), help="Output directory for static site")
    parser.add_argument(
        "--repo-url",
        default=os.environ.get("REPO_URL", "https://github.com/Can1017/course-notes"),
        help="GitHub repository URL for source links",
    )
    args = parser.parse_args()

    config = load_portal_config()
    skill_path = resolve_skill_dir(args.skill_dir)

    if args.rebuild_pdfs:
        py_cmd = [args.python_bin] if args.python_bin else ["uv", "run", "--with", "typst", "--with", "pymupdf", "python3"]
        rebuild_markdown_docs(config, skill_path, py_cmd)
        audit_built_pdfs(config, skill_path)

    build_dist(config, pathlib.Path(args.dist), args.repo_url.rstrip("/"), skill_dir=skill_path if args.rebuild_pdfs else None)


if __name__ == "__main__":
    main()
