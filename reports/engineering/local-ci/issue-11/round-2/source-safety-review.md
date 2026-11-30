# Local CI source safety review — Round 2

- Reviewer: Codex（实施方；不冒充独立审核）。
- Date: 2026-11-30，America/Guayaquil。
- Authorization: [负责人本轮继续实施指令](https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/11#issuecomment-7269770586)，以及本会话“根据审核结果继续任务”。授权仅限离线工程验证与验证机制修订；不包括真实交易或最终合并。
- Baseline source commit: `585ff47cf742a3393bf20ace9e96b9fab1ba3630`。
- Reviewed implementation head: `53612045ae2f3313e7c1dd2819b5b3f4a5dc080b`。
- Latest fetched main: `eec0bd2b5384a3a04f4e975c124e4d7b1f53a0c6`。
- Retained source SHA256: `396d196dc33f130f860c474d91127a732aa88d6f91d03a68a60b205080e419ae`。
- Approved existing image ID: `sha256:99ead371b729880ee253c9d6afdbaf8731446a409fb427e35f94daa59cd487a9`。本轮仅保留首轮已审计并授权复用的镜像；不批准新的镜像。

## 变更范围及证据

`git diff 585ff47cf742a3393bf20ace9e96b9fab1ba3630 eec0bd2b5384a3a04f4e975c124e4d7b1f53a0c6 -- '*.go' go.mod go.sum` 无变化。main 新增的是 #12 的文档与外部前提证据，不属于验证输入。本轮修改限于 shell/AWK 验证机制、文档、注册记录及证据，不改变 Go 源码、模块锁文件或安全摘要。

#15 的 PR #47 在本轮核查时为 OPEN，head `b87de4b77bafe305650ef9fb6bb7a73b9de5e559`，mergedAt=null。不得将其当成已合并或已被本轮测试覆盖；未引入其源码。若后续合入，必须重新审查 diff、新增测试、包初始化、认证配置读取和 HTTP 测试隔离，再由负责人明确批准**具体新摘要与审查记录**后更新门禁。本次记录不预先批准 #15 或其他未知增量。

## 保留首轮安全结论的依据

源输入摘要与首轮完全相同，11 个测试文件、包初始化、依赖与源码调用链均未变化。首轮审查见 LOCAL_CI.md 与 issue-11/REPORT.md：纯计算/解析、构造器不连接网络、builder 仅签名不提交、无 TestMain/显式 init 启动业务、无真实凭证或生产 DB 读取。既有三个协议契约失败归 #50，不修改或跳过。

验证机制增量审查：固定镜像 ID 与实际容器 Image 双重比对；源码审计注册记录必须与摘要、证据记录校验值一致；不执行自动更新。容器仍断网、只读镜像、无凭证/生产库/checkout 挂载，仅临时 Go 副本、只读脚本和新证据；env -i 与本地缓存约束不变。宿主 AWK 不执行输入代码，独立检查 TSV、日志末尾状态、退出码、缺失/重复项和 runner 返回值。未新增服务启动命令或下载路径。

## 审批状态

这是在既有授权内**保留未变化源码摘要与镜像**的实施方安全复核，不是新源码/镜像批准或独立审核通过。负责人对 Local-first 方案差异的最终确认、第二轮独立审核和 PR 合并审批仍待完成。任何未来摘要或镜像变化都需要独立的新记录与明确批准引用，不能复制此授权无条件刷新。
