# Issue #11 — P-01 Local-first 验证交付

首轮历史报告。最新修订及最终版完整 all 执行见 [第二轮报告](round-2/README.md)：已处理首轮 REQUEST_CHANGES，等待第二轮独立审核；工程检查仍因 #50 总体 FAIL，方案差异最终审批待完成。

## 基线与范围

- 远端 main 已 fetch；实际基线 `585ff47cf742a3393bf20ace9e96b9fab1ba3630`。
- 使用会话独立 worktree `/Users/jayden/.codex/worktrees/19bc/Polymarket15MinsCryptoArbitrageTool`；分支 `codex/issue-11-p01-local-ci`。不改动 #12/#15 worktree。
- 本提交只改验证脚本、文档、审计摘要、忽略目录及证据；没有修改业务 Go 文件、go.mod/go.sum、原 Issue 描述或原任务清单。
- 最终提交 SHA 以包含本报告的 Git commit / Draft PR head 为准（报告不尝试自引用其提交 SHA）。执行记录中的 commit.txt 是受验证基线；脚本当时未提交，worktree.txt 和 verifier.sha256 明确记录这一点。
- 无适用 AGENTS.md；已读安全/架构基线、Benchmark 规范、实施任务和 Issue #11。Dockerfile 及旧 PoC 报告来自归档分支 `poc/m0-day0-docker-smoke`，commit `3b758f07cd582df0b1aaba5836a314afa5092246`，并非当前 main 文件。未重跑旧 PoC，未批准或冻结 Benchmark。

## 实际结果

| 检查 | 命令 | 状态 | 原始退出码 | 耗时 | 证据 |
|---|---|---|---|---|---|
| build | `go build ./...` | PASS | 0 | 26s | attempt-01/module-1-build.txt |
| vet | `go vet ./...` | PASS | 0 | 5s | attempt-01/module-1-vet.txt |
| test | `go test -count=1 -json -timeout=5m ./...` | FAIL | 1 | 30s | test/module-1-test.txt |
| race | `go test -race -count=1 -json -timeout=5m ./...` | FAIL | 1 | 38s | race/module-1-race.txt |

根目录是唯一 module；两次实际测试各发现 21 个包，具名测试结果均为 82 PASS、3 FAIL、0 SKIP（含子测试计数），无测试文件的包不能当作具名测试通过。最终两次入口均返回 1；test 单项的 build/vet/race 和 race 单项的 build/vet/test 正确记录 NOT_RUN。命令、退出码与整数秒耗时均在独立日志和 results.tsv 中，未并发运行四项检查。

### 既有代码/测试失败（不在本 Issue 修复）

普通测试与 race 均为同三个失败：

- `TestRealtimeProtocol_FormatSubscription_Single`：protocol_test.go:69，返回「没有可订阅的 token IDs」。
- `TestRealtimeProtocol_FormatSubscription_Multiple`：protocol_test.go:117，期待 subscriptions 数组，当前实现返回 assets_ids/type。
- `TestRealtimeProtocol_FormatSubscription_Empty`：protocol_test.go:130，期待成功的空数组，当前实现返回错误。

候选后续 Issue：**对齐 RealtimeProtocol 订阅结构与测试契约**。复现入口 `scripts/verify.sh test`（race 同样失败）。应先由负责协议的任务核查当前协议目标，再决定修正实现还是过时测试；本 PR 不擅自做此判断或修改。

race 编译与测试二进制已实际运行，不是 BLOCKED，也不是 PASS；未出现 `WARNING: DATA RACE`，但测试断言失败，且已有单元测试不覆盖 F04 提及的全部并发业务生命周期，因此不能声称并发风险已排除。

### 机制开发中的失败与纠正

`attempt-01/` 保留第一轮完整证据：build/vet 成功；test 7s、race 36s，均退出 1，原因是容器 `/tmp` tmpfs 默认 noexec 导致 `fork/exec ... permission denied`，不属于业务失败。首版脚本当时标为 FAIL；最终脚本把这一执行障碍识别为 BLOCKED，并显式为隔离 `/tmp` 增加 exec。

