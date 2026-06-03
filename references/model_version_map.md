# 型号 - 版本 - 文档下载来源

## Phase 1 支持清单

### H3C S5560X-EI / 版本 6636

| 文档类型 | 文件名 | 下载来源 | 下载日期 | 状态 |
|----------|--------|----------|----------|------|
| 命令参考 | `command_ref.pdf` | https://www.h3c.com/cn/Service/Document_Software/Document_Center/Switches/Catalog/S5560X/S5560X-EI/Configure/Operation_Manual/ | 待下载 | ⏳ |
| 配置指导 | `config_guide.pdf` | https://www.h3c.com/cn/Service/Document_Software/Document_Center/Switches/Catalog/S5560X/S5560X-EI/Configure/Operation_Manual/ | 待下载 | ⏳ |
| 配置举例 | `config_examples/` | https://www.h3c.com/cn/Service/Document_Software/Document_Center/Switches/Catalog/S5560X/S5560X-EI/Configure/Typical_Configuration_Example/ | 可选 | ⏳ |

> H3C 官方文档下载位置可能需要技术支持账号。若访问受限，参考下方"备选途径"。

### 备选途径

1. **H3C 资源中心**：https://www.h3c.com/cn/Service/Document_Software/Document_Center/
2. **新华三 Lab**：https://labs.h3c.com/
3. **官方技术支持热线**：400-810-0504
4. **企业内部知识库**：若公司有 H3C 文档镜像，优先使用内部源

---

## 计划支持清单（Phase 1 后期）

### H3C S5130（具体版本待定）

| 版本 | 文档来源 | 状态 |
|------|----------|------|
| TBD | TBD | ⏳ 待用户确认具体版本 |

---

## 维护规范

新增型号/版本时：
1. 在 `corpus/H3C/<MODEL>/<VERSION>/` 放置原始文档
2. 在本表追加一行记录（文件名、下载来源、下载日期）
3. 运行 `python scripts/build_index.py --model <MODEL> --version <VERSION>`
4. 在 `references/subsystem_map.md` 补充新覆盖的子系统（如需要）
