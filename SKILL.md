---
name: h3c-config-helper
description: H3C 网络设备配置查询技能。根据设备型号 + 软件版本 + 自然语言意图（或子系统），返回结构化的"原子命令片段 JSON"，每条片段含命令模板、占位符、上下文、文档锚点、校验规则等 metadata。当前覆盖 H3C S5560X-EI（版本 6636），优先支持 VLAN 与 Interface 子系统。触发词：H3C、5560、S5560X-EI、S5130、网络配置、交换机配置、VLAN 配置、Trunk 配置、Access 配置、命令参考、网络设备命令、autocode、配置生成、配置校验。设计为 CLI 工具，供 Auto Code Web 后端通过 subprocess 调用，stdout 返回 JSON。
---

# h3c-config-helper

## 技能定位

为 H3C 网络设备的配置生成场景提供"原子命令片段查询"能力。Skill 只输出**单一原子片段数据**，由调用方（Auto Code / Agent）按需求做视图聚合（工程师视图按设备子系统切 Tab，普通用户视图按业务场景组合）。

## 适用场景

1. 用户在 Auto Code 平台选择"H3C S5560X-EI / 版本 6636"+ 输入"新建 VLAN" → 调本 Skill 拿命令片段 → 渲染配置 Tab
2. Agent 需要为某个 H3C 设备生成配置脚本 → 调本 Skill 拿原子命令 → 组装并校验
3. 用户需要查询某个命令在指定版本上的语法和参数范围 → 调本 Skill 按 subsystem 列出全部命令

## 不适用场景

- 非 H3C 厂商设备（Cisco、华为、新华三外）
- S5560X-EI 6636 之外的型号/版本（Phase 1 范围）
- 业务场景级别的整套配置编排（Phase 2 由 Auto Code 侧业务场景编排表完成）
- 自动校验规则推断（所有校验规则需人工写入 index.json）

---

## 标准调用流程

### Step 1：确认查询参数

必填：
- `model`：设备型号（支持模糊匹配，如 `5560` → `S5560X-EI`）
- `version`：软件版本号（如 `6636`）

选填（二选一即可，或都给）：
- `intent`：自然语言意图（如 `"新建 VLAN"`、`"配置上联 Trunk"`）
- `subsystem`：直接指定子系统（如 `VLAN`、`Interface`）

### Step 2：调用 CLI

```bash
python ~/.codeflicker/remote-skills/h3c-config-helper/scripts/fetch_config.py \
  --model S5560X-EI \
  --version 6636 \
  --intent "新建 VLAN" \
  --output json
```

### Step 3：解析返回的 JSON

返回结构：
```json
{
  "query": { "vendor": "H3C", "model": "...", "version": "...", "intent": "...", "subsystem": null },
  "meta": { "total": N, "subsystems_covered": [...], "doc_sources": [...], "generated_at": "..." },
  "commands": [ /* AtomicCommand 列表，详见 references/schema.md */ ],
  "doc_references": [ /* 关联的官方文档信息 */ ]
}
```

每条 `commands[i]` 包含：`id / vendor / model / version / subsystem / intent_tags / description / command_template / context / placeholders / full_command_example / doc_anchor / validation / related_commands / version_range`。

---

## 辅助 CLI：resolve_catalog（按 model+version 定位 catalog 页）

### 用途
当上层 UI 让用户选完 model + version 时，可以先调此 CLI 验证 H3C 官网是否真的存在该组合的整本配置指导/命令参考手册，并拿到 catalog 目录页 URL（用于跳转或抓取）。

### 用法
```bash
python ~/.codeflicker/remote-skills/h3c-config-helper/scripts/resolve_catalog.py \
  --model S6520X-EI --version R6636 --kind both --brief
```

参数：
- `--model`：如 `S6520X-EI` / `S5560X-EI`
- `--version`：`R6636` / `6636` / `R6636Pxx-12072`（自动抽数字段）
- `--kind`：`config_guide`（默认） / `command_ref` / `both`
- `--limit`：搜索结果取多少条（默认 30）
- `--brief`：不打印 all_titles 减少噪音

### 数据来源
POST https://www.h3c.com/cn/BizPortal/openpublic/search/official  
Body: `{"query":"<model> <version>","limit":"30","offset":0,...}`  
响应是 JSON，rows[].resources 部分结果含权威 `OFFICIAL_MANUAL_URL` 字段。

