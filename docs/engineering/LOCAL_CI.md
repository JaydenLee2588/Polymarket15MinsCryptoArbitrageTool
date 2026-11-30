# Local-first Go 工程验证（P-01 / Refs #11）

本入口提供可重复、可追溯的本地验证，不启用 GitHub Actions、付费 Runner 或外部 CI/CD 服务。原 Issue #11 和 IMPLEMENTATION_TASKS.md 中「GitHub Actions CI 绿灯」验收保持原文，属于**待负责人最终确认的方案差异**。本地验证不能作为远程 CI 已通过的证据。

## 执行

在仓库根目录运行（本机需要 Bash、Git、Docker、shasum；不安装工具）：

```sh
scripts/verify.sh all
scripts/verify.sh build
scripts/verify.sh vet
scripts/verify.sh test
scripts/verify.sh race
```

默认使用本机已有 `polymarket-engineering-lab:day0-builder`，先解析为镜像 ID 再执行，`--pull=never`。镜像不存在、Docker 不可用、缺少离线依赖或工具链不支持时记录阻塞，不自动拉取/构建镜像、不下载工具链或安装依赖。无需在宿主机安装对应 Go 版本。Docker Desktop 如需本地访问权限，由运行环境处理。

`VERIFY_OUTPUT_DIR=/absolute/path` 可指定证据父目录，每次创建独立 `run-XXXXXXXX`，不覆盖历史。默认 `.local-ci/` 被 Git 忽略。`VERIFY_IMAGE` 可选择已有、重新审计过的等效 builder；切换镜像后须重新核查凭证排除、模块缓存、Go、gcc 与 race 支持。这里的镜像只是复用的工程实验环境，**不是正式 Benchmark 冻结批准**。

不要直接调用内部 `--container` 分支；它只在脚本创建的隔离容器内使用。不要在携带凭证的宿主机直接执行本仓库测试。

## 覆盖范围与命令

入口发现所有非 vendor / .git / .local-ci 下的 `go.mod`，设置 `GOWORK=off`，逐模块顺序执行：

1. `go build ./...`
2. `go vet ./...`
3. `go test -count=1 -json -timeout=5m ./...`
4. `go test -race -count=1 -json -timeout=5m ./...`

`-json` 用来识别跳过，`-timeout=5m` 限制每个测试二进制，`-count=1` 禁止测试结果缓存。编译缓存仅在一次容器生命周期内复用。四项检查不并行；Go 命令内部仍可调度包和编译工作。容器限制为 2 CPU、4 GiB、512 PID，以降低与 #12/#15 的资源冲突。首轮冷编译和 race 编译可能较慢。

实施基线只有根目录一个 Go Module，共有包范围见归档日志中的包结果；`./...` 包括根 main、api、bot、cmd、internal、src（含 src/cmd 及合约子包），不意味着每个包都有测试。不同平台/build tags 的文件不在本次 linux/arm64 覆盖内。无数据驱动的长期业务运行，因此 race 通过也不能消除 F04 中未触达运行路径的风险。

临时副本只复制 `.go`、`go.mod`、`go.sum`，包括未跟踪 Go 文件，不复制 YAML、`.env*`、数据库、Git 目录或其他宿主文件。当前源码没有 `go:embed` 或外部 fixture 需求；后续若新增嵌入资源、testdata 或特殊文件名/符号链接，应先修订隔离设计与安全审计，不能把缺少这些输入的失败当成业务缺陷。

## 测试安全门禁

本轮安全审计绑定于 `local-ci-audited-source.sha256`，它是排序后的逐文件 SHA256 清单的摘要，覆盖全部 Go 源码及模块声明。入口在执行前计算摘要，不匹配即 BLOCKED。后续 Agent 必须先检查新增/变化的测试、普通函数调用链、包级变量和依赖，再更新摘要；更新摘要不是自动安全证明。

本次审计结论：

