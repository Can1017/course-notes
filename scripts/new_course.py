#!/usr/bin/env python3
"""Scaffold a new course directory with course.json and a starter Markdown note.

Usage:
  python3 scripts/new_course.py os-notes --name "操作系统" --category "专业课" --theme teal
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
THEMES = ("indigo", "crimson", "jade", "teal", "amber", "plum")


def main() -> None:
    ap = argparse.ArgumentParser(description="Create a new course folder under courses/")
    ap.add_argument("course_id", help="URL-safe lowercase course ID, e.g. operating-systems")
    ap.add_argument("--name", required=True, help="Display course name, e.g. 操作系统")
    ap.add_argument("--category", default="专业课", help="Category label (default: 专业课)")
    ap.add_argument("--theme", choices=THEMES, default="teal", help="Color theme for cover & accents")
    ap.add_argument("--summary", default="", help="Short 1-2 sentence course summary")
    args = ap.parse_args()

    cid = args.course_id.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,40}", cid):
        raise SystemExit("course_id must be lowercase alphanumeric/hyphen/underscore (2-41 chars).")

    course_dir = ROOT / "courses" / cid
    if course_dir.exists():
        raise SystemExit(f"Course directory already exists: {course_dir}")

    (course_dir / "figures").mkdir(parents=True, exist_ok=True)
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d")

    note_md_name = f"{args.name}_核心复习讲义.md"
    note_pdf_name = f"{args.name}_核心复习讲义.pdf"
    (course_dir / note_md_name).write_text(
        f"""---
title: 《{args.name}》核心复习讲义
subtitle: 核心知识点梳理与重点例题整理
author: 课程复习整理
date: {today}
preset: notes
cover: true
---

# 第 1 章　绪论与核心概念

> [!NOTE]
> **本章引子**：在此补充本章的背景与核心问题。

## 1.1 核心知识点

在此撰写正文内容。
""",
        encoding="utf-8",
    )

    course_cfg = {
        "id": cid,
        "name": args.name,
        "category": args.category,
        "theme": args.theme,
        "icon": "book",
        "summary": args.summary or f"《{args.name}》核心知识点、作业与专题复习整理。",
        "docs": [
            {
                "id": f"{cid}-core-notes",
                "featured": True,
                "docType": "notes",
                "badge": "核心讲义",
                "title": f"{args.name} · 核心复习讲义",
                "subtitle": "系统梳理课程核心知识点与重点题型。",
                "md": note_md_name,
                "pdf": note_pdf_name,
                "buildFromMd": True,
                "balance": True,
                "slug": f"{cid}/core-notes.pdf",
                "downloadName": note_pdf_name,
                "note": "核心考点梳理",
            }
        ],
    }
    (course_dir / "course.json").write_text(
        json.dumps(course_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Append to site.json courseOrder if not already present
    site_path = ROOT / "site.json"
    if site_path.is_file():
        site_cfg = json.loads(site_path.read_text(encoding="utf-8"))
        order = site_cfg.setdefault("courseOrder", [])
        if cid not in order:
            order.append(cid)
            site_path.write_text(
                json.dumps(site_cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )

    print(f"Created course '{cid}' at {course_dir.relative_to(ROOT)}/")
    print(f"  - {course_dir.relative_to(ROOT)}/course.json")
    print(f"  - {course_dir.relative_to(ROOT)}/{note_md_name}")
    print("Next: edit the Markdown file(s), then run:")
    print("  uv run --with typst --with pypdf --with pymupdf python3 scripts/build_site.py --rebuild-pdfs")


if __name__ == "__main__":
    main()
