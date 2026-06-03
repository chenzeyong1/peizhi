#!/usr/bin/env python3
"""
sync_model.py — 一键流水线

输入: --model S6520X-EI --version R6636
流程:
  1. resolve   → resolve_catalog 拿 catalog URL
  2. crawl     → crawl_catalog 抓所有章节 HTML
  3. parse     → parse_scenarios.parse_all 批量解析
  4. emit      → 产出 dist/sync-{model}-{version}.json（含 subtopics 数组，
                  可 merge 进 server/data/chapters-{version}.json）

退出码：0 / 10(resolve) / 20(crawl) / 30(parse) / 50(emit)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPTS_DIR.parent
DIST_DIR = SKILL_ROOT / "dist"

# 把 scripts 目录加到 sys.path 方便 import
sys.path.insert(0, str(SCRIPTS_DIR))

CST = timezone(timedelta(hours=8))


def step_resolve(model: str, version: str) -> dict:
    """Step 1: 解析 catalog URL。"""
    from resolve_catalog import resolve_catalog
    print(f"\n[1/4] resolve_catalog: {model} {version}", file=sys.stderr)
    r = resolve_catalog(model, version, kind="config_guide")
    if r["code"] != 0 or not r.get("config_guide_catalog"):
        print(f"  ❌ 失败: {r.get('message')}", file=sys.stderr)
        return {"ok": False, "step": "resolve", "exit_code": 10, "result": r}
    print(f"  ✅ family={r['family']}  via={r.get('resolved_via')}", file=sys.stderr)
    print(f"  ✅ catalog: {r['config_guide_catalog']}", file=sys.stderr)
    return {"ok": True, "step": "resolve", "result": r}


def step_crawl(model: str, version: str, catalog_url: str,
                sleep: float, force: bool) -> dict:
    """Step 2: 抓所有章节 HTML。"""
    from crawl_catalog import crawl_catalog
    print(f"\n[2/4] crawl_catalog: 串行抓章节（sleep={sleep}s）", file=sys.stderr)
    manifest = crawl_catalog(
        catalog_url, model, version, kind="cg", sleep=sleep, force=force,
    )
    if manifest.get("status") in ("list_failed", "no_chapters"):
        print(f"  ❌ 失败: {manifest.get('error', 'no chapters')}", file=sys.stderr)
        return {"ok": False, "step": "crawl", "exit_code": 20, "result": manifest}
    stats = manifest.get("stats", {})
    rate = stats.get("success_rate", 0)
    print(f"  ✅ {stats.get('ok', 0)} ok / {stats.get('skipped', 0)} skipped / "
          f"{stats.get('failed', 0)} failed (success_rate={rate})",
          file=sys.stderr)
    if rate < 0.8:
        print(f"  ⚠️  成功率 < 80%，仍继续", file=sys.stderr)
    return {"ok": True, "step": "crawl", "result": manifest}


def step_parse(model: str, version: str) -> dict:
    """Step 3: 批量解析。"""
    from parse_scenarios import parse_all
    print(f"\n[3/4] parse_scenarios.parse_all", file=sys.stderr)
    res = parse_all(model, version, kind="cg")
    if "error" in res:
        print(f"  ❌ 失败: {res['error']}", file=sys.stderr)
        return {"ok": False, "step": "parse", "exit_code": 30, "result": res}
    print(f"  ✅ chapters={res['chapters_total']}  scenarios={res['scenarios_total']}",
          file=sys.stderr)
    return {"ok": True, "step": "parse", "result": res}


def step_emit(model: str, version: str, ctx: dict) -> dict:
    """Step 4: 产出 dist/sync-{model}-{version}.json。

    输出结构（可 merge 进 web 端 chapters JSON）:
    {
      meta: {model, version, generated_at, catalog_url, family},
      subtopics: [
        {
          no, title, url,
          html_size, parsed, scenario_count,
          status: "ready" | "partial" | "pending",
          status_note,
          local_path
        }
      ],
      summary: {total, ready, partial, pending, failed}
    }

    手工 merge 步骤：
      1. 复制本 JSON 给前端开发
      2. 在 server/data/chapters-{version}.json 找到对应章节（用 catalog 推断或人工指定）
      3. 把本文件 subtopics 数组替换/合并进去
    """
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\n[4/4] emit: 产出 dist/sync-{model}-{version}.json", file=sys.stderr)

    resolve_r = ctx["resolve"]["result"]
    manifest = ctx["crawl"]["result"]
    parse_r = ctx["parse"]["result"]
    chapter_stats = parse_r.get("chapter_stats", {})

    subtopics: list[dict] = []
    summary = {"total": 0, "ready": 0, "partial": 0, "pending": 0, "failed": 0}

    for ch in manifest.get("chapters", []):
        no = ch["no"]
        title = ch["title"]
        url = ch["url"]
        crawl_status = ch.get("status", "unknown")  # ok / skipped / failed
        st = chapter_stats.get(no, {}) if isinstance(chapter_stats, dict) else {}
        scenario_count = st.get("scenario_count", 0)
        parsed = st.get("parsed", False)
        html_size = st.get("html_size", ch.get("size", 0))

        # 状态判定
        if crawl_status == "failed":
            status = "pending"
            status_note = f"抓取失败: {ch.get('error', 'unknown')}"
            summary["failed"] += 1
            summary["pending"] += 1
        elif parsed and scenario_count > 0:
            status = "ready"
            status_note = f"已抓取 + 已收录 {scenario_count} 个典型配置场景"
            summary["ready"] += 1
        elif crawl_status in ("ok", "skipped"):
            status = "partial"
            status_note = f"已抓取 HTML（{html_size} 字节），命令未提取"
            summary["partial"] += 1
        else:
            status = "pending"
            status_note = f"未抓取（status={crawl_status}）"
            summary["pending"] += 1

        subtopics.append({
            "no": no,
            "title": title,
            "url": url,
            "html_size": html_size,
            "parsed": parsed,
            "scenario_count": scenario_count,
            "status": status,
            "status_label": {"ready": "已支持", "partial": "部分支持", "pending": "待导入"}[status],
            "status_note": status_note,
            "local_path": st.get("local_path") or ch.get("local_path"),
        })
        summary["total"] += 1

    out = {
        "meta": {
            "model": model,
            "version": version,
            "generated_at": datetime.now(CST).isoformat(),
            "catalog_url": resolve_r.get("config_guide_catalog"),
            "family": resolve_r.get("family"),
            "config_guide_book": resolve_r.get("config_guide_book"),
            "resolved_via": resolve_r.get("resolved_via"),
        },
        "summary": summary,
        "subtopics": subtopics,
    }

    out_path = DIST_DIR / f"sync-{model}-{version}.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  ✅ {out_path}", file=sys.stderr)
    print(f"  ✅ summary: total={summary['total']} ready={summary['ready']} "
          f"partial={summary['partial']} pending={summary['pending']}",
          file=sys.stderr)
    return {"ok": True, "step": "emit", "result": out, "out_path": str(out_path)}


def main():
    ap = argparse.ArgumentParser(
        description="一键同步 H3C model+version 的配置指导到本地 → 产出 web 可用的 subtopics JSON"
    )
    ap.add_argument("--model", required=True, help="如 S6520X-EI / S5560X-EI")
    ap.add_argument("--version", required=True, help="如 R6636")
    ap.add_argument("--sleep", type=float, default=4.0, help="章节间睡眠秒数（默认 4）")
    ap.add_argument("--force", action="store_true", help="覆盖已抓的 HTML")
    ap.add_argument("--skip-crawl", action="store_true", help="跳过抓取（HTML 已存在时）")
    ap.add_argument("--skip-parse", action="store_true", help="跳过解析")
    ap.add_argument("--dry-run", action="store_true", help="仅 resolve，不抓不解析")
    ap.add_argument("--from-cache-only", action="store_true",
                     help="纯吃缓存：dist JSON 已存在则直接输出；未命中则 exit 11")
    args = ap.parse_args()

    # 缓存命中快通道
    if args.from_cache_only:
        out_path = SKILL_ROOT / "dist" / f"sync-{args.model}-{args.version}.json"
        if out_path.exists():
            sys.stderr.write(f"✅ cache hit: {out_path}\n")
            print(out_path.read_text(encoding="utf-8"), end="")
            return 0
        sys.stderr.write(
            f"❌ cache miss: {out_path} 不存在\n"
            f"   移除 --from-cache-only 并联网重抓，或先 git pull 拿别人的缓存\n"
        )
        return 11

    ctx: dict = {
        "model": args.model,
        "version": args.version,
        "started_at": datetime.now(CST).isoformat(),
    }

    # Step 1
    r1 = step_resolve(args.model, args.version)
    ctx["resolve"] = r1
    if not r1["ok"]:
        return r1["exit_code"]
    catalog_url = r1["result"]["config_guide_catalog"]

    if args.dry_run:
        print("\n[dry-run] 仅 resolve，已停止", file=sys.stderr)
        print(json.dumps({"resolve": r1["result"]}, ensure_ascii=False, indent=2))
        return 0

    # Step 2
    if not args.skip_crawl:
        r2 = step_crawl(args.model, args.version, catalog_url, args.sleep, args.force)
        ctx["crawl"] = r2
        if not r2["ok"]:
            return r2["exit_code"]
    else:
        print("\n[2/4] crawl: 跳过（--skip-crawl）", file=sys.stderr)
        # 从已存在的 manifest 读
        manifest_path = SKILL_ROOT / "corpus" / "H3C" / args.model / args.version / "cg" / "manifest.json"
        if manifest_path.exists():
            ctx["crawl"] = {"ok": True, "result": json.loads(manifest_path.read_text(encoding="utf-8"))}
        else:
            print(f"  ⚠️  manifest 不存在: {manifest_path}", file=sys.stderr)
            ctx["crawl"] = {"ok": True, "result": {"chapters": [], "stats": {}}}

    # Step 3
    if not args.skip_parse:
        r3 = step_parse(args.model, args.version)
        ctx["parse"] = r3
        if not r3["ok"]:
            return r3["exit_code"]
    else:
        print("\n[3/4] parse: 跳过（--skip-parse）", file=sys.stderr)
        ctx["parse"] = {"ok": True, "result": {"chapter_stats": {}, "scenarios_total": 0,
                                                 "chapters_total": 0}}

    # Step 4
    r4 = step_emit(args.model, args.version, ctx)
    ctx["emit"] = r4
    if not r4["ok"]:
        return 50

    # 终态摘要 → stdout
    print(json.dumps({
        "ok": True,
        "model": args.model,
        "version": args.version,
        "out_path": r4["out_path"],
        "summary": r4["result"]["summary"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
