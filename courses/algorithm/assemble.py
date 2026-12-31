#!/usr/bin/env python3
"""Assemble the 5-in-1 Algorithm review compendium Markdown from its 5 standalone modules."""
from __future__ import annotations

import datetime as dt
import pathlib
import re

COURSE_DIR = pathlib.Path(__file__).resolve().parent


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


def assemble() -> pathlib.Path:
    p0 = strip_frontmatter(
        (COURSE_DIR / "04_考前指南与速记/算法分析与设计_考纲总览与考前速记小抄.md").read_text(encoding="utf-8")
    )
    p0 = shift_headings(p0, 1)
    p0 = p0.replace("## 三、考前两页终极速记小抄", "## 三、考前核心速记小抄")
    p0 = "# 导读篇　知识范围、答题规范与速记卡\n\n" + p0

    p1 = strip_frontmatter(
        (COURSE_DIR / "01_复习资料/算法分析与设计_核心考点精讲.md").read_text(encoding="utf-8")
    )
    p1 = p1.replace("(figures/", "(01_复习资料/figures/")
    # Part 0 has Tables 1-2; shift Part 1 Tables 1-11 -> Tables 3-13
    p1 = replace_numbers(p1, "表", {i: i + 2 for i in range(1, 12)})

    p2 = strip_frontmatter(
        (COURSE_DIR / "02_作业精解/算法分析与设计_平时作业标准精解.md").read_text(encoding="utf-8")
    )
    p2 = p2.replace("(figures/", "(02_作业精解/figures/")
    p2 = replace_numbers(p2, "表", {1: 14, 2: 15, 3: 16, 4: 17})
    p2 = replace_numbers(p2, "图", {1: 10})
    p2 = p2.replace(
        "# 第一部分　作业一原题与标准精解（基础知识、分治策略）",
        "# 作业一　原题与标准精解（基础知识、分治策略）",
    )
    p2 = p2.replace(
        "# 第二部分　作业二原题与标准精解（动态规划、贪心策略、回溯法）",
        "<!-- pagebreak -->\n\n# 作业二　原题与标准精解（动态规划、贪心策略、回溯法）",
    )

    p_past = strip_frontmatter(
        (COURSE_DIR / "05_往年真题专题/算法分析与设计_往年真题回忆与标准精解.md").read_text(encoding="utf-8")
    )
    p_past = p_past.replace(
        "# 第一部分　2023 秋季期末回忆真题精解（6 题完整版）",
        "# 往年真题一　2023 秋季期末回忆真题精解",
    )
    p_past = p_past.replace(
        "# 第二部分　2020 秋与 2019 秋经典回忆真题精解（已去重作业原题）",
        "# 往年真题二　2020 秋与 2019 秋经典回忆真题精解",
    )

    p3 = strip_frontmatter(
        (COURSE_DIR / "03_模拟预测卷/算法分析与设计_期末闭卷模拟预测卷与解析.md").read_text(encoding="utf-8")
    )
    p3 = p3.replace("(figures/", "(03_模拟预测卷/figures/")
    p3 = replace_numbers(p3, "表", {1: 18, 2: 19})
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

    dates = [m[1] for path in COURSE_DIR.glob("0*/*.md")
             if (m := re.search(r"(?m)^date: (\d{4}-\d{2}-\d{2})$", path.read_text(encoding="utf-8")))]
    today = max(dates, default=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d"))
    frontmatter = f"""---
title: 《算法分析与设计》期末复习全书汇总
subtitle: 知识速记 · 核心精讲 · 平时作业精解 · 往年真题专题 · 闭卷模拟预测卷
author: 课程复习整理
org: 北京大学软件与微电子学院 · 2026 秋
date: {today}
preset: notes
cover: true
---

"""
    combined = frontmatter + "\n\n<!-- pagebreak -->\n\n".join([p0, p1, p2, p_past, p3]) + "\n"
    out_md = COURSE_DIR / "算法分析与设计_期末复习全书汇总.md"
    out_md.write_text(combined, encoding="utf-8")
    print(f"[assemble] Generated {out_md.name} ({len(combined.splitlines())} lines)")
    return out_md


if __name__ == "__main__":
    assemble()