第一轮运行时修改脚本还导致宿主结尾解析报错，未取得该轮可靠的整体返回值或完整终止 inspect；不得用它作为最终整体通过证据。最终机制复制脚本后再只读挂载，避免容器脚本内容随工作区编辑变化；执行期间仍应避免编辑宿主入口。只重跑受到影响的 test/race；保留相同源码、镜像、命令下已成功的 build/vet，不重复跑成功输入。

机制故障注入结果见 verifier-tests.txt：非零传播、NOT_RUN、容器中断缺失结果、安全摘要不符、非法参数、具名 skip 分类均 PASS。替身测试只验证编排，不冒充项目真实测试。

## 环境与安全证据

- builder `polymarket-engineering-lab:day0-builder`；镜像 ID `sha256:99ead371b729880ee253c9d6afdbaf8731446a409fb427e35f94daa59cd487a9`。
- Ubuntu 24.04.5 LTS，Linux aarch64，GOOS=linux，GOARCH=arm64；Go 1.27.4；CGO_ENABLED=1；gcc 13.3.0。宿主是 darwin/arm64、Go 1.26.2，未使用宿主工具链执行项目检查。
- GOTOOLCHAIN=local、GOENV=off、GOWORK=off、GOFLAGS=-mod=readonly、GOPROXY=off、GOSUMDB=off；现有镜像缓存足够，没有升级或下载依赖。
- Go 模块校验值在各 source-manifest.txt；完整源审计摘要见 source.sha256 和 docs/engineering/local-ci-audited-source.sha256。
- 离线 `network=none`、只读镜像、cap-drop ALL、no-new-privileges、无端口、无生产数据库/宿主凭证挂载。env -i；临时数据库路径 `/tmp/trades.db`、`/tmp/bot.db`（当前用例不实际创建 DB）。副本仅含 Go 源码和 mod/sum。
- 测试安全审计与构建上下文排除证据详见 LOCAL_CI.md；日志长十六进制输出已遮盖。未读真实凭证、未启动交易服务、未下单、未进行链上操作。
- 内存 4 GiB、CPU 2、PID 512；终止 inspect 均 oom=false，具体见 test/isolation.txt、race/isolation.txt。

## 方案差异、审核与费用

[Issue 方案评论](https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/11#issuecomment-7269075948) 已添加。最初评论连接器因目标参数命名为 PR 而被自动审批拒绝；核查显式 issues API 显示 pull_request=null 后，通过明确的 Issue #11 评论端点成功发布，未误投 PR。

原 GitHub Actions 绿灯要求仍保留，当前**未执行/未满足**；本地检查也不是全绿。负责人最终确认方案差异、Claude Code 独立审核均待完成。不创建远程 workflow、不使用付费 Runner 或外部 CI/CD 服务、不自动合并、不关闭 Issue。

实际检查时间（UTC / America/Guayaquil）：2026-11-30 04:48:30 起 / 2026-11-29 23:48:30 起，最终 race 约 04:51 UTC / 23:51 本地完成；准确各事件时间见日志。有效四项命令合计 99s；连同首轮受阻 test/race 共 142s 命令墙钟时间，不含审计、脚本开发、容器启动和提交。整个会话时长以最终交付消息为准。

本批次新增远程 CI/CD 服务费用：0（未创建或使用远程执行服务）。本地电力/Docker 既有许可成本、模型 token 数、账户剩余额度、精确计费消耗：**UNAVAILABLE**，不作估算或报零。

Claude Code 审核重点：安全摘要是否覆盖实际全部输入；测试/包初始化是否确无真实副作用；镜像来源与离线缓存可信度；失败/阻塞/跳过/未运行和退出码是否准确；多模块遍历与平台覆盖局限；首轮无效环境与最终有效证据的区别；三个既有失败及 F04 race 覆盖缺口；Local-first 与原 Actions 验收的保留差异。
