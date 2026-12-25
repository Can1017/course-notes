#!/usr/bin/env python3
"""Assemble the 5-in-1 Cryptography review compendium Markdown from its 5 standalone modules."""
from __future__ import annotations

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
        (COURSE_DIR / "04_考前指南与速记/密码学基础_考纲总览与考前速记卡.md").read_text(encoding="utf-8")
    )
    p0 = shift_headings(p0, 1)
    p0 = "# 导读篇　复习索引、算法参数总表与速记卡\n\n" + p0

    p1 = strip_frontmatter(
        (COURSE_DIR / "01_复习资料/密码学基础_核心考点精讲.md").read_text(encoding="utf-8")
    )
    p1 = p1.replace("(figures/", "(01_复习资料/figures/")
    # Part 0 has Tables 1-3; shift Part 1 Tables 1-13 -> Tables 4-16
    p1 = replace_numbers(p1, "表", {i: i + 3 for i in range(1, 14)})

    p2 = strip_frontmatter(
        (COURSE_DIR / "02_经典题型与协议设计精解/密码学基础_计算证明与协议设计精解.md").read_text(encoding="utf-8")
    )
    # Shift Part 2 Tables 1-2 -> Tables 17-18
    p2 = replace_numbers(p2, "表", {1: 17, 2: 18})
    p2 = p2.replace(
        "# 第一部分　对称密码、工作模式与密码分析精解",
        "# 题型精解一　对称密码、工作模式与密码分析",
    )
    p2 = p2.replace(
        "# 第二部分　数论基础、DLP/IFP、RSA 与 ECC/SM2 计算精解",
        "# 题型精解二　数论基础、DLP/IFP、RSA 与 ECC/SM2",
    )
    p2 = p2.replace(
        "# 第三部分　双线性对、同态加密与秘密共享推导精解",
        "# 题型精解三　双线性对、同态加密与秘密共享",
    )
    p2 = p2.replace(
        "# 第四部分　前沿新进展与新颖开放协议分层示范（第 3 讲 HBS · 作业三 ZKP · PQC · 保底策略）",
        "# 题型精解四　前沿新进展与新颖开放协议分层示范",
    )

    p_past = strip_frontmatter(
        (COURSE_DIR / "05_往年真题专题/密码学基础_往年真题回忆与标准精解.md").read_text(encoding="utf-8")
    )
    p_past = p_past.replace(
        "# 第一部分　往年概念填空与名词简答回忆精解（9 项）",
        "# 往年真题一　往年概念填空与名词简答回忆精解",
    )
    p_past = p_past.replace(
        "# 第二部分　往年解答与协议设计大题标准精解（5 道大题）",
        "# 往年真题二　往年解答与协议设计大题标准精解",
    )

    p3 = strip_frontmatter(
        (COURSE_DIR / "03_模拟预测卷/密码学基础_期末闭卷模拟预测卷与解析.md").read_text(encoding="utf-8")
    )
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

    # Derive the edition date from the sources. Unrelated site rebuilds keep it stable.
    dates = [m[1] for path in COURSE_DIR.glob("0*/*.md")
             if (m := re.search(r"(?m)^date: (\d{4}-\d{2}-\d{2})$", path.read_text(encoding="utf-8")))]
    revision = max(dates, default="")
    frontmatter = f"""---
title: 《应用密码学》期末复习全书汇总
subtitle: 考前速记 · 核心精讲 · 经典与前沿精解 · 往年真题专题 · 闭卷模拟预测卷
author: 课程复习整理
org: 北京大学软件与微电子学院 · 2026 秋
date: {revision}
preset: notes
cover: true
---

"""
    combined = frontmatter + "\n\n<!-- pagebreak -->\n\n".join([p0, p1, p2, p_past, p3]) + "\n"
    out_md = COURSE_DIR / "密码学基础_期末复习全书汇总.md"
    out_md.write_text(combined, encoding="utf-8")
    print(f"[assemble] Generated {out_md.name} ({len(combined.splitlines())} lines)")
    return out_md


if __name__ == "__main__":
    assemble()
