#!/usr/bin/env python3
"""
resolve_catalog.py — 通过 H3C 搜索 AJAX 接口，按 model + version 定位 catalog 页

接口（已通过 DevTools 实测，2026-06-02）：
  POST https://www.h3c.com/cn/BizPortal/openpublic/search/official
  Content-Type: application/json
  Body: {"query":"S6520X-EI 6636","officialCategory":"","officialName":"",
         "manualTypes":[],"publishedDateFrom":"","publishedDateTo":"",
         "limit":"30","offset":0}
  Response: {success, data:{total, rows:[{title, resources, summary, ...}]}}

数据结构观察：
  - row.resources 在不同结果里有两种形态：
    A) 面包屑型: ["交换机 > S6500系列 > S6520X-EI系列 > 配置调测 > 配置指导"]
    B) 结构化字典型: ["OFFICIAL_MANUAL_URL>https://...", "OFFICIAL_PRODUCT>交换机//...", ...]
  - title 里含 "配置指导-R6636Pxx-6W101" / "命令参考-R6636Pxx-6W101" 段
  - <em> 标签会包裹高亮字（关键词），用前需剥离

策略：
  1. 优先从 B 型 resources 抓 OFFICIAL_MANUAL_URL（最稳）
  2. 兜底：从 A 型 resources 抓 family，从 title 抓 book label，
     给用户返回 product 详情页 URL（H3C 永远稳定的导航入口）

CLI 用法：
    python scripts/resolve_catalog.py --model S6520X-EI --version R6636
    python scripts/resolve_catalog.py --model S6520X-EI --version 6636 --kind both --limit 30

返回 JSON 字段：
  code: 0=成功 / 2=未找到 catalog / 3=空结果 / 4=网络错误
  config_guide_catalog: 配置指导目录页 URL（确认型）
  command_ref_catalog:  命令参考目录页 URL（确认型）
  product_url:          产品系列总入口（永远可用的兜底）
  family:               "S6500"
  config_guide_book:    "H3C_S6520X_MS4600_CG_R6636Pxx-12072"（如能抽出）
  command_ref_book:     "H3C_S6520X_MS4600_CR_R6636Pxx-12073"
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Optional

import requests

SEARCH_API = "https://www.h3c.com/cn/BizPortal/openpublic/search/official"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_0) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
)
TIMEOUT_SEC = 15
DEFAULT_LIMIT = 30

# 回退映射表路径（Z1 产物）
FALLBACK_MAP_PATH = (
    __import__("pathlib").Path(__file__).resolve().parent.parent
    / "references" / "catalog_fallback_map.yaml"
)

# ─── 正则 ───
RE_HTML_TAG = re.compile(r"<[^>]+>")
RE_TRIM_CHAPTER = re.compile(r"/(\d{1,3})/?$")
RE_MANUAL_URL = re.compile(r"OFFICIAL_MANUAL_URL>(https?://[^\s\"]+)")
RE_PRODUCT_TYPE = re.compile(r"OFFICIAL_PRODUCT_TYPE>([^>\s]+?)(?:系列)?(?:\s*$|;)")
RE_BREADCRUMB_FAMILY = re.compile(r">\s*(S\d+[A-Za-z\-]*?)系列\s*>")
RE_BOOK_CG_URL = re.compile(r"(H3C_[A-Za-z0-9_]+_CG_[A-Za-z0-9\-]+)", re.IGNORECASE)
RE_BOOK_CR_URL = re.compile(r"(H3C_[A-Za-z0-9_]+_CR_[A-Za-z0-9\-]+)", re.IGNORECASE)
RE_BOOK_LABEL = re.compile(r"(配置指导|命令参考)-(R?\d{4,5}P[a-z]+-\d+)", re.IGNORECASE)


def _strip_html(s: str) -> str:
    return RE_HTML_TAG.sub("", s or "")


def _normalize_version(version: str) -> str:
    m = re.search(r"\d{4,5}", version)
    return m.group(0) if m else version.strip()


def _trim_to_catalog(url: str) -> str:
    """把 .../book/01 改成 .../book/00（catalog 目录页）。"""
    return RE_TRIM_CHAPTER.sub("/00", url)


def _build_catalog_url(family: str, model: str, book: str, kind: str) -> str:
    """根据 family + model + book id 构造 catalog 页 URL（H3C 官网稳定路径）。"""
    section = "Configure/Operation_Manual" if kind == "config_guide" else "Command/Command_Manual"
    return (
        f"https://www.h3c.com/cn/Service/Document_Software/Document_Center/Switches/"
        f"Catalog/{family}/{model}/{section}/{book}/00"
    )


# ─── 回退映射表（Z2）───
_FALLBACK_CACHE: Optional[list[dict]] = None


def _load_fallback_map() -> list[dict]:
    """读 references/catalog_fallback_map.yaml，缓存到模块级变量。"""
    global _FALLBACK_CACHE
    if _FALLBACK_CACHE is not None:
        return _FALLBACK_CACHE
    try:
        import yaml  # 已在 requirements.txt
        if not FALLBACK_MAP_PATH.exists():
            _FALLBACK_CACHE = []
            return _FALLBACK_CACHE
        with FALLBACK_MAP_PATH.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        _FALLBACK_CACHE = data.get("entries") or []
    except Exception:
        _FALLBACK_CACHE = []
    return _FALLBACK_CACHE


def _lookup_fallback(model: str, version_norm: str) -> Optional[dict]:
    """精确匹配 model + version_norm，返回 entry dict 或 None。"""
    for entry in _load_fallback_map():
        if entry.get("model", "").strip().lower() != model.strip().lower():
            continue
        v = str(entry.get("version", "")).strip()
        v_num_match = re.search(r"\d{4,5}", v)
        v_num = v_num_match.group(0) if v_num_match else v
        if v_num == version_norm:
            return entry
    return None


def _query_search_api(query: str, limit: int = DEFAULT_LIMIT) -> dict:
    payload = {
        "query": query,
        "officialCategory": "",
        "officialName": "",
        "manualTypes": [],
        "publishedDateFrom": "",
        "publishedDateTo": "",
        "limit": str(limit),
        "offset": 0,
    }
    headers = {
        "User-Agent": USER_AGENT,
        "Content-Type": "application/json",
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Referer": "https://www.h3c.com/cn/BizPortal/BaseSearch/advanced-search.html",
        "Origin": "https://www.h3c.com",
    }
    last_err: Optional[Exception] = None
    # 简单重试 2 次（H3C 偶发超时）
    for attempt in range(2):
        try:
            resp = requests.post(SEARCH_API, json=payload, headers=headers, timeout=TIMEOUT_SEC)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            last_err = e
    raise last_err  # type: ignore[misc]


def _extract_from_rows(rows: list[dict], model: str, version_norm: str) -> dict:
    """统一解析器：从 rows 抽 family / cg_url / cr_url / cg_book / cr_book。"""
    out: dict = {
        "family": None,
        "config_guide_catalog": None,
        "command_ref_catalog": None,
        "config_guide_book": None,
        "command_ref_book": None,
        "config_guide_label": None,  # title 里的 "R6636Pxx-6W101" 那种
        "command_ref_label": None,
    }

    for row in rows:
        title = _strip_html(row.get("title") or "")
        if version_norm not in title:
            continue
        # 从 title 抽 book label（A/B 型 resources 都适用）
        m = RE_BOOK_LABEL.search(title)
        if m:
            kind_zh, label = m.group(1), m.group(2)
            if kind_zh == "配置指导" and not out["config_guide_label"]:
                out["config_guide_label"] = label
            elif kind_zh == "命令参考" and not out["command_ref_label"]:
                out["command_ref_label"] = label

        # 解析 resources
        for res in row.get("resources") or []:
            res_clean = _strip_html(res)

            # B 型：OFFICIAL_MANUAL_URL>... 直接给出权威 URL
            url_m = RE_MANUAL_URL.search(res_clean)
            if url_m:
                url = _trim_to_catalog(url_m.group(1))
                if "/Configure/Operation_Manual/" in url and not out["config_guide_catalog"]:
                    out["config_guide_catalog"] = url
                    bk = RE_BOOK_CG_URL.search(url)
                    if bk:
                        out["config_guide_book"] = bk.group(1)
                elif "/Command/Command_Manual/" in url and not out["command_ref_catalog"]:
                    out["command_ref_catalog"] = url
                    bk = RE_BOOK_CR_URL.search(url)
                    if bk:
                        out["command_ref_book"] = bk.group(1)

            # B 型：OFFICIAL_PRODUCT_TYPE>S6500
            ptype_m = RE_PRODUCT_TYPE.search(res_clean)
            if ptype_m and not out["family"]:
                out["family"] = ptype_m.group(1).rstrip(";")

            # A 型：面包屑里抓 family
            if not out["family"]:
                bc_m = RE_BREADCRUMB_FAMILY.search(res_clean)
                if bc_m:
                    out["family"] = bc_m.group(1)

        # 已经全有了就早退
        if out["family"] and out["config_guide_catalog"] and out["command_ref_catalog"]:
            break

    return out


def resolve_catalog(model: str, version: str, kind: str = "config_guide",
                     limit: int = DEFAULT_LIMIT) -> dict:
    version_norm = _normalize_version(version)
    query = f"{model.strip()} {version_norm}"

    result: dict = {
        "code": 0,
        "message": "",
        "model": model,
        "version": version,
        "version_normalized": version_norm,
        "query": query,
        "config_guide_catalog": None,
        "command_ref_catalog": None,
        "config_guide_book": None,
        "command_ref_book": None,
        "config_guide_label": None,
        "command_ref_label": None,
        "family": None,
        "product_url": None,
        "all_titles": [],
        "fallback_top1": None,
    }

    try:
        data = _query_search_api(query, limit=limit)
    except requests.RequestException as e:
        # 网络失败 → 先试 fallback map
        fb = _lookup_fallback(model, version_norm)
        if fb:
            family = fb.get("family")
            cg_book = fb.get("cg_book")
            cr_book = fb.get("cr_book")
            result["family"] = family
            if cg_book:
                result["config_guide_catalog"] = _build_catalog_url(family, model, cg_book, "config_guide")
                result["config_guide_book"] = cg_book
            if cr_book:
                result["command_ref_catalog"] = _build_catalog_url(family, model, cr_book, "command_ref")
                result["command_ref_book"] = cr_book
            result["product_url"] = (
                f"https://www.h3c.com/cn/Service/Document_Software/Document_Center/"
                f"Switches/Catalog/{family}/{model}/"
            )
            result["resolved_via"] = "fallback_map(offline)"
            result["message"] = f"搜索接口不可用（{type(e).__name__}），已回退到本地映射表"
            # 判定 kind 是否满足
            return _finalize_result(result, kind, rows_count=0)
        result["code"] = 4
        result["message"] = f"搜索接口请求失败: {type(e).__name__}: {e}"
        return result
    except (ValueError, json.JSONDecodeError) as e:
        result["code"] = 4
        result["message"] = f"搜索接口返回非 JSON: {e}"
        return result

    if not data.get("success"):
        result["code"] = 4
        result["message"] = f"搜索接口 success=false: {data.get('message')}"
        return result

    rows = (data.get("data") or {}).get("rows") or []
    result["all_titles"] = [_strip_html(r.get("title", "")) for r in rows[:10]]

    if not rows:
        result["code"] = 3
        result["message"] = f"搜索 '{query}' 未返回任何结果"
        return result

    parsed = _extract_from_rows(rows, model, version_norm)
    result.update(parsed)

    # 兜底 product_url（family 找到就能给）
    if result["family"]:
        result["product_url"] = (
            f"https://www.h3c.com/cn/Service/Document_Software/Document_Center/"
            f"Switches/Catalog/{result['family']}/{model}/"
        )

    # ─── Z2: 当 catalog URL 没拿到时，回退查 fallback map ───
    if not result["config_guide_catalog"] or not result["command_ref_catalog"]:
        fb = _lookup_fallback(model, version_norm)
        if fb:
            family = fb.get("family") or result["family"]
            cg_book = fb.get("cg_book")
            cr_book = fb.get("cr_book")
            if family and not result["family"]:
                result["family"] = family
            if family and cg_book and not result["config_guide_catalog"]:
                result["config_guide_catalog"] = _build_catalog_url(family, model, cg_book, "config_guide")
                result["config_guide_book"] = cg_book
            if family and cr_book and not result["command_ref_catalog"]:
                result["command_ref_catalog"] = _build_catalog_url(family, model, cr_book, "command_ref")
                result["command_ref_book"] = cr_book
            if family and not result["product_url"]:
                result["product_url"] = (
                    f"https://www.h3c.com/cn/Service/Document_Software/Document_Center/"
                    f"Switches/Catalog/{family}/{model}/"
                )
            result["resolved_via"] = "fallback_map"
        else:
            result.setdefault("resolved_via", "search_api")
    else:
        result["resolved_via"] = "search_api"

    # 判定成功
    need_cg = kind in ("config_guide", "both")
    need_cr = kind in ("command_ref", "both")
    missing = []
    if need_cg and not result["config_guide_catalog"]:
        missing.append("配置指导")
    if need_cr and not result["command_ref_catalog"]:
        missing.append("命令参考")

    if missing:
        result["code"] = 2
        result["message"] = (
            f"未在前 {len(rows)} 条结果中提取到 {' / '.join(missing)} 的 catalog URL；"
            f"family={result['family']}；"
            f"已尝试从 OFFICIAL_MANUAL_URL 字段和 title 解析"
            + (f"；可访问产品总入口 {result['product_url']}" if result['product_url'] else "")
        )
        if rows:
            r0 = rows[0]
            result["fallback_top1"] = {
                "title": _strip_html(r0.get("title", "")),
                "summary": _strip_html(r0.get("summary", ""))[:200],
            }
    else:
        result["message"] = f"成功命中（{len(rows)} 条结果，family={result['family']}）"

    return result


def _finalize_result(result: dict, kind: str, rows_count: int) -> dict:
    """根据 kind 判定 code，写 message。可被网络失败/正常路径共用。"""
    need_cg = kind in ("config_guide", "both")
    need_cr = kind in ("command_ref", "both")
    missing = []
    if need_cg and not result["config_guide_catalog"]:
        missing.append("配置指导")
    if need_cr and not result["command_ref_catalog"]:
        missing.append("命令参考")
    if missing:
        result["code"] = 2
        msg = f"未在前 {rows_count} 条结果或回退映射表中找到 {' / '.join(missing)} 的 catalog URL"
        if result.get("product_url"):
            msg += f"；可访问产品总入口 {result['product_url']}"
        result["message"] = msg
    else:
        if not result.get("message"):
            result["message"] = (
                f"成功命中（resolve_via={result.get('resolved_via', 'unknown')}）"
            )
    return result


# ─── CLI ───
def main():
    ap = argparse.ArgumentParser(
        description="通过 H3C 搜索接口定位配置指导/命令参考 catalog 页"
    )
    ap.add_argument("--model", required=True, help="如 S6520X-EI / S5560X-EI")
    ap.add_argument("--version", required=True, help="如 R6636 或 6636")
    ap.add_argument(
        "--kind", default="config_guide",
        choices=["config_guide", "command_ref", "both"],
    )
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    ap.add_argument("--brief", action="store_true", help="不打印 all_titles")
    args = ap.parse_args()

    result = resolve_catalog(args.model, args.version, kind=args.kind, limit=args.limit)
    if args.brief:
        result.pop("all_titles", None)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result["code"] if result["code"] in (0, 2, 3, 4) else 0


if __name__ == "__main__":
    sys.exit(main() or 0)
