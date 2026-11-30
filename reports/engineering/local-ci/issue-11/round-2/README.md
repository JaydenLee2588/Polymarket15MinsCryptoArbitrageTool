# PR #49 第二轮修订与完整验证

对应 [Issue #11 首轮独立审核 REQUEST_CHANGES / PARTIAL](https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/11#issuecomment-7269770586)。该轮审核由 ChatGPT 暂代 Claude，基于代码和归档证据、未复测；本报告不将其描述为 Claude Code 已通过。

## P1-01：增量安全审查与摘要更新

已在 LOCAL_CI.md 明确：固定旧/候选 commit 与未提交输入、审查全部源码及依赖/初始化/调用链、形成具名审查记录、取得负责人对应具体候选摘要的批准、再手动同时更新摘要与审核注册记录。没有自动刷新或绕过选项；真实性由 Git 与独立审核核对，不冒充批准者身份加密认证。

本轮保留已授权源摘要 `396d196dc33f130f860c474d91127a732aa88d6f91d03a68a60b205080e419ae`，未变更任何 Go 文件、模块声明或旧摘要文件；新增 `local-ci-audit.tsv` 绑定摘要、具名实施方审查人、授权引用、审查记录及其 SHA256、批准镜像 ID。`source-safety-review.md` 为实际执行时的记录副本；`audit-authorization.tsv` 与 `audit.sha256` 可交叉核对。

本轮 fetch 的 main 是 `eec0bd2b5384a3a04f4e975c124e4d7b1f53a0c6`；相较原基线 `585ff47cf742a3393bf20ace9e96b9fab1ba3630` 只有 #12 文档/证据，无 Go/模块输入变化。本分支未合并无关文档更新。

#15 的 PR #47 核查时仍 OPEN，head `b87de4b77bafe305650ef9fb6bb7a73b9de5e559`、mergedAt=null，未擅自引入。当前证据不能声称覆盖 #15；未来合入后须由摘要门禁阻塞、审查具体 Go diff/新增 HTTP 测试/认证环境与 DB 隔离、取得具体新摘要批准再更新。本轮记录没有预先批准任何未知增量。

## P1-02：固定最终机制执行完整 all

本轮执行的已提交机制版本为 `8bf905e39d0fe93128de881c04105e49a5ea05fd`。执行开始时工作区干净，见 worktree.txt（空文件）。实际命令为 `scripts/verify.sh all`，四项顺序执行；不在运行期间编辑入口/汇总器。此后的交付提交只增加报告与证据，不改变上述机制代码和源输入；最终 PR head 可与 verifier.sha256/source.sha256 对照。

原 noexec、脚本运行中编辑失败的 `../attempt-01/` 及首轮有效 test/race 证据原样保留。完整 all 是审核明确要求的补测，不用分散历史结果冒充最终版完整执行。

实际结果由同目录 results.tsv、逐项日志及宿主退出文件给出；结果摘要追加于本报告下方。

## P2-01：镜像核验与宿主独立汇总

- 标签解析的 ID 必须等于审核注册记录批准值；创建容器后再次比对其实际 Image。任意换标签/镜像会在 start 前阻塞。固定复用镜像 `sha256:99ead371b729880ee253c9d6afdbaf8731446a409fb427e35f94daa59cd487a9`，不拉取、构建、升级或安装。
- 容器原始输出为 container-results.tsv；宿主独立 AWK 校验器结合模块清单、请求范围、逐项日志尾部、命令退出码、耗时和 Docker 返回值生成 results.tsv。拒绝不一致状态、未知/重复项、缺失项/日志、具名 skip 假 PASS、runner/结果矛盾；保留原始证据，异常整体退出 2。
- `scripts/tests/verify.test.sh` 使用临时仓库/Docker 替身验证：单项/完整 PASS、FAIL 原始退出码保留、假零退出、PASS 配非零、runner 非零但全 PASS、缺失/重复结果、日志缺失/不符、具名 skip、标签错误镜像/创建后错误镜像、审查记录篡改、新 Go 输入变化、未经审核只刷新摘要、非法模式。结果见 verifier-tests.txt；替身不冒充真实项目验证。

## 交接与未决项

- #50 是既有协议断言失败的专属 Issue；本 PR 不修业务代码或放宽/跳过测试。
- Local-first 与原 Actions 验收差异仍待负责人最终确认；第二轮独立审核及最终合并审批待完成，不能由实施方自报通过。
- 不启用 Actions、付费 Runner 或外部 CI/CD，不启动应用、不真实交易或链上写入、不连接生产 DB，不自动合并/关闭 Issue。
- 额外远程 CI/CD 服务费用 0；token、账户额度及精确计费消耗 UNAVAILABLE。

## 本轮实际结果

| 检查 | 状态 | 原始退出码 | 耗时 |
|---|---|---|---|
| build | PASS | 0 | 24s |
| vet | PASS | 0 | 5s |
| test | FAIL | 1 | 6s |
| race | FAIL | 1 | 39s |

容器与宿主整体均退出 1；宿主独立汇总结果与原始四项结果一致，没有 validation-errors.txt（未检出证据矛盾）。

- test: 82 PASS、3 FAIL、0 SKIP（含具名子测试）；失败项：TestRealtimeProtocol_FormatSubscription_Single, TestRealtimeProtocol_FormatSubscription_Multiple, TestRealtimeProtocol_FormatSubscription_Empty；数据竞争告警数 0。
- race: 82 PASS、3 FAIL、0 SKIP（含具名子测试）；失败项：TestRealtimeProtocol_FormatSubscription_Single, TestRealtimeProtocol_FormatSubscription_Multiple, TestRealtimeProtocol_FormatSubscription_Empty；数据竞争告警数 0。

失败与 #50 一致，没有扩大业务修复范围。race 已实际执行但整体 FAIL；没有告警不等于 F04 未覆盖路径已无风险。

执行开始（UTC）: 2026-11-30T06:00:18Z；结束（UTC）: 2026-11-30T06:01:34Z。本地 America/Guayaquil 为同日 01:00:18–01:01:34。有效命令合计 74 秒。

最终机制校验值：

```text
147a1630cd90e01e0df86507eaf1095bd00b99342db96da86d257d3cb46b5cf0  scripts/verify.sh
4c83b695ac21cd48b5dc6ed65e17d929f7c295a3c976bc5231e095a6b7477dd5  scripts/verify-results.awk
```

源摘要、Go 模块校验值、镜像、环境与隔离分别见 source.sha256/source-manifest.txt、image-id.txt/container-image-id.txt、environment.txt、isolation.txt；CPU/CGO/离线缓存配置沿用原环境。