### 返回 JSON 关键字段
| 字段 | 含义 |
|---|---|
| `code` | 0=找到 / 2=未找到 catalog / 3=空结果 / 4=网络错误 |
| `config_guide_catalog` | 配置指导目录页 URL（`/Operation_Manual/<book>/00`）|
| `command_ref_catalog` | 命令参考目录页 URL（`/Command_Manual/<book>/00`）|
| `family` | 设备系列代号（如 `S6500`）|
| `product_url` | 产品系列总入口（永远稳定的兜底 URL）|
| `fallback_top1` | 没匹到 catalog 时给前端的最相关单页 |

### 退出码
与字段 `code` 同步：0 / 2 / 3 / 4

### 调用建议
1. UI 选完 model + version → 后端调本 CLI
2. `code === 0` → 拿 `config_guide_catalog` 跳转或喂给抓取流水线
3. `code === 2` → 用 `product_url` 让用户自己挑版本，或提示版本号可能错
4. `code === 4` → 提示网络问题，重试

---

## 一键同步 sync_model（V6.3+，含跨人缓存共享 V6.4）

### 用途
把"为 H3C 某型号 + 版本扩展配置数据"从 6 步人工降到 1 条命令；产物 commit 到 git 后，**别人 clone 即开箱可用，0 网络请求**。

### 流水线
```
resolve_catalog → crawl_catalog (串行+4s) → parse_scenarios --all → emit
                                                                     ↓
                              dist/sync-{model}-{version}.json （UI 直接吃）
```

### 完整抓取（首次/新型号）
```bash
cd ~/.codeflicker/remote-skills/h3c-config-helper
.venv/bin/python scripts/sync_model.py --model S6520X-EI --version R6636
# 约 2 分钟，产出 dist/sync-S6520X-EI-R6636.json
```

### 只读缓存（已收录型号，推荐 UI / server 后端调用）
```bash
.venv/bin/python scripts/sync_model.py --model S6520X-EI --version R6636 --from-cache-only
# 命中 → exit 0，stdout 即 JSON
# 未命中 → exit 11，stderr 提示先重抓或 git pull
```

### 常用 flags
| flag | 用途 |
|---|---|
| `--from-cache-only` | 纯读缓存，不联网（UI/CI 安全） |
| `--skip-crawl` | HTML 已抓过，只重跑 parse + emit |
| `--skip-parse` | 只 resolve + crawl，不解析 |
| `--dry-run` | 仅 resolve，验证 catalog URL |
| `--force` | 覆盖已存在 HTML |
| `--sleep N` | 章节间睡眠秒数（默认 4，H3C 风控） |

### 已收录型号（开箱即用）

| 型号 | 版本 | 章节 | 状态 | 缓存文件 |
|---|---|---|---|---|
| S6520X-EI | R6636 | 31 | 16 ready / 15 partial | `dist/sync-S6520X-EI-R6636.json` |
| S5560X-EI | R6636 | 同合订本 | 跑 sync_model 即出 | `dist/sync-S5560X-EI-R6636.json` |

> 新增型号请按下文流程贡献回主仓库，造福下一位使用者。

### 贡献新型号
```bash
# 1. 抓
python scripts/sync_model.py --model XXX --version YYY

# 2. 若 resolve 命中 fallback，把 cg_book/cr_book 加进 references/catalog_fallback_map.yaml

# 3. 提交
git add corpus/ index/ dist/ references/catalog_fallback_map.yaml
git commit -m "feat(cache): add XXX YYY"
git push
```

---



详见 `references/schema.md` 中的字段说明与示例。

## 子系统分类

详见 `references/subsystem_map.md`。Phase 1 覆盖：`VLAN`、`Interface`。

## 校验规则规范

详见 `references/validation_rules.md`。支持规则类型：`range_check`、`reserved_check`、`regex_match`、`dependency_check`。

## 型号-版本-文档对照

详见 `references/model_version_map.md`。

---

## 退出码（exit code）

| code | 含义 | 调用方处理建议 |
|------|------|---------------|
| 0 | 正常 | 解析 stdout JSON |
| 1 | 参数错误 | 显示 stderr 提示给用户 |
| 2 | 型号/版本未找到 | 提示用户检查型号和版本号 |
| 3 | 索引未建立 | 提示"文档库未初始化"，运行 `build_index.py` |
| 4 | 查无结果 | 提示"该意图暂无对应命令，尝试换个描述" |

---

## 维护说明

新增型号/版本流程：
1. 把官方文档放到 `corpus/H3C/<MODEL>/<VERSION>/`
2. 在 `references/model_version_map.md` 登记下载来源
3. 运行 `python scripts/build_index.py --model <MODEL> --version <VERSION>` 重建索引
4. 自动解析覆盖不到的子系统，按 `references/schema.md` 手工补 JSON 条目
