#!/usr/bin/env python3
"""
html_parser.py  —  H3C 命令参考 HTML 章节解析工具

从 corpus/ 下缓存的 H3C 命令参考 HTML 文件（command_ref/）中提取
命令信息，返回 List[AtomicCommand]。

HTML 结构特征（Comware V7 文档体系）：
  - 正文容器：<div id="documentContent">
  - 命令节标题：<h3> 标签，文字形如 "1.1.14  vlan"
  - 节内字段标识：<p class="Command">，内容为 【命令】/【视图】/【参数】/【举例】 等
  - 终端示例行：<p class="TerminalDisplay">
"""
import re
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup, Tag

# ------------------------------------------------------------------
# 内部辅助
# ------------------------------------------------------------------

# H3C 命令标题形如 "1.2.7  port trunk permit vlan"
_H3_CMD_RE = re.compile(r"^(\d+\.\d+\.\d+)\s+(.+)$")

# 参数行形如 "vlan-id1 ：VLAN的编号，取值范围为1～4094。"
_PARAM_LINE_RE = re.compile(r"^(\S+)\s*[：:]\s*(.+)$", re.S)

# 取值范围 "取值范围为1～4094" "取值范围为1~4094"
_RANGE_RE = re.compile(r"取值范围为?\s*(\d+)\s*[～~-]\s*(\d+)")

# 【命令】 字段 anchor 文字 -> 内部 key
_FIELD_MAP = {
    "【命令】": "command_block",
    "【视图】": "view",
    "【缺省情况】": "default_val",
    "【缺省用户角色】": "default_role",
    "【参数】": "params",
    "【使用指导】": "usage",
    "【举例】": "examples",
    "【相关命令】": "related",
}


def _text(tag: Tag) -> str:
    return tag.get_text(" ", strip=True)


def _is_command_anchor(tag: Tag) -> bool:
    return tag.name == "p" and "Command" in (tag.get("class") or [])


def _parse_params(nodes: list[Tag]) -> list[dict]:
    """把若干 <p class=MsoNormal> 节点解析为参数列表。
    每段 p 形如 "param-name ：描述" 或 "param-name 描述"。
    """
    params = []
    # 先把每段 p 文本独立收集，遇到 "{ a | b }" 这类元符号段直接跳过
    for n in nodes:
        t = _text(n)
        if not t:
            continue
        # 兼容全角/半角冒号
        m = re.match(r"^([\w\-/.]+(?:\s+to\s+[\w\-/.]+)?)\s*[：:]\s*(.+)$", t, re.S)
        if not m:
            # 没有冒号 → 视为续行，附加到上一个参数 description
            if params:
                params[-1]["description"] += " " + t
            continue
        name = m.group(1).strip()
        desc = m.group(2).strip()
        param: dict = {"name": name, "description": desc}
        rm = _RANGE_RE.search(desc)
        if rm:
            param["range"] = [int(rm.group(1)), int(rm.group(2))]
        params.append(param)
    return params


def _parse_examples(nodes: list[Tag]) -> list[str]:
    lines = []
    for n in nodes:
        cls = n.get("class") or []
        if "TerminalDisplay" in cls:
            lines.append(_text(n))
    return lines


def _nodes_between(start: Tag, stop_classes: tuple) -> list[Tag]:
    """收集 start 后、下一个 field anchor 或 h3 之前的节点"""
    nodes = []
    for sib in start.next_siblings:
        if sib.name in ("h1", "h2", "h3"):
            break
        if isinstance(sib, Tag) and _is_command_anchor(sib):
            break
        nodes.append(sib)
    return nodes


def _collect_fields(h3: Tag) -> dict[str, list[Tag]]:
    """按字段 anchor 切割 h3 后面的所有兄弟节点"""
    fields: dict[str, list[Tag]] = {}
    current_key: Optional[str] = None
    current_nodes: list[Tag] = []

    for sib in h3.next_siblings:
        if not isinstance(sib, Tag):
            continue
        if sib.name in ("h1", "h2", "h3"):
            break
        if _is_command_anchor(sib):
            # 保存上一段
            if current_key is not None:
                fields[current_key] = current_nodes
            label = _text(sib)
            current_key = _FIELD_MAP.get(label, label)
            current_nodes = []
        else:
            if current_key is not None:
                current_nodes.append(sib)
            # 如果还没遇到第一个 Command，存为 "preamble"（命令功能描述）
            else:
                fields.setdefault("preamble", []).append(sib)

    if current_key is not None and current_nodes:
        fields[current_key] = current_nodes

    return fields


