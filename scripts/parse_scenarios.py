#!/usr/bin/env python3
"""
parse_scenarios.py
从 H3C 配置指导 HTML 中抽取"典型配置举例"小节，输出结构化 JSON。

输入：corpus/H3C/.../config_guide/09-vlan.html
输出：index/H3C/.../R6636/guide-vlan.json

数据结构：
{
  "meta": {model, version, doc_title, source_url, ...},
  "scenarios": [
    {
      "id": "1.10.1",
      "section_no": "1.10.1",
      "title": "基于端口的VLAN配置举例",
      "requirement": "组网需求...",
      "topology": "组网图描述...",
      "topology_image": null,
      "steps": [
        {"role": "Device A", "commands": ["system-view", "vlan 100", ...]},
        ...
      ],
      "verification": "验证文本",
      "source_url": "..."
    }
  ]
}
"""

import json
import re
import sys
from pathlib import Path
from bs4 import BeautifulSoup, Tag


SKILL_ROOT = Path(__file__).resolve().parent.parent
CORPUS_HTML = SKILL_ROOT / "corpus/H3C/S6520X-EI_S5560X-EI/R6636/config_guide/09-vlan.html"
OUTPUT_JSON = SKILL_ROOT / "index/H3C/S6520X-EI_S5560X-EI/R6636/guide-vlan.json"
SOURCE_URL = "https://www.h3c.com/cn/d_201906/1191659_30005_0.htm"


def text_of(elem) -> str:
    if elem is None:
        return ""
    return re.sub(r"\s+", " ", elem.get_text(" ", strip=True)).strip()


def is_heading(p: Tag) -> int:
    """返回标题层级 1~6，0 表示非标题。
    H3C 文档正文章节用 <h1>~<h6>，class 是 None；MsoToc1/2/3 是顶部目录链接。
    """
    if not isinstance(p, Tag):
        return 0
    if p.name in ("h1", "h2", "h3", "h4", "h5", "h6"):
        return int(p.name[1])
    return 0


def get_section_no_and_title(p: Tag) -> tuple[str, str]:
    """从标题段落里抽出 "1.10.1" 和 "基于端口的VLAN配置举例" """
    txt = text_of(p)
    m = re.match(r"^(\d+(?:\.\d+)*)\s+(.*)$", txt)
    if m:
        return m.group(1), m.group(2)
    return "", txt


def is_command_line(line: str) -> bool:
    """识别配置命令行（以 <Sysname> 或 [Sysname-xxx] 开头）"""
    return bool(re.match(r"^[<\[][A-Za-z][\w\-]*", line.strip()))


def extract_command(line: str) -> tuple[str, str]:
    """
    从 '[DeviceA-vlan100] port ten-gigabitethernet 1/0/1' 中提取：
    role='DeviceA', cmd='port ten-gigabitethernet 1/0/1'
    """
    s = line.strip()
    # 匹配 <Name> cmd 或 [Name-view] cmd
    m = re.match(r"^[<\[]([^\]\>\-]+?)(?:-[^\]\>]+)?[\]\>]\s*(.*)$", s)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return "", s


