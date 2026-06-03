#!/usr/bin/env python3
"""
fetch_config.py — H3C 配置助手 CLI 主入口

供 Auto Code Web 后端通过 subprocess 调用，从 index.json 中检索匹配
的命令片段，按 AtomicCommand schema 通过 stdout 返回 JSON。

支持模式：
  query   按设备型号 + 版本 + 自然语言意图（或子系统）检索命令
  list    列出指定设备/版本下的所有命令
  validate  对单条命令的参数做规则校验

退出码：
  0   成功
  1   参数错误
  2   未找到匹配的型号/版本
  3   未找到匹配的命令片段
  4   内部错误
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional

# 让脚本可被任意 cwd 调用
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from utils.validator import evaluate  # noqa: E402

INDEX_DIR = ROOT / "index"


# ---------------- 型号 → model_family 解析 ----------------

def resolve_model_family(vendor: str, model: str, version: str) -> Optional[Path]:
    """根据型号查找对应的 index.json。
    支持模糊匹配：传入 'S5560X-EI' / '5560' / 's5560x-ei' 都能找到 S6520X-EI_S5560X-EI 共享语料。
    """
    vendor_dir = INDEX_DIR / vendor
    if not vendor_dir.is_dir():
        return None

    model_norm = model.upper().replace(" ", "")
    candidates = []
    for fam_dir in vendor_dir.iterdir():
        if not fam_dir.is_dir():
            continue
        ver_dir = fam_dir / version
        if not ver_dir.is_dir():
            continue
        idx_path = ver_dir / "index.json"
        if not idx_path.exists():
            continue
        # 检查 fam 名或 catalog 中的 models 列表
        with idx_path.open(encoding="utf-8") as f:
            data = json.load(f)
        models = [m.upper() for m in data.get("meta", {}).get("models", [])]
        fam_name = fam_dir.name.upper()

        # 完全匹配优先
        if model_norm in models or model_norm == fam_name:
            return idx_path
        # 子串匹配（用于 "5560" 这种缩写）
        if any(model_norm in m for m in models) or model_norm in fam_name:
            candidates.append(idx_path)

    return candidates[0] if candidates else None


# ---------------- 检索 ----------------

def search_commands(commands: list[dict], intent: str = "", subsystem: str = "",
                    keyword: str = "", limit: int = 20) -> list[dict]:
    """简单的包含式检索 + 评分排序。"""
    intent_lc = intent.lower()
    keyword_lc = keyword.lower()
    subsystem_lc = subsystem.lower()

    # 中文分词（jieba 可选）
    intent_tokens: list[str] = []
    if intent_lc:
        try:
            import jieba  # type: ignore
            intent_tokens = [
                t.strip() for t in jieba.cut_for_search(intent_lc)
                if t.strip() and len(t.strip()) >= 1
            ]
        except Exception:
            intent_tokens = re.findall(r"[\w\u4e00-\u9fa5]+", intent_lc)
        # 始终把整串和英文小串也算上
        intent_tokens.append(intent_lc)
        intent_tokens.extend(re.findall(r"[a-z0-9-]+", intent_lc))
        # 去重保序
        intent_tokens = list(dict.fromkeys([t for t in intent_tokens if t]))

    scored = []
    for c in commands:
        score = 0

        # 子系统过滤（硬条件）
        if subsystem and c.get("subsystem", "").lower() != subsystem_lc:
            continue

        haystack = " ".join([
            c.get("command_name", ""),
            c.get("description", ""),
            " ".join(c.get("intent_tags", [])),
            c.get("subsystem", ""),
        ]).lower()

        for tok in intent_tokens:
            if not tok:
                continue
            if tok in haystack:
                # tag 命中加权更高
                tag_text = " ".join(c.get("intent_tags", [])).lower()
                if tok in tag_text:
                    score += 5
                elif tok in c.get("command_name", "").lower():
                    score += 4
                else:
                    score += 1

        if keyword_lc:
            if keyword_lc in c.get("command_name", "").lower():
                score += 10
            elif keyword_lc in haystack:
                score += 2

        if not intent and not keyword:
            score = 1  # 全列模式

        if score > 0:
            scored.append((score, c))

    scored.sort(key=lambda x: (-x[0], x[1].get("chapter_no", "")))
    return [c for _, c in scored[:limit]]


# ---------------- 输出 ----------------

def format_output(matches: list[dict], meta: dict, query_info: dict) -> dict:
    return {
        "vendor": meta.get("vendor"),
        "model_family": meta.get("model_family"),
        "models": meta.get("models", []),
        "version": meta.get("version"),
        "query": query_info,
        "match_count": len(matches),
        "commands": matches,
        "doc_references": _collect_doc_refs(matches),
    }


def _collect_doc_refs(matches: list[dict]) -> list[dict]:
    seen = {}
    for c in matches:
        a = c.get("doc_anchor", {})
        url = a.get("url")
        title = a.get("section_title")
        if url and url not in seen:
            seen[url] = {
                "title": title,
                "type": "command_ref",
                "source_url": url,
                "local_path": str(Path(a.get("source_file", "")).relative_to(ROOT))
                                if a.get("source_file") else "",
            }
    return list(seen.values())


# ---------------- 主命令 ----------------

def cmd_query(args):
    idx_path = resolve_model_family(args.vendor, args.model, args.version)
    if not idx_path:
        sys.stderr.write(
            f"未找到 {args.vendor}/{args.model}/{args.version} 的索引文件\n"
        )
        return 2

    with idx_path.open(encoding="utf-8") as f:
        data = json.load(f)

    matches = search_commands(
        data.get("commands", []),
        intent=args.intent or "",
        subsystem=args.subsystem or "",
        keyword=args.keyword or "",
        limit=args.limit,
    )

    if not matches:
        sys.stderr.write("未匹配到命令片段\n")
        # 仍输出一个空骨架，方便调用方处理
        out = format_output([], data.get("meta", {}), {
            "intent": args.intent, "subsystem": args.subsystem, "keyword": args.keyword,
        })
        json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 3

    out = format_output(matches, data.get("meta", {}), {
        "intent": args.intent, "subsystem": args.subsystem, "keyword": args.keyword,
    })
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


def cmd_list(args):
    idx_path = resolve_model_family(args.vendor, args.model, args.version)
    if not idx_path:
        sys.stderr.write("索引未找到\n")
        return 2
    with idx_path.open(encoding="utf-8") as f:
        data = json.load(f)
    summary = [{
        "id": c["id"],
        "command_name": c["command_name"],
        "subsystem": c.get("subsystem"),
        "context": c.get("context"),
    } for c in data.get("commands", [])]
    json.dump({"meta": data.get("meta", {}), "commands": summary},
              sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


def cmd_validate(args):
    idx_path = resolve_model_family(args.vendor, args.model, args.version)
    if not idx_path:
        return 2
    with idx_path.open(encoding="utf-8") as f:
        data = json.load(f)

    target = next(
        (c for c in data["commands"] if c["id"] == args.id or c["command_name"] == args.id),
        None,
    )
    if not target:
        sys.stderr.write(f"找不到命令 {args.id}\n")
        return 3

    params = json.loads(args.params) if args.params else {}
    results = evaluate(target.get("validation", []), params)
    overall_ok = all(r["ok"] for r in results)
    json.dump({
        "command_id": target["id"],
        "command_name": target["command_name"],
        "params": params,
        "ok": overall_ok,
        "results": results,
    }, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if overall_ok else 5


def main():
    parser = argparse.ArgumentParser(description="H3C config helper CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    # query
    qp = sub.add_parser("query", help="检索命令片段")
    qp.add_argument("--vendor", default="H3C")
    qp.add_argument("--model", required=True, help="如 S5560X-EI / S6520X-EI / 5560")
    qp.add_argument("--version", required=True, help="如 R6636")
    qp.add_argument("--intent", default="", help="自然语言意图，如 '新建VLAN'")
    qp.add_argument("--subsystem", default="", help="VLAN / Interface 等")
    qp.add_argument("--keyword", default="", help="命令关键字")
    qp.add_argument("--limit", type=int, default=20)
    qp.set_defaults(func=cmd_query)

    # list
    lp = sub.add_parser("list", help="列出全部命令简览")
    lp.add_argument("--vendor", default="H3C")
    lp.add_argument("--model", required=True)
    lp.add_argument("--version", required=True)
    lp.set_defaults(func=cmd_list)

    # validate
    vp = sub.add_parser("validate", help="校验命令参数")
    vp.add_argument("--vendor", default="H3C")
    vp.add_argument("--model", required=True)
    vp.add_argument("--version", required=True)
    vp.add_argument("--id", required=True, help="命令 id 或命令名")
    vp.add_argument("--params", required=True, help="JSON 字符串")
    vp.set_defaults(func=cmd_validate)

    args = parser.parse_args()
    try:
        return args.func(args)
    except Exception as e:
        sys.stderr.write(f"内部错误: {type(e).__name__}: {e}\n")
        return 4


if __name__ == "__main__":
    sys.exit(main())