- 11 个 `_test.go` 文件：api 的策略计算；src 指标及协议序列化；realtime 构造器与消息解析；order 的 builder、EIP-712、config、utils、signer。未发现 TestMain、显式 init、测试 Skip、读取配置/凭证或数据库连接。
- realtime 构造器只分配结构体；测试不调用连接/Start。order builder 仅构造和签名，不提交订单。builder 测试使用已公开的开发测试向量；signer 使用临时随机密钥。证据日志额外遮盖 64 位以上十六进制输出，不展示签名/私钥向量。
- 核查业务包级初始化，未发现自动启动交易或数据库；根 main 不会被 `go test` 当成应用入口执行。依赖按已有锁文件与 Day 0 缓存复用，不升级。
- `env -i` 清除镜像环境；不传宿主环境/真实凭证。Docker `--network none`、无端口、无 Docker socket、无特权、去掉全部 capabilities、只读镜像文件系统。
- 仅挂载临时源码、只读验证脚本和全新证据目录。数据库路径为容器 `/tmp/trades.db`、`/tmp/bot.db`；当前测试不打开数据库；若未来需要数据库，只能在此临时区创建独立数据库。
- `/tmp` 与编译缓存均为临时文件系统；已缓存模块在只读镜像内。实际隔离配置见 `isolation.txt`，不以策略布尔开关代替网络与凭证隔离。

Day 0 Dockerfile 和 `.dockerignore` 来源为归档分支 `origin/poc/m0-day0-docker-smoke` 的 `3b758f07cd582df0b1aaba5836a314afa5092246`。Dockerfile 在该分支而非当前 main；不复制或修改旧 PoC。其构建上下文排除了 `.env*`、密钥、数据库及真实交易配置。历史报告保留，不重跑 Day 0 或冻结 Benchmark。

## 状态与证据

每模块、每检查均有 `results.tsv`：状态、原始退出码、整数秒耗时；独立 `module-N-{build,vet,test,race}.txt` 包含实际命令和脱敏输出。`environment.txt`、`image-{id,tag}.txt`、`commit.txt`、`worktree.txt`、`verifier.sha256`、`source-manifest.txt`、`source.sha256`、`modules.txt`、`isolation.txt` 用于追溯。

- **PASS**：命令退出 0；测试/race 未出现具名测试的 skip 事件（无测试文件的包单独列出，不当作测试通过）。
- **FAIL**：命令运行后非零（包括编译、vet、断言、race）；既有代码缺陷归被验证代码，不擅自修改。
- **BLOCKED**：安全摘要不符、环境缺失、离线缓存不足、工具链/race 不支持，或测试 skip。skip 时原命令可能为 0，但整体为非零。容器崩溃/OOM 没有结果的请求项也为 BLOCKED。
- **NOT_RUN**：单项执行时未请求的检查，不代表成功。

完整执行中一项失败不会吞掉错误或省略其余检查；整体 PASS 才退出 0，检查 FAIL/BLOCKED 退出 1，前置条件/容器缺失结果退出 2。非预期脚本错误仍非零；查看 runner/阻塞证据。耗时是实际墙钟整数秒，不是 Benchmark。敏感信息保护主要靠输入与环境排除，脱敏正则不是通用秘密扫描器；发布日志前仍需人工检查。

## 后续 Agent 与迁移

先读 SAFETY_POLICY.md，核查当前输入与安全审计摘要，复用入口和缓存；不要启动应用，不要重复输入未变的已成功检查。归档完整日志与简要结果到对应 Issue 目录，不覆盖历史，不因失败去扩大业务修复范围。变更机制后只重测受影响行为；候选业务缺陷单独登记。

未来若负责人批准零额外费用的自动化，可在已核实免费额度/自有 Runner 成本与权限的执行器上调用同一脚本并上传证据；必须另行确认镜像供应、依赖预置、日志保密和费用策略。本 PR 不创建工作流或触发远程运行，不能承诺未来任何服务永远免费。

机制故障注入检查：`scripts/tests/verify.test.sh`。它使用临时最小仓库与 Docker 替身检查宿主编排器，覆盖原始非零退出传播、单项 NOT_RUN、容器缺失结果、安全摘要门禁、非法参数与具名 skip 识别；不调用真实 Docker 或项目测试，也不替代实际隔离执行。