def parse_scenarios(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    content = soup.find("div", id="documentContent")
    if not content:
        return []

    # 收集所有顺序节点
    nodes = []
    for elem in content.find_all(["p", "h1", "h2", "h3", "h4", "h5", "h6"], recursive=True):
        is_h = is_heading(elem)
        txt = text_of(elem)
        if not txt:
            continue
        # 过滤掉 TOC（顶部 MsoToc1/2/3 链接段）
        cls = elem.get("class") or []
        if any(c.startswith("MsoToc") for c in cls):
            continue
        nodes.append({"tag": elem, "level": is_h, "text": txt})

    # 第一遍：找所有"典型配置举例"父节标题（如 "1.10 VLAN典型配置举例"）
    # 它通常 level=2，其下属 level=3 的子节点都是单个场景
    scenarios = []
    i = 0
    while i < len(nodes):
        node = nodes[i]
        # 一级场景父节，文字含"典型配置举例"
        if 1 <= node["level"] <= 3 and "典型配置举例" in node["text"]:
            parent_level = node["level"]
            # 向下找子场景（level == parent_level + 1）
            j = i + 1
            while j < len(nodes) and nodes[j]["level"] != parent_level:
                sub = nodes[j]
                if sub["level"] == parent_level + 1:
                    # 这是一个场景的标题，向下收集到下一个同级或更高级标题前
                    sec_no, sec_title = get_section_no_and_title(sub["tag"])
                    body_start = j + 1
                    body_end = body_start
                    while body_end < len(nodes):
                        nd = nodes[body_end]
                        if 0 < nd["level"] <= sub["level"]:
                            break
                        body_end += 1
                    scenario_body = nodes[body_start:body_end]
                    sc = build_scenario(sec_no, sec_title, scenario_body)
                    if sc:
                        scenarios.append(sc)
                    j = body_end
                else:
                    j += 1
            i = j
        else:
            i += 1

    return scenarios


def build_scenario(sec_no: str, sec_title: str, body_nodes: list[dict]) -> dict | None:
    """
    body_nodes 是该场景内的所有 <p>，按顺序分类：
      - 组网需求 / 组网图 / 配置步骤 / 验证配置 这4个子标题切分
    """
    if not body_nodes:
        return None

    sub_sections: dict[str, list[str]] = {}
    cur_key = "intro"
    sub_sections[cur_key] = []

    sub_title_keys = {
        "组网需求": "requirement",
        "组网图": "topology",
        "配置思路": "approach",
        "配置准备": "preparation",
        "配置步骤": "steps_raw",
        "验证配置": "verification",
        "配置文件": "config_file",
    }

    for nd in body_nodes:
        text = nd["text"]
        matched = False
        for kw, key in sub_title_keys.items():
            # 子标题通常是 "1. 组网需求" / "2. 组网图" 这种形式
            if re.match(rf"^\d+\.\s*{kw}", text):
                cur_key = key
                sub_sections.setdefault(cur_key, [])
                matched = True
                break
        if not matched:
            sub_sections.setdefault(cur_key, []).append(text)

    # 解析 steps_raw 为按角色分组的命令序列
    steps = parse_steps(sub_sections.get("steps_raw", []))

    sc = {
        "id": sec_no,
        "section_no": sec_no,
        "title": sec_title,
        "requirement": "\n".join(sub_sections.get("requirement", [])).strip(),
        "topology": "\n".join(sub_sections.get("topology", [])).strip(),
        "approach": "\n".join(sub_sections.get("approach", [])).strip(),
        "steps": steps,
        "verification": "\n".join(sub_sections.get("verification", [])).strip(),
        "source_url": SOURCE_URL,
    }
    # 过滤无命令的场景（可能不是真正的"举例"）
    if not steps:
        return None
    return sc


def parse_steps(lines: list[str]) -> list[dict]:
    """
    从配置步骤段里识别每个 Device 的命令序列。
    "(1) 配置Device A" → 进入 DeviceA section
    "<DeviceA> system-view" → role=DeviceA, cmd=system-view
    """
    roles: dict[str, list[str]] = {}
    current_role = None

    for raw in lines:
        # 检测 "(1) 配置 Device A" / "1. Device A 的配置"
        m_role = re.match(r"^\(?(\d+)\)?[\.\s]+(?:配置)?\s*([A-Za-z][A-Za-z\s\d]*?)(?:的配置)?$", raw)
        if m_role:
            role_name = m_role.group(2).strip().replace(" ", "")
            if role_name not in roles:
                roles[role_name] = []
            current_role = role_name
            continue

        if is_command_line(raw):
            role, cmd = extract_command(raw)
            if not current_role and role:
                current_role = role
                roles.setdefault(current_role, [])
            if current_role:
                if cmd:
                    roles[current_role].append(cmd)
            continue

        # 段落里可能直接含命令（被空格连接）
        # 如 "<DeviceA> system-view [DeviceA] vlan 100"
        if "<" in raw or "[" in raw:
            chunks = re.split(r"(?=[<\[][A-Za-z])", raw)
            for ch in chunks:
                ch = ch.strip()
                if is_command_line(ch):
                    role, cmd = extract_command(ch)
                    if not current_role and role:
                        current_role = role
                        roles.setdefault(current_role, [])
                    if current_role and cmd:
                        roles[current_role].append(cmd)

    return [{"role": r, "commands": cmds} for r, cmds in roles.items() if cmds]


def main():
    if not CORPUS_HTML.exists():
        print(f"[ERROR] HTML not found: {CORPUS_HTML}", file=sys.stderr)
        sys.exit(1)

    html = CORPUS_HTML.read_text(encoding="utf-8")
    scenarios = parse_scenarios(html)

    output = {
        "meta": {
            "vendor": "H3C",
            "model_family": "S6520X-EI_S5560X-EI",
            "models": ["S6520X-EI", "S5560X-EI", "S6520-SI", "S5560X-HI", "S5000-EI", "MS4600"],
            "version": "R6636",
            "doc_type": "config_guide",
            "doc_title": "VLAN配置（典型配置举例）",
            "source_url": SOURCE_URL,
            "total_scenarios": len(scenarios),
        },
        "scenarios": scenarios,
    }

    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"[OK] Parsed {len(scenarios)} scenarios")
    for s in scenarios:
        cmd_count = sum(len(r["commands"]) for r in s["steps"])
        print(f"  - {s['id']} {s['title']}: {len(s['steps'])} roles, {cmd_count} cmds")
    print(f"\n[OK] Wrote: {OUTPUT_JSON} ({OUTPUT_JSON.stat().st_size} bytes)")


