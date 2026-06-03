# h3c-config-helper

> H3C 网络设备配置查询 Skill，CLI 工具，stdout 返回 JSON，供 Auto Code Web 后端 subprocess 调用。

## 当前覆盖范围（Phase 1）

| 厂商 | 型号 | 版本 | 子系统 | 状态 |
|------|------|------|--------|------|
| H3C | S5560X-EI | 6636 | VLAN | ✅ |
| H3C | S5560X-EI | 6636 | Interface | ✅ |
| H3C | S5130 | (待定) | — | ⏳ Phase 1 后期 |

## 快速开始

### 1. 安装依赖

```bash
cd ~/.codeflicker/remote-skills/h3c-config-helper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 准备语料

把 H3C 官方文档放入 `corpus/H3C/S5560X-EI/6636/`：
- `command_ref.pdf` — 命令参考手册
- `config_guide.pdf` — 配置指导

下载来源参考 `references/model_version_map.md`。

### 3. 构建索引

```bash
.venv/bin/python scripts/build_index.py --model S5560X-EI --version 6636
```

输出：`index/H3C/S5560X-EI/6636/index.json`。

### 4. 查询

```bash
.venv/bin/python scripts/fetch_config.py \
  --model S5560X-EI \
  --version 6636 \
  --intent "新建 VLAN" \
  --output json
```

## Auto Code 集成（Python 示例）

```python
import subprocess, json, os

SKILL_DIR = os.path.expanduser("~/.codeflicker/remote-skills/h3c-config-helper")

def query_h3c_config(model: str, version: str, intent: str = None, subsystem: str = None) -> dict:
    cmd = [
        f"{SKILL_DIR}/.venv/bin/python",
        f"{SKILL_DIR}/scripts/fetch_config.py",
        "--model", model,
        "--version", version,
        "--output", "json",
    ]
    if intent:
        cmd += ["--intent", intent]
    if subsystem:
        cmd += ["--subsystem", subsystem]

    result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    if result.returncode != 0:
        raise RuntimeError(f"Skill failed (code {result.returncode}): {result.stderr}")
    return json.loads(result.stdout)

# 使用
data = query_h3c_config("S5560X-EI", "6636", intent="新建 VLAN")
for cmd in data["commands"]:
    print(cmd["subsystem"], cmd["command_template"])
```

## Auto Code 集成（Node.js 示例）

```javascript
const { spawn } = require("child_process");
const path = require("path");
const os = require("os");

const SKILL_DIR = path.join(os.homedir(), ".codeflicker/remote-skills/h3c-config-helper");

function queryH3cConfig({ model, version, intent, subsystem }) {
  return new Promise((resolve, reject) => {
    const args = [
      path.join(SKILL_DIR, "scripts/fetch_config.py"),
      "--model", model,
      "--version", version,
      "--output", "json",
    ];
    if (intent) args.push("--intent", intent);
    if (subsystem) args.push("--subsystem", subsystem);

    const proc = spawn(path.join(SKILL_DIR, ".venv/bin/python"), args);
    let stdout = "", stderr = "";
    proc.stdout.on("data", d => (stdout += d));
    proc.stderr.on("data", d => (stderr += d));
    proc.on("close", code => {
      if (code !== 0) return reject(new Error(`exit ${code}: ${stderr}`));
      try { resolve(JSON.parse(stdout)); } catch (e) { reject(e); }
    });
  });
}
```

## 工程师视图 Tab 渲染建议

```python
TAB_ORDER = ["System", "Interface", "VLAN", "IP", "Routing", "ACL", "QoS", "STP", "Security"]

from collections import defaultdict

def group_by_subsystem(commands):
    tabs = defaultdict(list)
    for c in commands:
        tabs[c["subsystem"]].append(c)
    # 按 TAB_ORDER 排序，未列出的子系统放最后
    return sorted(tabs.items(), key=lambda kv: (TAB_ORDER.index(kv[0]) if kv[0] in TAB_ORDER else 999))
```

## 退出码说明

参见 `SKILL.md` 中"退出码"章节。

## 相关文档

- `SKILL.md` — Skill 调用协议（LLM Agent 视角）
- `references/schema.md` — 原子命令片段 JSON Schema
- `references/subsystem_map.md` — 子系统分类
- `references/validation_rules.md` — 校验规则规范
- `references/model_version_map.md` — 已支持型号 / 版本 / 文档下载来源
