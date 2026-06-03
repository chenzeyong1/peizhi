# 校验规则规范（Validation Rules）

每条 `AtomicCommand` 的 `validation` 字段为规则对象数组，由 `validator.py` 在查询时执行，结果附加到返回 JSON 的 `validation_result` 字段。

## 通用字段（所有规则共有）

| 字段 | 说明 |
|------|------|
| `rule` | 规则类型（见下） |
| `field` | 被校验的 placeholder 名称 |
| `severity` | `error`（阻断）/ `warning`（提示）/ `info`（仅显示） |
| `message` | 校验失败时的提示文案（面向用户） |

工程师模式：`error` 也不阻断，只在返回 JSON 中标注，由 Auto Code 决策是否拦截。
普通用户模式（Phase 2）：`error` 由 Auto Code 渲染层拦截并给替代方案。

---

## 规则类型

### 1. `range_check` — 数值范围检查

```json
{
  "rule": "range_check",
  "field": "vlan_id",
  "min": 1,
  "max": 4094,
  "severity": "error",
  "message": "VLAN ID 超出有效范围 1-4094"
}
```

| 字段 | 说明 |
|------|------|
| `min` | 最小值（含） |
| `max` | 最大值（含） |

---

### 2. `reserved_check` — 保留值检查

```json
{
  "rule": "reserved_check",
  "field": "vlan_id",
  "reserved": [1, 4094],
  "severity": "warning",
  "message": "VLAN 1 为默认 VLAN，4094 为厂商保留，不建议使用"
}
```

| 字段 | 说明 |
|------|------|
| `reserved` | 保留值列表（可为整数或字符串） |

---

### 3. `regex_match` — 正则表达式格式检查

```json
{
  "rule": "regex_match",
  "field": "interface_name",
  "pattern": "^GigabitEthernet\\d+/\\d+/\\d+$",
  "severity": "error",
  "message": "接口名格式不正确，示例：GigabitEthernet1/0/1"
}
```

| 字段 | 说明 |
|------|------|
| `pattern` | Python 正则表达式（字符串） |

---

### 4. `dependency_check` — 前置依赖检查（由 Auto Code 消费）

```json
{
  "rule": "dependency_check",
  "field": "vlan_id",
  "depends_on": "vlan_exists",
  "severity": "error",
  "message": "使用该 VLAN 前，请先创建 VLAN {vlan_id}（命令片段 ID: H3C-S5560X-EI-6636-VLAN-001）"
}
```

> `dependency_check` 由 Auto Code 在渲染时自行实现，validator.py 不执行此规则，只把规则数据原样透传到返回 JSON，供 Auto Code 读取。

| 字段 | 说明 |
|------|------|
| `depends_on` | 前置条件标识符（Auto Code 自行映射到具体检查逻辑） |

---

## 校验结果字段（validator.py 追加到返回 JSON）

```json
{
  "id": "H3C-S5560X-EI-6636-VLAN-001",
  /* ... 其他字段 ... */
  "validation_result": {
    "passed": true,
    "issues": [
      {
        "rule": "reserved_check",
        "field": "vlan_id",
        "severity": "warning",
        "message": "VLAN 1 为默认 VLAN，不建议使用"
      }
    ]
  }
}
```

若 placeholder 的具体值未在查询时提供，`validation_result.passed = null`（表示未执行校验，待 Auto Code 在用户填值后再校验）。
