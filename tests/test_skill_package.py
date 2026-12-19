#!/usr/bin/env python3
"""校验 skill 符合 WorkBuddy 技能市场（开放平台）基础结构与 frontmatter 要求。"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skill", "a-share-chan-report")

REQUIRED = [
    "name", "display_name", "display_name_en", "description",
    "description_zh", "description_en", "version", "author",
]
ALLOWED_TOP = {"SKILL.md", "scripts", "references", "templates"}


def main():
    md = os.path.join(SKILL, "SKILL.md")
    assert os.path.isfile(md), "缺少 SKILL.md"
    text = open(md, encoding="utf-8").read()
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "SKILL.md 缺少 YAML frontmatter"
    fm = m.group(1)
    for k in REQUIRED:
        assert re.search(rf"^{k}:\s*\S", fm, re.M), f"frontmatter 缺少必填字段: {k}"
    assert re.search(r"^name:\s*a-share-chan-report\s*$", fm, re.M), "name 应为 a-share-chan-report"
    assert re.search(r"^version:\s*\d+\.\d+\.\d+\s*$", fm, re.M), "version 应为 semver"
    assert not os.path.exists(os.path.join(SKILL, "assets")), "不应再使用 assets/，改用 templates/"

    tops = set()
    for root, dirs, files in os.walk(SKILL):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            if f.endswith((".pyc", ".pyo")):
                continue
            rel = os.path.relpath(os.path.join(root, f), SKILL)
            tops.add(rel.split(os.sep)[0])
    bad = tops - ALLOWED_TOP
    assert not bad, f"存在开放平台不支持的顶层资源: {sorted(bad)}"
    for need in ("scripts/chan_engine.py", "scripts/market_data.py",
                 "scripts/build_report.py", "templates/report_template.html"):
        assert os.path.isfile(os.path.join(SKILL, need)), f"缺少 {need}"
    print("skill package compatible: OK")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(f"FAIL: {e}")
        sys.exit(1)
