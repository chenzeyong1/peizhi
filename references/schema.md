# 原子命令片段 JSON Schema

## 单条 AtomicCommand

```json
{
  "id": "H3C-S5560X-EI-6636-VLAN-001",
  "vendor": "H3C",
  "model": "S5560X-EI",
  "version": "6636",
  "subsystem": "VLAN",
  "intent_tags": ["创建VLAN", "配置VLAN", "新建VLAN", "新增VLAN"],
  "description": "创建 VLAN 并进入 VLAN 视图",
  "command_template": "vlan {vlan_id}",
  "context": "system-view",
  "placeholders": [
    {
      "name": "vlan_id",
      "type": "integer",
      "range": [1, 4094],
      "description": "VLAN ID"
    }
  ],
  "full_command_example": [
    "<H3C> system-view",
    "[H3C] vlan 100",
    "[H3C-vlan100] name office_network",
    "[H3C-vlan100] quit"
  ],
  "doc_anchor": {
    "source": "command_ref.pdf",
    "page": 152,
    "section": "2.1.2 vlan"
  },
  "validation": [
    {
      "rule": "range_check",
      "field": "vlan_id",
      "min": 1,
      "max": 4094,
      "severity": "error",
      "message": "VLAN ID 超出有效范围 1-4094"
    },
    {
      "rule": "reserved_check",
      "field": "vlan_id",
      "reserved": [1, 4094],
      "severity": "warning",
      "message": "VLAN 1 为默认 VLAN，4094 为厂商保留，不建议使用"
    }
  ],
  "related_commands": ["H3C-S5560X-EI-6636-VLAN-002", "H3C-S5560X-EI-6636-VLAN-003"],
  "version_range": {
    "min": "6600",
    "max": null
  }
}
```

## 字段说明

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `id` | string | ✅ | 全局唯一 ID，格式：`{VENDOR}-{MODEL}-{VERSION}-{SUBSYSTEM}-{SEQ}` |
| `vendor` | string | ✅ | 厂商（H3C） |
| `model` | string | ✅ | 型号（S5560X-EI） |
| `version` | string | ✅ | 软件版本号（6636） |
| `subsystem` | string | ✅ | 子系统，参见 subsystem_map.md |
| `intent_tags` | string[] | ✅ | 意图关键词列表，用于自然语言匹配，尽量覆盖同义词 |
| `description` | string | ✅ | 一句话描述该命令的作用 |
| `command_template` | string | ✅ | 命令模板，占位符用 `{name}` 表示 |
| `context` | string | ✅ | 命令所在视图（user-view / system-view / interface-view / vlan-view 等） |
| `placeholders` | object[] | ✅ | 占位符列表，每个含 name/type/range/description |
| `full_command_example` | string[] | ✅ | 完整操作步骤示例（含进视图、退出等） |
| `doc_anchor` | object | ✅ | 文档出处：source（文件名）、page（页码）、section（章节标题） |
| `validation` | object[] | ✅ | 校验规则列表，详见 validation_rules.md |
| `related_commands` | string[] | 否 | 相关联的命令 ID 列表（通常需要组合使用） |
| `version_range` | object | 否 | 适用版本范围，null 表示无上/下限 |

## fetch_config.py 完整输出结构

```json
{
  "query": {
    "vendor": "H3C",
    "model": "S5560X-EI",
    "version": "6636",
    "intent": "新建 VLAN",
    "subsystem": null
  },
  "meta": {
    "total": 3,
    "subsystems_covered": ["VLAN"],
    "doc_sources": ["command_ref.pdf"],
    "generated_at": "2026-05-29T14:48:00+08:00"
  },
  "commands": [
    /* AtomicCommand 数组 */
  ],
  "doc_references": [
    {
      "title": "H3C S5560X-EI 命令参考 V6636",
      "type": "command_ref",
      "local_path": "corpus/H3C/S5560X-EI/6636/command_ref.pdf",
      "download_url": "https://www.h3c.com/..."
    }
  ]
}
```

## index.json 存储格式

`index/H3C/S5560X-EI/6636/index.json` 为完整的 AtomicCommand 列表：

```json
{
  "meta": {
    "vendor": "H3C",
    "model": "S5560X-EI",
    "version": "6636",
    "built_at": "2026-05-29T10:00:00+08:00",
    "total": 42,
    "subsystems": ["VLAN", "Interface"]
  },
  "commands": [
    /* AtomicCommand 完整列表 */
  ]
}
```
