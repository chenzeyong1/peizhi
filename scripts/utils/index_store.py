#!/usr/bin/env python3
"""
index_store.py — index.json 读写封装
"""
import json
from pathlib import Path


def load_index(index_path: Path) -> dict:
    if index_path.exists():
        with index_path.open(encoding="utf-8") as f:
            return json.load(f)
    return {"meta": {}, "commands": [], "unparsed": []}


def save_index(data: dict, index_path: Path):
    index_path.parent.mkdir(parents=True, exist_ok=True)
    with index_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
