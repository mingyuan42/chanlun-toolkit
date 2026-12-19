#!/usr/bin/env bash
# 打包 WorkBuddy 技能市场（开放平台）可解析的 skill zip
# 用法：bash scripts/pack-skill.sh [输出目录，默认 dist]
# 产物：<输出目录>/a-share-chan-report-v<SKILL.md version>.zip
set -euo pipefail
cd "$(dirname "$0")/.."

SKILL_DIR="skill/a-share-chan-report"
OUT_DIR="${1:-dist}"
mkdir -p "$OUT_DIR"

python3 - "$SKILL_DIR" "$OUT_DIR" <<'EOF'
import os
import re
import sys
import zipfile

skill_dir, out_dir = sys.argv[1], sys.argv[2]
md = os.path.join(skill_dir, "SKILL.md")
text = open(md, encoding="utf-8").read()

m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
if not m:
    sys.exit("SKILL.md 缺少 YAML frontmatter")
fm = m.group(1)

required = [
    "name", "display_name", "display_name_en", "description",
    "description_zh", "description_en", "version", "author",
]
missing = [k for k in required if not re.search(rf"^{k}:\s*\S", fm, re.M)]
if missing:
    sys.exit(f"frontmatter 缺少开放平台必填字段: {', '.join(missing)}")

version = re.search(r"^version:\s*(\S+)", fm, re.M).group(1).strip("\"'")
allowed_top = {"SKILL.md", "scripts", "references", "templates"}
skip_dirs = {"__pycache__", ".git"}
skip_files = {".DS_Store"}

files = []
for root, dirs, names in os.walk(skill_dir):
    dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
    for n in sorted(names):
        if n in skip_files or n.endswith((".pyc", ".pyo", ".log")):
            continue
        full = os.path.join(root, n)
        rel = os.path.relpath(full, skill_dir)
        top = rel.split(os.sep)[0]
        if top not in allowed_top:
            sys.exit(f"发现开放平台不支持的顶层资源: {rel}")
        files.append((full, rel))

if "SKILL.md" not in [r for _, r in files]:
    sys.exit("缺少 SKILL.md")
if not any(r.startswith(("scripts/", "references/", "templates/")) for _, r in files):
    sys.exit("缺少子资源目录")

out = os.path.join(out_dir, f"a-share-chan-report-v{version}.zip")
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for full, rel in files:
        arc = os.path.join("a-share-chan-report", rel)
        z.write(full, arc)

with zipfile.ZipFile(out) as z:
    bad = [n for n in z.namelist() if "__pycache__" in n or n.endswith(".pyc")]
    if bad:
        sys.exit(f"zip 含缓存文件: {bad}")
    print(f"打包完成: {out} ({os.path.getsize(out)} B, {len(z.namelist())} 个文件)")
    for n in z.namelist():
        print("  " + n)
EOF
