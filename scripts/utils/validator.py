#!/usr/bin/env python3
"""
validator.py — 命令片段 validation 规则引擎

输入：AtomicCommand 中的 validation 规则数组 + 用户实际填入的参数 dict
输出：[{param, ok, message}]

支持的规则类型：
  - range_check    取值范围
  - reserved_check 保留值（不可使用）
  - regex_match    正则
  - dependency_check 依赖另一个命令
"""
import re


def evaluate(validation_rules: list[dict], param_values: dict) -> list[dict]:
    results = []
    for rule in validation_rules or []:
        rtype = rule.get("type")
        param = rule.get("param")
        val = param_values.get(param)

        if val is None:
            # 该参数未提供，跳过该规则
            continue

        if rtype == "range_check":
            try:
                v = int(val)
                ok = rule["min"] <= v <= rule["max"]
            except (ValueError, TypeError):
                ok = False
            results.append({
                "param": param,
                "rule": rtype,
                "ok": ok,
                "message": (rule.get("message") or "") if not ok else "",
            })
        elif rtype == "reserved_check":
            reserved = set(rule.get("reserved", []))
            try:
                ok = int(val) not in reserved
            except (ValueError, TypeError):
                ok = str(val) not in reserved
            results.append({
                "param": param,
                "rule": rtype,
                "ok": ok,
                "message": rule.get("message", "") if not ok else "",
            })
        elif rtype == "regex_match":
            ok = bool(re.match(rule["pattern"], str(val)))
            results.append({
                "param": param,
                "rule": rtype,
                "ok": ok,
                "message": rule.get("message", "") if not ok else "",
            })
        elif rtype == "dependency_check":
            # 由调用方处理跨命令依赖；validator 仅报告未满足
            results.append({
                "param": param,
                "rule": rtype,
                "ok": True,
                "message": rule.get("message", ""),
            })
    return results
