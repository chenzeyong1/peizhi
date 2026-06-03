#!/usr/bin/env python3
"""
demo.py — Auto Code 集成示例（Python 版）

模拟 Auto Code Web 后端：
  1. 用户在前端输入"型号 + 版本 + 自然语言意图"
  2. 后端通过 subprocess 调用 fetch_config.py CLI
  3. 把返回的 atomic commands 按 subsystem 分组渲染为 Tab

运行：
    cd ~/.codeflicker/remote-skills/h3c-config-helper
    .venv/bin/python scripts/demo.py
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYBIN = ROOT / ".venv" / "bin" / "python"
CLI = ROOT / "scripts" / "fetch_config.py"

# 渲染 Tab 顺序（来自 references/subsystem_map.md）
TAB_ORDER = ["VLAN", "Interface", "General"]


def call_skill(model: str, version: str, intent: str = "", subsystem: str = "",
               keyword: str = "", limit: int = 10) -> dict:
    """通过子进程调用 fetch_config.py CLI，解析 stdout JSON 返回。"""
    cmd = [
        str(PYBIN), str(CLI), "query",
        "--model", model, "--version", version,
        "--intent", intent, "--subsystem", subsystem,
        "--keyword", keyword, "--limit", str(limit),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if proc.returncode not in (0, 3):
        raise RuntimeError(f"CLI failed (exit {proc.returncode}): {proc.stderr}")
    return json.loads(proc.stdout)


def render_tabs(result: dict) -> str:
    """模拟前端 Tab 渲染：按 subsystem 分组打印。"""
    grouped: dict[str, list[dict]] = {}
    for c in result.get("commands", []):
        grouped.setdefault(c.get("subsystem", "General"), []).append(c)

    out_lines = []
    out_lines.append(f"匹配 {result['match_count']} 条命令片段")
    out_lines.append(
        f"设备: {result['vendor']} / {result['model_family']} / {result['version']}"
    )
    out_lines.append("")

    for tab in TAB_ORDER:
        cmds = grouped.get(tab, [])
        if not cmds:
            continue
        out_lines.append(f"┌─ Tab [{tab}]  ({len(cmds)} 条) ─────────────────")
        for c in cmds:
            out_lines.append(f"│ ▸ {c['command_name']} ({c['chapter_no']})")
            out_lines.append(f"│   语法 : {c['command_template']}")
            out_lines.append(f"│   视图 : {c.get('context', '')}")
            if c.get("placeholders"):
                phs = ", ".join(p["name"] for p in c["placeholders"])
                out_lines.append(f"│   参数 : {phs}")
            if c.get("validation"):
                out_lines.append(
                    f"│   校验 : {len(c['validation'])} 条 range_check 规则"
                )
            url = c.get("doc_anchor", {}).get("url", "")
            if url:
                out_lines.append(f"│   文档 : {url}")
            out_lines.append("│")
        out_lines.append("└────────────────────────────────────────────")
        out_lines.append("")

    if result.get("doc_references"):
        out_lines.append("文档来源：")
        for d in result["doc_references"]:
            out_lines.append(f"  - {d['title']}: {d['source_url']}")

    return "\n".join(out_lines)


def main():
    cases = [
        ("S5560X-EI", "R6636", "新建VLAN", "", ""),
        ("S6520X-EI", "R6636", "trunk放行vlan", "", ""),
        ("5560",      "R6636", "",            "Interface", ""),
    ]

    for model, version, intent, subsystem, kw in cases:
        print("=" * 70)
        print(f"  USER REQUEST: {model} {version}  intent='{intent}' subsystem='{subsystem}'")
        print("=" * 70)
        try:
            result = call_skill(model, version, intent=intent, subsystem=subsystem,
                                keyword=kw, limit=4)
        except Exception as e:
            print(f"  [ERROR] {e}")
            continue
        print(render_tabs(result))
        print()


if __name__ == "__main__":
    sys.exit(main())
