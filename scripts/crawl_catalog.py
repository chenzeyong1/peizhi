#!/usr/bin/env python3
"""
crawl_catalog.py — 输入 catalog 目录页 URL，自动列章节 → 串行抓全部 HTML

用法：
    python scripts/crawl_catalog.py \\
      --catalog-url https://www.h3c.com/.../H3C_S6520X_MS4600_CG_R6636Pxx-12072/00 \\
      --model S6520X-EI --version R6636

输出：
    corpus/H3C/{MODEL}/{VERSION}/cg/{no}-{slug}.html
    corpus/H3C/{MODEL}/{VERSION}/cg/manifest.json   章节列表 + 抓取状态

设计：
- 串行抓 + 4s sleep（H3C 风控敏感）
- 已存在的 HTML 默认跳过（幂等）
- 单章失败不阻塞整体，记到 manifest.json error 字段
- 整体成功率 < 80% 时 exit 1
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CST = timezone(timedelta(hours=8))
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
)
TIMEOUT_SEC = 30
DEFAULT_SLEEP = 4.0
ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = ROOT / "corpus"

# 章节单页 URL 形如 https://www.h3c.com/cn/d_202405/2124523_30005_0.htm
RE_CHAPTER_URL = re.compile(r"/cn/d_(\d{6})/\d+_30005_0\.htm$", re.IGNORECASE)
# 章节标题形如 "01-以太网接口配置" 或 "00-前言"
RE_CHAPTER_LABEL = re.compile(r"^(\d{2})[-－\s]+(.+)$")


def _slugify(s: str) -> str:
    """中文标题安全文件名：保留字母数字中文，其他换连字符。"""
    s = re.sub(r"[\s\\/:\*\?\"<>\|]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return s[:80]


def fetch_url(url: str, retries: int = 2) -> str:
    """串行抓单页 HTML，自动重试。返回响应文本。"""
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
                timeout=TIMEOUT_SEC,
            )
            resp.raise_for_status()
            if resp.encoding and resp.encoding.lower() in ("iso-8859-1",):
                resp.encoding = resp.apparent_encoding or "utf-8"
            return resp.text
        except requests.RequestException as e:
            last_err = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise last_err  # type: ignore[misc]


def list_chapters(catalog_url: str) -> list[dict]:
    """抓 catalog/00 页面，从导航树解析所有章节链接。

    Returns: [{no, title, url}]

    注意：H3C catalog 页常常聚合多本合订本，每本都有自己的 00-前言 等章节。
    本函数按 d_YYYYMM 路径段分组，挑出"章节数最多 + 含 01"的那一组返回，
    避免跨书污染。
    """
    html = fetch_url(catalog_url)
    soup = BeautifulSoup(html, "html.parser")

    # 第一步：扫所有候选链接，按 d_YYYYMM 分组
    # groups[ym] = list[{no, title, url}]
    groups: dict[str, list[dict]] = {}
    seen_urls: set[str] = set()

    for a in soup.find_all("a", href=True):
        href = a["href"]
        m_url = RE_CHAPTER_URL.search(href)
        if not m_url:
            continue
        ym = m_url.group(1)  # d_YYYYMM
        full = href if href.startswith("http") else f"https://www.h3c.com{href}"
        if full in seen_urls:
            continue
        seen_urls.add(full)

        text = a.get_text(" ", strip=True)
        m = RE_CHAPTER_LABEL.match(text)
        if not m:
            continue
        groups.setdefault(ym, []).append({
            "no": m.group(1),
            "title": m.group(2).strip(),
            "url": full,
        })

    if not groups:
        return []

    # 第二步：挑选最佳分组
    # 优先：包含 "01" 章节 + 章节数最多
    def _score(items: list[dict]) -> tuple[int, int]:
        nos = {it["no"] for it in items}
        has_01 = 1 if "01" in nos else 0
        return (has_01, len(items))

    best_ym = max(groups.keys(), key=lambda y: _score(groups[y]))
    chapters = groups[best_ym]

    # 同 no 去重（保留第一个）
    by_no: dict[str, dict] = {}
    for ch in chapters:
        by_no.setdefault(ch["no"], ch)
    chapters = sorted(by_no.values(), key=lambda c: c["no"])

    print(f"[list_chapters] 检出 {len(groups)} 个候选分组，"
          f"选中 d_{best_ym} 共 {len(chapters)} 章节",
          file=sys.stderr)
    return chapters


def crawl_catalog(catalog_url: str, model: str, version: str,
                   kind: str = "cg", sleep: float = DEFAULT_SLEEP,
                   force: bool = False) -> dict:
    """主流程：list_chapters → 串行抓 → 写 manifest.json。

    Args:
      kind: "cg"（配置指导）/ "cr"（命令参考）
    """
    out_dir = CORPUS_DIR / "H3C" / model / version / kind
    out_dir.mkdir(parents=True, exist_ok=True)

    started_at = datetime.now(CST).isoformat()
    print(f"[crawl_catalog] catalog: {catalog_url}", file=sys.stderr)
    print(f"[crawl_catalog] out: {out_dir}", file=sys.stderr)

    # 1. 列章节
    try:
        chapters = list_chapters(catalog_url)
    except Exception as e:
        return {
            "status": "list_failed",
            "error": f"{type(e).__name__}: {e}",
            "catalog_url": catalog_url,
            "out_dir": str(out_dir),
            "chapters": [],
        }
    if not chapters:
        return {
            "status": "no_chapters",
            "catalog_url": catalog_url,
            "out_dir": str(out_dir),
            "chapters": [],
        }
    print(f"[crawl_catalog] 共 {len(chapters)} 章节", file=sys.stderr)

    # 2. 串行抓
    results: list[dict] = []
    ok_count = 0
    skip_count = 0
    fail_count = 0
    for idx, ch in enumerate(chapters, 1):
        slug = _slugify(ch["title"])
        fname = f"{ch['no']}-{slug}.html"
        dest = out_dir / fname

        # 幂等
        if dest.exists() and not force:
            results.append({**ch, "status": "skipped", "size": dest.stat().st_size,
                             "local_path": str(dest)})
            skip_count += 1
            print(f"  [{idx}/{len(chapters)}] {ch['no']} {ch['title']} → skipped", file=sys.stderr)
            continue

        # 抓
        try:
            html_text = fetch_url(ch["url"])
            dest.write_text(html_text, encoding="utf-8")
            results.append({**ch, "status": "ok", "size": len(html_text),
                             "local_path": str(dest),
                             "fetched_at": datetime.now(CST).isoformat()})
            ok_count += 1
            print(f"  [{idx}/{len(chapters)}] {ch['no']} {ch['title']} → ok ({len(html_text)} bytes)",
                  file=sys.stderr)
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            results.append({**ch, "status": "failed", "error": err})
            fail_count += 1
            print(f"  [{idx}/{len(chapters)}] {ch['no']} {ch['title']} → FAILED: {err}",
                  file=sys.stderr)

        # 限速
        if idx < len(chapters) and sleep > 0:
            time.sleep(sleep)

    # 3. 写 manifest
    manifest = {
        "catalog_url": catalog_url,
        "model": model,
        "version": version,
        "kind": kind,
        "started_at": started_at,
        "finished_at": datetime.now(CST).isoformat(),
        "stats": {
            "total": len(chapters),
            "ok": ok_count,
            "skipped": skip_count,
            "failed": fail_count,
            "success_rate": round((ok_count + skip_count) / max(1, len(chapters)), 3),
        },
        "chapters": results,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[crawl_catalog] manifest → {manifest_path}", file=sys.stderr)
    return manifest


def main():
    ap = argparse.ArgumentParser(
        description="批量抓取 H3C catalog 目录页下所有章节 HTML"
    )
    ap.add_argument("--catalog-url", required=True, help="catalog/00 目录页 URL")
    ap.add_argument("--model", required=True, help="如 S6520X-EI")
    ap.add_argument("--version", required=True, help="如 R6636")
    ap.add_argument("--kind", default="cg", choices=["cg", "cr"],
                     help="cg=配置指导 / cr=命令参考")
    ap.add_argument("--sleep", type=float, default=DEFAULT_SLEEP,
                     help=f"章节间睡眠秒数（默认 {DEFAULT_SLEEP}）")
    ap.add_argument("--force", action="store_true", help="覆盖已存在的本地缓存")
    args = ap.parse_args()

    manifest = crawl_catalog(
        args.catalog_url, args.model, args.version,
        kind=args.kind, sleep=args.sleep, force=args.force,
    )

    # 输出到 stdout 给上游消费
    print(json.dumps(manifest, ensure_ascii=False, indent=2))

    # 退出码
    if manifest.get("status") in ("list_failed", "no_chapters"):
        return 2
    rate = manifest["stats"]["success_rate"]
    if rate < 0.8:
        sys.stderr.write(f"⚠️  整体成功率 {rate*100:.1f}% < 80%\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
