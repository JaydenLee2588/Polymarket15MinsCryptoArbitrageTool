# Issue #15 — B-05 控制面安全封堵

Refs #15。实施：Codex；Round 1 独立审核：ChatGPT 暂代 Claude（REQUEST_CHANGES / PARTIAL）；Round 2：PENDING；最终验收：项目负责人。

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

## Round 2 整改交接（2026-11-30）

本节更新优先于上文首轮历史状态。来源：[Issue #15 Round 1](https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/15#issuecomment-7269771171)，审核为 ChatGPT 暂代 Claude，REQUEST_CHANGES / PARTIAL；审核基线 `b87de4b77bafe305650ef9fb6bb7a73b9de5e559`，本次没有重新进行全仓架构审计。

| 整改项 | 本轮结果 | 证据 / 限制 |
|---|---|---|
| B05-F01 前端 DELETE 兼容性 | 修复完成，针对性测试 PASS | 按钮复用操作码弹窗，空白/取消不发送，DELETE 附 X-Operation-Code，401 明确提示且不刷新统计，成功才刷新；后端鉴权未放宽 |
| 前端契约及 HTTP 回归 | PASS（脚本契约 + 实际 HTTP）；真实浏览器未执行，覆盖标记 PARTIAL | 实际页面内联脚本经 Node VM 执行，最小 DOM 替身；真实 loopback HTTP / ServeMux / 临时 SQLite；不是浏览器渲染、原生键盘鼠标事件或 E2E 浏览器证据 |
| B05-F06 测试全局状态 | 修复完成，清理断言及重复测试 PASS | 见下方状态清理清单；父测试进程不初始化/关闭数据库 |
| B05-F03 同步 main、统一全量回归、同基线 #50 比较 | **BLOCKED** | #11 验证入口未审核通过、未合入 main；没有绕过门禁或自行更新批准摘要 |
| 第二轮独立审核 | **PENDING** | 修复提交及证据交 ChatGPT 审核；Codex 未自行给出独立审核结论 |

### 前端改动及验证边界

`front/api-test.html` 的清空按钮改为 `promptOpCode('deleteTrades')`，确认后把操作码交给 `deleteTrades(opCode)`。弹窗取消、确认对话框取消、空及纯空白输入均不发 DELETE；关闭弹窗清空密码框。保留密码输入类型，移除原 20 字符截断，避免环境变量中的较长随机操作码无法通过页面完整输入。401 使用固定提示，不回显操作码、不记录秘密，也不触发统计刷新。成功的 DELETE 才刷新统计。

新增 `api/control_plane_frontend_test.go` 与 `api/testdata/control_plane_frontend.cjs`：加载实际 HTML，校验按钮绑定和密码框契约，执行实际内联脚本，经绑定 `127.0.0.1:0` 的临时 HTTP 服务访问真实路由。未配置、无 Header、错误虚拟操作码均返回 401，临时记录保留；正确虚拟操作码删除临时记录并刷新统计。公开 GET config / sim-stats 继续正常。Go 侧额外核验最终 SQLite 行数。未启动 main、策略或 Bot，无公网绑定、生产数据、真实凭证及外部服务请求。

Node.js 集成使用显式 `CONTROL_PLANE_FRONTEND_HTTP=1`；默认全量 Go 测试对该用例记录 **SKIP**，避免给 #11 的 Go-only 隔离镜像新增未审核运行时要求。启用后缺 Node 或集成失败会明确失败，不以 SKIP 代替 PASS。复现命令：

```sh
CONTROL_PLANE_FRONTEND_HTTP=1 GOMAXPROCS=2 GOPROXY=off go test -mod=readonly -p 1 ./api -run '^TestControlPlane' -count=3 -v
```

结果：最终版本三次重复执行 **PASS**；每轮包含操作码验证、路由状态检查、未配置/已配置两组页面脚本与 HTTP 集成。原始输出为 `evidence/issue-15/round-2/targeted-tests.log`。默认 opt-in 门禁单独核验，`opt-in-gate.log` 中该集成用例为 **SKIP**，并非其集成测试 PASS。环境：Go 1.26.2 darwin/arm64，Node v26.7.0，低并发串行运行；未运行重型检查。

首个 HTTP 集成尝试 **FAIL**：虚拟种子行没有 `final_resolution`，而统计接口只统计已决议记录，导致测试期望不符；只修正临时种子数据，未修改业务统计逻辑。原始失败输出 `targeted-tests-fixture-failed.log` 保留；中间成功版本亦保留，不覆盖历史证据。后续因加入 opt-in、清理断言及长输入契约而分别重跑，最终结果不替代首次失败事实。

### B05-F06 全局状态及清理顺序

- `globalConfigs`、`configFilePath`、`configInitialized`、`defaultBaseConfig`：持原配置锁恢复。
- `isSimRunning`、`simStopChan`、`simDoneChan`、`enableMainStrategy`：持原策略锁恢复。测试显式令 ENABLE_MAIN_STRATEGY=false，确保成功停止路径确实改动策略开关；清理后断言原值已恢复。
- API `db` 引用：保存并恢复；当前 Handler 使用 internal/database 的数据库，API 引用未被替换为临时库。
- internal/database 私有 singleton 无恢复接口，`CloseDB` 也不清空其引用：所有数据库用例在独立短命测试进程执行，避免在父进程遗留已关闭的句柄。启动前检查不存在数据库和 Pattern worker。子进程仅传递 PATH、TMPDIR 与测试控制标志，不继承真实凭证或应用配置。
- 通道只替换测试自建通道，不关闭原通道；假任务无 goroutine、无真实执行路径。环境变量经 t.Setenv 自动恢复。
- 路由用例先恢复状态，再直接断言恢复结果，然后关闭临时数据库、删除临时目录、退出子进程。HTTP 用例先停 server 并等待请求退出，再恢复配置、关闭临时数据库并退出；父进程全局状态不变。三次重复执行均通过。

### B05-F03 验证门禁证据及剩余风险

本轮读取 #11 最新普通评论，其 Round 1 仍为 [REQUEST_CHANGES / PARTIAL](https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/11#issuecomment-7269770586)。fetch 得到最新 main `eec0bd2b5384a3a04f4e975c124e4d7b1f53a0c6`，相较原 main `585ff47cf742a3393bf20ace9e96b9fab1ba3630` 仅合入 #12 文档与证据；不存在 `scripts/verify.sh`。本轮未将未审核的 #11 分支合入，不自动批准源码摘要，也未在条件不满足时同步 main 以声称完成 B05-F03。

因此统一 build/vet/test/race、最终 verifier hash / 已审核镜像 ID、增量源码摘要批准及与 #50 同基线失败比较全部 **BLOCKED**。后续待 #11 审核批准并合入 main，按其机制同步并审查本次前端与测试进程/网络改动，再由统一入口离线串行验证。#50 的三个 RealtimeProtocol 断言失败本轮未执行，不能声称一致或新增回归为零。

#53 历史凭证处置、#54 限流、#55 方法规范继续保持独立范围；本轮不改后端接口方法、鉴权策略或凭证历史。最终提交 SHA 与原 PR #47 更新见交付评论；任务级 token、费用、额度消耗 **UNAVAILABLE**。