# ------------------------------------------------------------------
# 公共接口
# ------------------------------------------------------------------

def parse_command_ref(html_path: Path, section_url: str = "") -> list[dict]:
    """
    解析一个命令参考 HTML 章节文件，返回 AtomicCommand 列表（未完整，
    缺少 id / model / vendor / version 等，由调用方补充）。
    """
    raw = html_path.read_bytes()
    soup = BeautifulSoup(raw, "lxml")
    doc = soup.find(id="documentContent")
    if not doc:
        return []

    section_title_el = soup.find(id="documentTitle")
    section_title = section_title_el.get_text(strip=True) if section_title_el else html_path.stem

    cmds = []
    for h3 in doc.find_all("h3"):
        h3_txt = _text(h3)
        m = _H3_CMD_RE.match(h3_txt)
        if not m:
            continue
        cmd_no = m.group(1).strip()   # e.g. "1.2.7"
        cmd_name = m.group(2).strip() # e.g. "port trunk permit vlan"

        # 跳过纯 display 命令（仅查询类）
        # 可视需求放开
        # if cmd_name.startswith("display "):
        #     continue

        fields = _collect_fields(h3)

        # --- command_template：取 【命令】 中第一条非 undo 行 ---
        command_lines = []
        for n in fields.get("command_block", []):
            t = _text(n)
            if t:
                command_lines.append(t)
        if not command_lines:
            continue  # 无命令语法，跳过
        # 找第一条非 undo 的行
        main_syntax = next((l for l in command_lines if not l.startswith("undo ")), command_lines[0])

        # --- undo_command ---
        undo_syntax = next((l for l in command_lines if l.startswith("undo ")), None)

        # --- view（视图）---
        view_nodes = fields.get("view", [])
        view = " ".join(_text(n) for n in view_nodes if _text(n)).strip()

        # --- description（功能说明来自 preamble）---
        preamble_nodes = fields.get("preamble", [])
        # 取第一段描述（第一个非空 p）
        description_lines = [_text(n) for n in preamble_nodes if _text(n)]
        description = description_lines[0] if description_lines else ""

        # --- default_value ---
        default_nodes = fields.get("default_val", [])
        default_value = " ".join(_text(n) for n in default_nodes if _text(n)).strip()

        # --- placeholders（参数表）---
        param_nodes = fields.get("params", [])
        placeholders = _parse_params(param_nodes)

        # --- usage_guide ---
        usage_nodes = fields.get("usage", [])
        usage_lines = [_text(n) for n in usage_nodes if _text(n)]
        usage_guide = "\n".join(usage_lines)

        # --- examples ---
        example_nodes = fields.get("examples", [])
        examples = _parse_examples(example_nodes)
        # 也收集 examples 里的非 TerminalDisplay 作为注释
        example_comments = [
            _text(n) for n in example_nodes
            if isinstance(n, Tag) and "TerminalDisplay" not in (n.get("class") or [])
            and _text(n)
        ]

        # --- 生成基础 validation 规则 ---
        validation: list[dict] = []
        for ph in placeholders:
            if "range" in ph:
                validation.append({
                    "type": "range_check",
                    "param": ph["name"],
                    "min": ph["range"][0],
                    "max": ph["range"][1],
                    "message": f"{ph['name']} 取值范围 {ph['range'][0]}～{ph['range'][1]}",
                })

        cmd_rec = {
            # id 由 build_index 补充
            "chapter_no": cmd_no,
            "command_name": cmd_name,
            "command_template": main_syntax,
            "undo_command": undo_syntax,
            "context": view,
            "description": description,
            "default_value": default_value,
            "placeholders": placeholders,
            "usage_guide": usage_guide,
            "examples": examples,
            "example_comments": example_comments,
            "validation": validation,
            "doc_anchor": {
                "source_file": str(html_path),
                "section_title": section_title,
                "command_no": cmd_no,
                "url": section_url,
            },
            "subsystem": "",  # 由 build_index 按 catalog 填写
            "intent_tags": [],  # 由 build_index 生成
        }
        cmds.append(cmd_rec)

    return cmds
