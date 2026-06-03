#!/usr/bin/env python3
"""
build_index.py — 从 corpus/ 中的 HTML 章节文件构建 index.json

用法：
    python build_index.py
    python build_index.py --vendor H3C --model-family S6520X-EI_S5560X-EI --version R6636
    python build_index.py --doc-type command_ref   # 只处理命令参考（更适合生成 AtomicCommand）
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

# 将 scripts/ 加入路径以便引用 utils/
sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils.html_parser import parse_command_ref
from utils.index_store import load_index, save_index

CST = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT / "corpus"
INDEX_DIR = ROOT / "index"

# 意图标签生成：键 = 命令名精确匹配
_INTENT_TAGS_BY_CMD = {
    "vlan": ["创建VLAN", "新建VLAN", "划分VLAN", "VLAN配置"],
    "name": ["命名VLAN", "VLAN名称"],
    "description": ["描述", "添加描述"],
    "undo vlan": ["删除VLAN"],
    "port access vlan": ["access接口", "接入端口加入VLAN", "Access模式"],
    "port trunk permit vlan": ["trunk放行VLAN", "trunk配置", "干道允许VLAN"],
    "port trunk pvid": ["trunk缺省VLAN", "PVID配置"],
    "port hybrid vlan": ["hybrid配置", "Hybrid加入VLAN"],
    "port hybrid pvid": ["hybrid缺省VLAN"],
    "port link-type": ["设置接口类型", "access trunk hybrid 切换"],
    "shutdown": ["关闭接口"],
    "speed": ["接口速率", "速率配置"],
    "duplex": ["双工模式", "全双工", "半双工"],
    "display vlan": ["查看VLAN"],
    "display vlan brief": ["VLAN摘要"],
    "display interface": ["查看接口", "查询接口状态"],
    "interface": ["进入接口视图"],
    "interface vlan-interface": ["创建VLAN接口"],
    "mtu": ["MTU配置", "最大传输单元"],
    "default": ["恢复缺省配置"],
}

# 按命令名子串关联的辅助标签（用于命中相近命令）
_INTENT_TAGS_BY_KEYWORD = [
    (r"^port .*vlan$", ["端口VLAN配置"]),
    (r"^display ", ["查看", "查询"]),
]


def _gen_intent_tags(cmd_name: str, description: str) -> list[str]:
    tags: list[str] = []
    # 精确匹配
    if cmd_name in _INTENT_TAGS_BY_CMD:
        tags.extend(_INTENT_TAGS_BY_CMD[cmd_name])
    # 子串模式
    for pat, t in _INTENT_TAGS_BY_KEYWORD:
        if re.search(pat, cmd_name):
            tags.extend(t)
    return list(dict.fromkeys(tags))


def _make_id(vendor: str, model_family: str, version: str, cmd_no: str, cmd_name: str) -> str:
    """生成唯一 ID，如 H3C-S6520X-EI_S5560X-EI-R6636-1.2.7-port_trunk_permit_vlan"""
    name_slug = re.sub(r"\s+", "_", cmd_name.strip())[:40]
    return f"{vendor}-{model_family}-{version}-{cmd_no}-{name_slug}"


def build(args):
    # 遍历 corpus 目录结构
    for vendor_dir in CORPUS_DIR.iterdir():
        if not vendor_dir.is_dir():
            continue
        if args.vendor and vendor_dir.name != args.vendor:
            continue

        for fam_dir in vendor_dir.iterdir():
            if not fam_dir.is_dir():
                continue
            if args.model_family and fam_dir.name != args.model_family:
                continue

            for ver_dir in fam_dir.iterdir():
                if not ver_dir.is_dir():
                    continue
                if args.version and ver_dir.name != args.version:
                    continue

                # 读 catalog.json（可选，补充章节元信息）
                catalog_path = ver_dir / "catalog.json"
                catalog: dict = {}
                chapter_meta: dict[str, dict] = {}  # local_path -> meta
                if catalog_path.exists():
                    with catalog_path.open(encoding="utf-8") as f:
                        catalog = json.load(f)
                    for ch in catalog.get("chapters", []):
                        chapter_meta[ch["local_path"]] = ch

                index_path = (
                    INDEX_DIR / vendor_dir.name / fam_dir.name / ver_dir.name / "index.json"
                )
                existing = load_index(index_path)
                # 已存在命令按 id 建索引
                existing_by_id = {c["id"]: c for c in existing.get("commands", [])}

                new_commands: list[dict] = []
                unparsed: list[str] = []

                # 只处理 command_ref（命令参考是主权威源）
                cmd_ref_dir = ver_dir / "command_ref"
                if not cmd_ref_dir.is_dir():
                    print(f"  [skip] no command_ref dir: {cmd_ref_dir}", flush=True)
                    continue

                for html_file in sorted(cmd_ref_dir.glob("*.html")):
                    # 从 catalog 获取 subsystem + url
                    rel = str(html_file.relative_to(ROOT))
                    meta = chapter_meta.get(rel, {})
                    subsystem = meta.get("subsystem", "")
                    section_url = meta.get("url", "")

                    print(f"  parsing {html_file.name} ...", flush=True)
                    try:
                        cmds = parse_command_ref(html_file, section_url=section_url)
                    except Exception as e:
                        print(f"    ERROR: {e}", flush=True)
                        unparsed.append(str(html_file))
                        continue

                    for c in cmds:
                        cmd_id = _make_id(
                            vendor_dir.name, fam_dir.name, ver_dir.name,
                            c["chapter_no"], c["command_name"],
                        )
                        c["id"] = cmd_id
                        c["vendor"] = vendor_dir.name
                        c["model"] = catalog.get("models", [fam_dir.name])
                        c["version"] = ver_dir.name
                        c["subsystem"] = subsystem or _guess_subsystem(c["command_name"])
                        c["intent_tags"] = _gen_intent_tags(c["command_name"], c.get("description", ""))

                        new_commands.append(c)

                    print(f"    -> {len(cmds)} commands", flush=True)

                # 合并（新版本覆盖旧记录）
                merged = {**existing_by_id}
                for c in new_commands:
                    merged[c["id"]] = c

                index_data = {
                    "meta": {
                        "vendor": vendor_dir.name,
                        "model_family": fam_dir.name,
                        "models": catalog.get("models", []),
                        "version": ver_dir.name,
                        "built_at": datetime.now(CST).isoformat(),
                        "total": len(merged),
                    },
                    "commands": sorted(merged.values(), key=lambda x: x.get("chapter_no", "")),
                    "unparsed": unparsed,
                }
                save_index(index_data, index_path)
                print(
                    f"  index saved -> {index_path.relative_to(ROOT)} "
                    f"({len(merged)} commands, {len(unparsed)} unparsed)",
                    flush=True,
                )

    return 0


def _guess_subsystem(cmd_name: str) -> str:
    txt = cmd_name.lower()
    if "vlan" in txt:
        return "VLAN"
    if "port" in txt or "interface" in txt or "speed" in txt or "duplex" in txt:
        return "Interface"
    return "General"


def main():
    parser = argparse.ArgumentParser(description="Build index from HTML corpus")
    parser.add_argument("--vendor")
    parser.add_argument("--model-family")
    parser.add_argument("--version")
    parser.add_argument(
        "--doc-type",
        choices=["command_ref", "config_guide"],
        default="command_ref",
    )
    args = parser.parse_args()
    return build(args)


if __name__ == "__main__":
    sys.exit(main())
