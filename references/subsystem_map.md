# 子系统分类（Subsystem Map）

子系统是工程师视图 Tab 切分的依据，每条原子命令必须归属一个子系统。

## Phase 1 已支持

| 子系统 | 中文 | 描述 | 典型命令 |
|--------|------|------|----------|
| `VLAN` | 虚拟局域网 | VLAN 创建、命名、删除 | `vlan`、`name`、`description`、`undo vlan` |
| `Interface` | 接口配置 | 物理/逻辑接口、Trunk、Access、聚合 | `interface`、`port link-type`、`port trunk permit vlan`、`port access vlan` |

## Phase 1 后期 / Phase 2 待支持

| 子系统 | 中文 | 备注 |
|--------|------|------|
| `System` | 系统配置 | 主机名、时区、用户、密码 |
| `IP` | 三层与 IP | IP 地址、VLANIF、ARP |
| `Routing` | 路由 | 静态路由、OSPF、BGP |
| `STP` | 生成树 | STP/RSTP/MSTP |
| `LinkAggregation` | 链路聚合 | LACP、Eth-Trunk |
| `ACL` | 访问控制 | ACL 规则、应用 |
| `QoS` | 服务质量 | 流量限速、优先级 |
| `Security` | 安全 | AAA、Telnet/SSH、端口安全 |
| `PortMirror` | 端口镜像 | 监控口、镜像源 |

## Tab 渲染顺序建议

Auto Code 工程师视图建议按以下顺序排列子系统 Tab（按网络配置常见依赖顺序）：

```
System → Interface → VLAN → IP → Routing → ACL → QoS → STP → LinkAggregation → Security → PortMirror
```

未列出的子系统按字母序追加。
