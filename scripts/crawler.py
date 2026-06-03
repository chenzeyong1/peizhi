#!/usr/bin/env python3
"""
crawler.py - H3C 公开文档章节抓取器

从 H3C 官网抓取公开的章节级 HTML 页面，缓存到 corpus 目录。

用法：
    python crawler.py                           # 抓取 chapter_urls.yaml 中所有章节
    python crawler.py --vendor H3C --model-family S6520X-EI_S5560X-EI --version R6636
    python crawler.py --force                   # 覆盖已存在的本地缓存
    python crawler.py --doc-type command_ref    # 只抓命令参考
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
import yaml

CST = timezone(timedelta(hours=8))

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_YAML = ROOT / "references" / "chapter_urls.yaml"
CORPUS_DIR = ROOT / "corpus"


def load_chapter_urls(yaml_path: Path) -> dict:
    with yaml_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def fetch_one(url: str, dest: Path, force: bool = False, retries: int = 3) -> dict:
    """抓取单个 URL，返回 {status, http_code, size, error?}"""
    if dest.exists() and not force:
        return {
            "status": "skipped",
            "http_code": None,
            "size": dest.stat().st_size,
            "local_path": str(dest),
        }

    headers = {"User-Agent": USER_AGENT}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            if resp.status_code == 200:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(resp.content)
                return {
                    "status": "ok",
                    "http_code": 200,
                    "size": len(resp.content),
                    "local_path": str(dest),
                    "fetched_at": datetime.now(CST).isoformat(),
                }
            last_err = f"HTTP {resp.status_code}"
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
        if attempt < retries:
            time.sleep(3 * attempt)
    return {
        "status": "failed",
        "http_code": None,
        "size": 0,
        "local_path": str(dest),
        "error": last_err,
    }


def crawl(args):
    cfg = load_chapter_urls(Path(args.yaml or DEFAULT_YAML))

    overall = {"started_at": datetime.now(CST).isoformat(), "results": []}

    for vendor, vdata in (cfg.get("vendors") or {}).items():
        if args.vendor and args.vendor != vendor:
            continue

        for fam in vdata.get("model_families", []):
            if args.model_family and args.model_family != fam["id"]:
                continue
            fam_id = fam["id"]

            for ver, vinfo in (fam.get("versions") or {}).items():
                if args.version and args.version != ver:
                    continue

                base_dir = CORPUS_DIR / vendor / fam_id / ver
                base_dir.mkdir(parents=True, exist_ok=True)

                catalog = {
                    "vendor": vendor,
                    "model_family": fam_id,
                    "models": fam.get("models", []),
                    "manual_series": fam.get("manual_series"),
                    "version": ver,
                    "release_label": vinfo.get("release_label"),
                    "fetched_at": datetime.now(CST).isoformat(),
                    "chapters": [],
                    "failed": [],
                }

                for dt_id, dt_info in (vinfo.get("doc_types") or {}).items():
                    if args.doc_type and args.doc_type != dt_id:
                        continue

                    for ch in dt_info.get("chapters", []):
                        local = base_dir / dt_id / f"{ch['local_filename']}.html"
                        print(
                            f"[{vendor}/{fam_id}/{ver}/{dt_id}] {ch['chapter_no']}-{ch['title']}",
                            flush=True,
                        )
                        # 限流
                        time.sleep(args.sleep)
                        result = fetch_one(ch["url"], local, force=args.force)
                        record = {
                            "doc_type": dt_id,
                            "doc_type_title": dt_info.get("title"),
                            "chapter_no": ch["chapter_no"],
                            "title": ch["title"],
                            "subsystem": ch.get("subsystem"),
                            "url": ch["url"],
                            "local_path": str(local.relative_to(ROOT)),
                            "size": result.get("size"),
                            "status": result["status"],
                        }
                        if result["status"] == "failed":
                            record["error"] = result.get("error")
                            catalog["failed"].append(record)
                        else:
                            catalog["chapters"].append(record)
                        overall["results"].append(record)
                        print(
                            f"  -> {result['status']} ({result.get('size', 0)} bytes)",
                            flush=True,
                        )

                catalog_path = base_dir / "catalog.json"
                with catalog_path.open("w", encoding="utf-8") as f:
                    json.dump(catalog, f, ensure_ascii=False, indent=2)
                print(f"  catalog -> {catalog_path.relative_to(ROOT)}", flush=True)

    overall["finished_at"] = datetime.now(CST).isoformat()

    # 简要总结
    ok = sum(1 for r in overall["results"] if r["status"] == "ok")
    skipped = sum(1 for r in overall["results"] if r["status"] == "skipped")
    failed = sum(1 for r in overall["results"] if r["status"] == "failed")
    print(
        f"\nSummary: {ok} fetched, {skipped} skipped, {failed} failed "
        f"(total {len(overall['results'])})",
        flush=True,
    )
    return 0 if failed == 0 else 4


def main():
    parser = argparse.ArgumentParser(description="H3C documentation chapter crawler")
    parser.add_argument("--yaml", help="Path to chapter_urls.yaml")
    parser.add_argument("--vendor", help="Filter vendor (e.g., H3C)")
    parser.add_argument("--model-family", help="Filter model family id")
    parser.add_argument("--version", help="Filter version (e.g., R6636)")
    parser.add_argument(
        "--doc-type", choices=["command_ref", "config_guide"], help="Filter doc type"
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing files")
    parser.add_argument(
        "--sleep", type=float, default=4.0, help="Sleep seconds between requests"
    )
    args = parser.parse_args()

    return crawl(args)


if __name__ == "__main__":
    sys.exit(main())
