# Issue #15 — B-05 控制面安全封堵

Refs #15。实施：Codex；独立审核：Claude Code（PENDING）；最终验收：项目负责人。

## 基线与范围

- 实际 fetch 最新 main：`585ff47cf742a3393bf20ace9e96b9fab1ba3630`，本工作树 HEAD 与其一致后创建分支。
- 审计定位基线：`3b758f0`，实际修改前已重新定位。
- 独立 worktree：`/Users/jayden/.codex/worktrees/3ffd/Polymarket15MinsCryptoArbitrageTool`（复用本会话已隔离的干净工作树）。
- 分支：`codex/issue-15-b05-control-plane-security`。
- 最终 SHA：以本报告所属提交（`git rev-parse HEAD`）为准；PR URL 由交付消息提供。
- 已读 Issue #15、IMPLEMENTATION_TASKS.md、SAFETY_POLICY.md；工作树未发现 AGENTS.md。
- 未修改策略、定价、市场发现、下单、依赖或 CI；未启动应用 main、真实交易或链上写入，未访问生产数据库或真实 .env。

## 修复结果

1. HTTP 默认地址改为 `127.0.0.1`；显式 HOST 保持现有覆盖能力；空 HOST 同样回退 loopback。main 直接使用可测试的地址函数。
2. 删除硬编码操作码；每次鉴权从 `OPERATION_CODE` 读取，未设置、空值、纯空白和空请求操作码均拒绝，无公开回退值，沿用常量时间比较及现有 Header。
3. 交易清空路由套用 `RequireOperationCode`。其他写入路由经行为核查已有有效鉴权，并共享新的 fail-closed 验证函数。
4. `.env.example` 使用 loopback 和空操作码占位符；发现其中凭证样式内容后改为注释空占位符，不复述值。

**当前源码移除秘密不等于清除 Git 历史。此前公开的操作码不得继续使用；示例中曾出现的凭证如有效，应由所有者撤销/轮换。本次没有重写 Git 历史。** 测试中的操作码均为虚拟值，不在输出中记录。

## HTTP 接口行为核查矩阵

| 路径 | 实际行为 / 方法 | 鉴权位置 | 结果 |
|---|---|---|---|
| `/api/v1/sim-copy-trading` | 启动策略；Handler 未限制方法，GET/HEAD 亦有副作用 | 路由 RequireOperationCode，覆盖所有方法 | 已保护 |
| `/api/v1/sim-stop-trading` | 停止策略；Handler 未限制方法，GET/HEAD 亦有副作用 | 路由 RequireOperationCode，覆盖所有方法 | 已保护 |
| `/api/v1/trades` | DELETE 清空 SQLite 交易；其他方法 405 | 路由 RequireOperationCode（本次补齐） | 已保护 |
| `/api/v1/config` | PUT 写 YAML 并更新内存配置 | Handler checkOpCode → ValidateOperationCode，先鉴权后解码/写入 | 已保护 |
| `/api/v1/config/reload` | POST 从 YAML 重载并更新内存配置 | Handler checkOpCode → ValidateOperationCode，先鉴权后读取/更新 | 已保护 |
| `/api/v1/config` | GET 获取配置；首次调用可能懒初始化只读配置缓存 | 保留原有公开读取行为，不保存配置或启动策略 | 兼容 |
| `/api/v1/sim-stats` | SQLite 统计读取 | 公开读取 | 兼容 |
| `/health` | 返回固定健康 JSON | 公开读取 | 无写入 |
| `/`、`/index.html`、`/api/`、`/api-test.html`及 fallback | 固定 HTML 文件读取或 404；无文件上传或写入 | 公开读取 | 无写入 |

核查所有 Go HTTP 路由注册及直接 Handler 行为，已知未鉴权的业务写入接口：**0**。启动/停止保留原方法语义，不在此 Issue 变更 API 合约。

## 验证与证据

自动化用例：`main_security_test.go`、`api/control_plane_security_test.go`。

