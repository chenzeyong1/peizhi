#!/usr/bin/env bash
# install.sh — 一键在目标机器部署 h3c-config-helper Skill
#
# 用法（在目标机器上）：
#   1. 把整个目录拷贝到 ~/.codeflicker/remote-skills/h3c-config-helper/
#   2. cd ~/.codeflicker/remote-skills/h3c-config-helper
#   3. ./install.sh
#
# 前置依赖：
#   - Python >= 3.9
#   - pip 可访问 PyPI（或公司内网 pip 源）
#
set -euo pipefail

SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SKILL_DIR"

echo "==> Skill dir: $SKILL_DIR"

# ---- 1. 检查 Python ----
PY_BIN="${PYTHON:-python3}"
if ! command -v "$PY_BIN" >/dev/null 2>&1; then
    echo "ERROR: Python 3 not found. Set PYTHON=/path/to/python3 and retry."
    exit 1
fi
PY_VER=$("$PY_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
echo "==> Using $PY_BIN (Python $PY_VER)"

if "$PY_BIN" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)'; then
    :
else
    echo "ERROR: Python >= 3.9 required, got $PY_VER"
    exit 1
fi

# ---- 2. 创建 venv ----
if [ ! -d ".venv" ]; then
    echo "==> Creating virtualenv .venv ..."
    "$PY_BIN" -m venv .venv
else
    echo "==> .venv already exists, reusing"
fi

VENV_PIP=".venv/bin/pip"
VENV_PY=".venv/bin/python"

# ---- 3. 安装依赖 ----
echo "==> Installing dependencies ..."
"$VENV_PIP" install --upgrade pip >/dev/null
"$VENV_PIP" install -r requirements.txt

# ---- 4. 检查数据文件 ----
INDEX_FILE="index/H3C/S6520X-EI_S5560X-EI/R6636/index.json"
if [ ! -f "$INDEX_FILE" ]; then
    echo "==> WARNING: $INDEX_FILE not found"
    if [ -d "corpus/H3C/S6520X-EI_S5560X-EI/R6636/command_ref" ]; then
        echo "    Found HTML corpus, building index from local cache ..."
        "$VENV_PY" scripts/build_index.py
    else
        echo "    No corpus either. Crawling H3C website now (~30s) ..."
        "$VENV_PY" scripts/crawler.py
        "$VENV_PY" scripts/build_index.py
    fi
else
    echo "==> Found existing index: $INDEX_FILE"
fi

# ---- 5. 烟雾测试 ----
echo "==> Running smoke test ..."
"$VENV_PY" scripts/fetch_config.py query \
    --model S5560X-EI --version R6636 --intent "新建VLAN" --limit 1 \
    > /tmp/h3c_skill_smoke.json 2>/dev/null
if grep -q '"command_name": "vlan"' /tmp/h3c_skill_smoke.json; then
    echo "==> Smoke test PASSED"
else
    echo "==> Smoke test FAILED. Output:"
    cat /tmp/h3c_skill_smoke.json
    exit 2
fi

# ---- 6. 输出集成信息 ----
cat <<EOF

============================================================
  Skill 部署完成

  Python interpreter: $SKILL_DIR/.venv/bin/python
  CLI entry:          $SKILL_DIR/scripts/fetch_config.py

  Auto Code 后端调用示例:
    \$PY \$CLI query --model S5560X-EI --version R6636 --intent "新建VLAN"
============================================================
EOF