# ─── Z4: 批量解析整个 corpus 目录 ───
def parse_all(model: str, version: str, kind: str = "cg") -> dict:
    """遍历 corpus/H3C/{model}/{version}/{kind}/*.html，逐章解析典型配置举例。

    输出（写入 index/H3C/{model}/{version}/）：
      - scenarios.json    所有章节的场景合集（沿用单章节 schema）
      - chapter_stats.json {chapter_no: {title, scenario_count, parsed: bool, html_size}}

    Returns:
      {model, version, kind, chapters_total, scenarios_total, chapter_stats}
    """
    from datetime import datetime, timezone, timedelta
    CST = timezone(timedelta(hours=8))

    corpus_dir = SKILL_ROOT / "corpus" / "H3C" / model / version / kind
    index_dir = SKILL_ROOT / "index" / "H3C" / model / version
    index_dir.mkdir(parents=True, exist_ok=True)

    if not corpus_dir.exists():
        return {
            "model": model, "version": version, "kind": kind,
            "error": f"corpus dir not found: {corpus_dir}",
            "chapters_total": 0, "scenarios_total": 0, "chapter_stats": {},
        }

    # 读 manifest（如有，作为权威章节列表）
    manifest_path = corpus_dir / "manifest.json"
    manifest_chapters: dict[str, dict] = {}
    if manifest_path.exists():
        try:
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            for ch in mf.get("chapters", []):
                manifest_chapters[ch["no"]] = ch
        except Exception:
            pass

    # 遍历 cg 目录所有 HTML
    chapter_stats: dict[str, dict] = {}
    all_scenarios: list[dict] = []
    html_files = sorted(corpus_dir.glob("*.html"))
    for html_path in html_files:
        # 文件名：NN-标题.html
        m = re.match(r"^(\d{2})-(.+)\.html$", html_path.name)
        if not m:
            continue
        no, title_slug = m.group(1), m.group(2)
        ch_meta = manifest_chapters.get(no, {})
        ch_title = ch_meta.get("title") or title_slug
        ch_url = ch_meta.get("url", "")

        try:
            html = html_path.read_text(encoding="utf-8")
            scenarios = parse_scenarios(html)
            for s in scenarios:
                # 给每个场景加上章节归属
                s["chapter_no"] = no
                s["chapter_title"] = ch_title
                s["source_url"] = ch_url or s.get("source_url", "")
                # 命名空间化 id
                s["id"] = f"{no}.{s.get('id', 'unknown')}"
            all_scenarios.extend(scenarios)
            chapter_stats[no] = {
                "no": no,
                "title": ch_title,
                "url": ch_url,
                "html_size": html_path.stat().st_size,
                "scenario_count": len(scenarios),
                "parsed": True,
                "local_path": str(html_path),
            }
        except Exception as e:
            chapter_stats[no] = {
                "no": no,
                "title": ch_title,
                "url": ch_url,
                "html_size": html_path.stat().st_size if html_path.exists() else 0,
                "scenario_count": 0,
                "parsed": False,
                "parse_error": f"{type(e).__name__}: {e}",
                "local_path": str(html_path),
            }

    # 写聚合
    scenarios_path = index_dir / "scenarios.json"
    scenarios_path.write_text(
        json.dumps({
            "meta": {
                "model": model, "version": version, "kind": kind,
                "generated_at": datetime.now(CST).isoformat(),
                "total_scenarios": len(all_scenarios),
                "chapters_with_scenarios": sum(
                    1 for s in chapter_stats.values() if s.get("scenario_count", 0) > 0
                ),
            },
            "scenarios": all_scenarios,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    stats_path = index_dir / "chapter_stats.json"
    stats_path.write_text(
        json.dumps({
            "meta": {
                "model": model, "version": version, "kind": kind,
                "generated_at": datetime.now(CST).isoformat(),
                "chapters_total": len(chapter_stats),
            },
            "chapters": chapter_stats,
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return {
        "model": model, "version": version, "kind": kind,
        "chapters_total": len(chapter_stats),
        "scenarios_total": len(all_scenarios),
        "chapter_stats": chapter_stats,
        "scenarios_path": str(scenarios_path),
        "stats_path": str(stats_path),
    }


if __name__ == "__main__":
    # CLI: 默认走单文件 main；--all 走批量
    import argparse
    ap = argparse.ArgumentParser(description="解析 H3C 配置指导 HTML")
    ap.add_argument("--all", action="store_true",
                     help="批量解析整个 corpus/H3C/{model}/{version}/{kind} 目录")
    ap.add_argument("--model", default="S6520X-EI_S5560X-EI")
    ap.add_argument("--version", default="R6636")
    ap.add_argument("--kind", default="cg", choices=["cg", "cr"])
    args, _unknown = ap.parse_known_args()

    if args.all:
        result = parse_all(args.model, args.version, args.kind)
        print(json.dumps({k: v for k, v in result.items() if k != "chapter_stats"},
                          ensure_ascii=False, indent=2))
        if "error" in result:
            sys.exit(2)
        sys.exit(0)
    else:
        main()