- 实际 `net.Listen` 使用 main 的地址函数和临时端口，并检查绑定 IP 为 loopback；不启动策略、Bot 或 main 初始化链路；显式 HOST 仅校验配置，不绑定公网地址。
- 注册真实 ServeMux 路由，使用 httptest 内存请求，不开放测试 HTTP 服务。SQLite、YAML 均在 `t.TempDir()`。
- 逐路由覆盖未配置、无 Header、错误操作码的 401；每次检查数据库行、YAML 字节、内存配置、运行标志和停止通道不变。
- 启动/停止覆盖 GET、HEAD、POST、PUT、PATCH、DELETE、OPTIONS。使用无后台任务的假运行状态，避免误触真实执行路径。
- 正确虚拟操作码：中间件放行、实际 DELETE 清空临时数据库、PUT/POST 配置成功、停止假任务成功；启动接口只验证鉴权后进入参数校验，不启动真实 worker。
- 只读 GET 配置/统计无操作码时仍正常。
- 静态检索旧操作码只输出匹配数量，不输出其值；检查 go.mod/go.sum 未变。

实际测试结果：

| 命令 | 结果 | 原始证据 |
|---|---|---|
| `GOMAXPROCS=2 go test -mod=readonly -p 1 ./api -run '^TestControlPlane' -count=1 -v` | PASS，两个顶层测试、10 个子用例；路由用例内逐项覆盖 17 个方法/路径组合 × 4 类无效鉴权 | `evidence/issue-15/api-tests.log` |
| `GOMAXPROCS=2 go test -mod=readonly -p 1 . -run '^TestControlPlaneListenAddress$' -count=1 -v` | PASS，实际 socket 绑定 loopback，默认端口及显式 HOST 覆盖检查通过 | `evidence/issue-15/listen-tests.log` |
| 旧操作码 Go 源码扫描、示例占位符检查、依赖未变检查 | PASS | `evidence/issue-15/static-checks.log` |
| `git diff --check` | PASS | 未发现空白错误 |

说明：离线尝试因模块缓存缺失未执行用例，保留为 BLOCKED 历史证据；后续允许下载固定依赖后运行，不将阻塞尝试记为 PASS。

证据目录：`docs/engineering/evidence/issue-15/`。首次沙箱缓存访问受限，第二次离线依赖不齐，两次均为 setup 阻塞，不能记 PASS；原始输出分别保存。后续使用低并发 `GOMAXPROCS=2`、`-p 1`、`-mod=readonly` 运行最小用例。

未执行：全量 build、vet、`go test ./...`、race **PENDING**。本任务与 #11/#12 并行，无法确认重型检查资源可独占，留待合并后的统一验证。完整进程启动测试未执行，避免初始化日志/策略等无关路径；绑定验证直接使用 main 同一地址函数并实际创建 loopback socket。真实策略启动端到端测试不在本次隔离授权范围。

## 剩余风险与审核重点

- 默认 loopback 可被明确 HOST 覆盖，部署者须管理防火墙、代理和访问边界。
- 此次不扩展为 TLS、限流、分角色鉴权或策略真实交易闸门；共享操作码仍依赖环境变量的保密性。公开历史凭证必须由所有者另行处置。
- 示例原有 real 模式与启用策略选项仅登记，不扩展修改策略开关；不可将其直接当作隔离模拟配置使用。
- Claude Code 请重点审核：所有状态写入是否先鉴权，启动/停止非 POST 方法是否覆盖，空环境配置 fail-closed，临时数据库/假任务不会进入真实执行链路，以及主进程监听地址与测试是否一致。
- Claude Code 独立审核 **PENDING**，本次不自行模拟审核结论、不自动合并、不关闭 Issue。

## 时间与额度

开始：2026-11-29 23:44:37 America/Guayaquil（2026-11-30 04:44:37 UTC）。结束及实际用时见交付消息。任务级 token / 费用 / 精确额度消耗：**UNAVAILABLE**；未产生额外付费服务调用。
