# 实施任务清单

版本：v1（2026-11-29）
来源：审计发现汇总。完整论证见审计文档（Claude 项目 `claude/audit/` 下三份 2026-11-29 文档）。
基线 commit：`3b758f0`。**所有行号以该 commit 为准，漂移后以 commit 为基准重新定位。**

## 文档用途

本清单供拆分为 GitHub Issue 并分配给实施方（Codex）。每项任务包含：位置、问题、改法、**验收标准**。
审计方按验收标准出 PASS / FAIL 报告，不按「是否改了代码」判定。

**ID 前缀含义**：`B-` 阻塞级工程缺陷 · `R-` 真实交易前置 · `N-` 代码审查发现 · `S-` 策略对齐 · `L-` 新设计分层 · `E-` 执行策略 · `P-` 流程

---

## 0. 总览

| ID | 任务 | 波次 | 依赖 | 阻塞什么 |
|---|---|---|---|---|
| P-01 | 建立最小 CI + build/vet/test/race | 0 | — | 全部 |
| P-02 | 外部前提核对表 | 0 | — | B-00 / B-06 |
| B-04 | 打开 datarecorder 并扩展记录字段 | 0 | — | 一切数据工作 |
| S-04 | 接入 TWAP 流，双源采集 | 0 | P-02 | L0 / S-01~S-06 |
| B-05 | 控制面安全封堵（3 项） | 0 | — | 模拟连跑 |
| N-01 | goroutine panic 防护 | 0 | — | 模拟连跑 |
| B-01 | Binance 合约 WS 应用端点修复（Issue #6） | 1 | — | 模拟上线 |
| B-03 | 价格序列拆 ask / bid 双轨 | 1 | — | 模拟上线 |
| N-02 | 持仓恢复四个缺口 | 1 | — | 模拟上线 |
| N-03 | DB 迁移丢数据与静默失败 | 1 | — | 模拟上线 |
| B-02 | 市场发现主路径清理 | 2 | P-02 | — |
| R-01 | 资金风控层 + Kill Switch | 2 | — | 真实交易 |
| R-02 | 手续费与 gas 入 PnL | 2 | P-02 | 数据可信 |
| R-03 | 模拟延迟「后视镜成交」 | 2 | — | 数据可信 |
| R-04 | 真实交易闸门 | 2 | — | 真实交易 |
| R-05 | 三条判定路径补测试 | 2 | P-01 | 数据可信 |
| R-06 | 出场逻辑接线 | 2 | S-01~S-03 | 数据可信 |
| R-07 | 死代码清理 | 2 | — | — |
| N-04 | EndTime 两路取值实测比对 | 2 | — | 数据可信 |
| S-07 | orderMinSize 约束 | 2 | — | 真实交易 |
| S-09 | 赔率结构不对称 | 2 | — | 策略有效性 |
| S-01 | TWAP 方差修正 | 2 | S-04 | 定价正确性 |
| S-02 | StrikePrice 改用 TWAP feed | 2 | S-04 | 定价正确性 |
| S-03 | Z-Score 分子改用 TWAP feed | 2 | S-04 | 定价正确性 |
| S-05 | σ 在 TWAP 序列上重估 | 2 | S-04 | 定价正确性 |
| S-06 | 滚动部分 TWAP | 2 | S-04 | L2 |
| S-08 | 重新评估时间止损 | 2 | B-04 | 策略有效性 |
| S-10 | 形态与 13 配置组降级 | 2 | — | — |
| B-00 | 下单层协议迁移 | 3 | **P-02** | 真实交易 |
| B-06 | Data API v1 → v2 | 3 | P-02 | 真实交易 |
| N-06 | 赎回路径按新协议重写 | 3 | B-00 | 真实交易 |
| L-00 | 定价引擎 | 4 | S-01~S-06 | L1~L4 |
| L-01 | 确定性套利（UP+DOWN） | 4 | B-04 | — |
| L-02 | 终局收敛（先离线测量） | 4 | L-00, S-06 | — |
| E-07 | 定向流检测与熔断 | 4 | B-04 | **L-03 / L-04** |
| L-03 | 尾部错价 | 4 | L-00, E-07 | — |
| L-04 | 做市 | 4 | L-00, E-07 | — |

---

## 波次 0：无依赖，可立即并行

### P-01 建立最小 CI + 基础检查
**问题**：无 `.github/`，无 CI。`go build` / `go vet` / `go test ./...` / `-race` 在 main 分支**从未执行过**。
**改法**：建 GitHub Actions，至少跑 build、vet、test、race。
**验收**：CI 绿灯；`-race` 报告作为附件留档（已知 `patternMarketStatesMu` / `simMu` / `clobClientMu` 跨 goroutine 交叉，风险登记 F04 至今未验证）。

### P-02 外部前提核对表
**问题**：代码停留 2026-03-01，期间平台至少变更三次且均未被发现（CLOB V2 滞后 7 个月、Data API v1 退役滞后 1 个月、Protocol V2 滞后 1 个月）。
**改法**：从官方文档与 changelog 建立一份现状表，列明：当前 CLOB 协议版本与合约地址、订单结构与签名域版本、抵押物、费用模型、市场发现接口、Data API 版本、TWAP 流订阅方式。
**已知实测（2026-11-30）**：15m 市场返回 `clobTokenIds`、无 `positionIds`、`version: "v1"` → **当前仍在 CTF 账本，目标为 CLOB V2（2026-04-28）而非 Protocol V2**。但 Protocol V2 已部署主网、新建市场在逐步迁移，故代码须**按市场检测协议**，不得写死。
**验收**：一份带官方出处的现状表。**此项完成前不得编写任何下单层代码。**

### B-04 打开 datarecorder 并扩展记录字段
**位置**：`main.go:85-90`（初始化与关闭被注释，风险登记 F05）、`internal/datarecorder/recorder.go`
**问题**：`internal/backtest` 实现完整（含费率、回撤、夏普）但无数据可喂。参数迭代周期从分钟变成天。
**改法**：取消注释；扩展记录字段至：双边盘口（bestBid / bestAsk / 各档深度）、价差、形态与指标快照、TWAP 值、Binance 值、基差、剩余秒数、`acceptingOrders` 等市场状态位。
**验收**：CSV 落盘，字段可直接喂 `internal/backtest`；连续 7 天无数据缺口。

### S-04 接入 TWAP 流，双源采集
**问题**：结算源为 `https://data.chain.link/streams/btc-usd-twap-60s-streams`（Gamma 实测 `cryptoMarketConfig: {"id":"btc-15m-twap-60","twapEnabled":true,"twapLookbackSeconds":60}`），代码从未使用。
**改法**：订阅结算所用的 Chainlink TWAP（据第三方资料为 PolyBolt WebSocket 的 `price.crypto.twap` 频道，**须按 P-02 核实**）。注意：仓库现有 `src/topic.go:19` 的 `TopicCryptoPricesChainlink` 是 Chainlink **现价**，不是 TWAP。同时采集 Binance 以量化基差。
**验收**：TWAP 与 Binance 双源落盘；基差分布可统计。

### B-05 控制面安全封堵
**位置**：`main.go:156`（`HOST` 默认 `0.0.0.0`）、`api/auth.go:10`（操作码明文 `"qwer1234"`，已在公开仓库）、`api/routes.go:27`（`DELETE /api/v1/trades` 未包 `RequireOperationCode`）
**问题**：三者叠加 = 任何能访问 8090 端口的客户端可一次请求清空全部交易记录。模拟要连跑两周。
**改法**：`HOST` 默认 `127.0.0.1`；操作码移入环境变量并从代码移除；`DELETE` 端点加鉴权中间件。
**验收**：代码检索无明文口令；未鉴权的写入型接口数为 0。

### N-01 goroutine panic 防护
**问题**：全仓 `grep "recover()"` 命中 **0 次**。Go 中任一 goroutine 未捕获 panic 终止整个进程。
**位置**：`api/strategy.go:289`、`api/pattern_strategy.go:1300`、`main.go:108,166,193`，以及 `src/realtime/` 下各处。
**后果**：real 模式下进程崩溃 = 持仓留在链上，无止盈、无止损、无赎回。
**改法**：每个长生命周期 goroutine 加 `defer recover()` + 告警上报。
**验收**：人为注入 panic 后进程存活并产生告警。

---

## 波次 1：模拟上线门禁

### B-01 Binance 合约 WS 应用端点修复
**关联**：已有 Issue #6。Day 0 Smoke S08 判定 FAIL。
**问题**：容器外探针可通，**应用内部 0 消息**。无 K 线 = 无指标 = 无形态 = 零成交。S11 实测 0 笔成交即此因。
**位置**：`src/binance_ws.go:16,206-221`
**验收**：应用内部连续 15 分钟收到 4 币 kline，消息计数 > 0。

### B-03 价格序列拆 ask / bid 双轨
**问题**：全仓 `api/` 下**无一处使用 `GetBestBid`**。`state.LatestPrices[side]` 的写入点全部写 BestAsk 或最后成交价（`api/strategy.go:720,730,792,1072`）。卖出侧复用同值。
**受影响**：止盈判定（`api/pattern_strategy.go:857,925,945`）、模拟成交价（`:947`）、真实下单价（`:998`）、深度校验（`:963`）
**四个后果**：
1. 止盈在一个吃不到的价位触发；
2. 模拟 PnL 高估约一个价差；
3. 卖出深度校验查询「bid ≥ ask」的挂单（`src/clob_orderbook_depth.go:91-99`），正常盘口恒为空集 → **模拟卖出必败，持仓全部滑至决议**；
4. 后果 3 使系统实际行为变成「持有到结算」，而设计意图是 Touch-and-Go（`docs/project_comprehensive_intro.md:58,106` 明写「不等待结算」「降低结算风险」）——**这个 bug 正把策略推进它设计时想避开的敞口**。
**改法**：`LatestPrices` 拆为 `BestAsk` / `BestBid` 双轨；买入用 ask、卖出用 bid、深度校验相应修正。
**验收**：日志显式打印买卖价来源；`GetOrderbookDepth(..., "SELL")` 返回非零。
**预期副作用（非 bug）**：部分策略的止盈触发频率会明显下降甚至归零。那是真实市场条件。

### N-02 持仓恢复的四个缺口
**位置**：`api/pattern_strategy.go:1417-1502`（`RestorePatternPositions`，在 `:121` 被调用）
1. **`SideToTokenID` / `TokenIDToSide` 不恢复**（`:1455-1461` 只建 Slug / Symbol / EndTime / Positions / LatestPrices）。而每轮同步只在 `if !exists` 时填这两个映射（`:303-312`）——恢复已先建条目，故**永不补齐**。已确认后果：该市场本回合内无法再开新仓（`:610` 取不到 tokenID 直接 return）。**待运行时验证**：决议路径 `:1382` 遍历 `TokenIDToSide` 得到空集，是否影响决议与赎回。**此项优先级最高。**
2. **旧记录 `TokenID` 为空直接跳过**（`:1443-1449`）。real 模式下等于放弃管理一笔真实持仓。
3. **完全信任数据库，不与链上核对**。`syncPositionBalance` 只在买入后调用，恢复路径未使用。
4. **`EndTime` 靠 `parseEndTimeFromSlug` 解析 slug**。标识结构变化则静默返回零值，而 `:863` 的逻辑是零值即**跳过时间止损**。
**验收**：恢复的持仓可正常决议与赎回；缺 TokenID 的记录有明确处置路径（不是静默跳过）；恢复后与链上持仓核对一致。

### N-03 DB 迁移丢数据与静默失败
**位置**：`internal/database/sqlite.go:150-236`（启动时自动执行）
1. `INSERT ... SELECT` 列清单中**没有 `token_id` 和 `symbol`**（`:205-212`）。代码注释声称「使用 COALESCE 处理可能不存在的列」，SQL 中并无。迁移后所有历史行这两字段为 NULL。而 `token_id` 为空正是 N-02 第 2 条跳过恢复的条件，`symbol` 是分币种归因的必需字段。
2. 每个失败分支均为 `log.Printf` + `return`，**不中断启动**。迁移半途失败则程序带着不一致的库继续运行。
3. 含 `DROP TABLE`，无备份步骤。
**验收**：迁移前后行数与字段一致；失败时中断启动并给出明确错误；迁移前自动备份。

---

## 波次 2：数据可信与真实交易前置

### B-02 市场发现主路径清理
**关联**：已有 Issue #7。**非阻塞级**——该 Issue 自身实测证明回退路径（按 slug 构造）可用，`/markets?slug=btc-updown-15m-<unix>` 正常返回。
**问题**：主路径 `public-search`（`api/strategy.go:1180-1195`）已不返回 15m 市场，每轮扫描浪费 4 个请求；且整个发现逻辑隐含依赖 slug 格式。
**改法**：`public-search` 降为可选诊断或移除。**改用 Gamma 的 `eventStartTime` 作为窗口起点的权威来源**，slug 解析降为回退——注意 Gamma 的 `startDate` 是创建时间（实测比窗口早一天），不可用作窗口起点。另：代码当前只检查 `m.Active && !m.Closed`，未检查 `acceptingOrders` / `tradingEligible` / `ready` / `funded`，需确认这几个字段语义后决定是否纳入门禁。
**验收**：连续 4 回合自动发现 4 币市场；无无效请求。

### R-01 资金风控层 + Kill Switch
**问题**：全仓检索 `MaxLoss / DailyLoss / KillSwitch / MaxPosition / CircuitBreaker` 命中 **0**。现存仅时间止损、下单错误冷却、同组同市场单持仓。real 模式下 13 组 × 4 币 = 52 条并行腿无任何全局闸门。
**改法**：日亏损上限、单笔上限、总敞口上限、最大并发持仓、连亏熔断、一键 Kill Switch。
**接入点提示**：`bot/telegram.go:74-107` 现只注册 `/start` 与 `/sim_stats`，是只读的——Kill Switch 与风控告警可复用该通道。
**验收**：每项有单元测试；人为触发可停机；Telegram 与 HTTP 双通道可用。

### R-02 手续费与 gas 入 PnL
**问题**：`profit = (actualSellPrice - pos.BuyPrice) * filledAmount`（`api/pattern_strategy.go:1089`）、决议 `pnl = Amount - Cost`（`:1352`），两处均无费用项。
**实测费用规则（Gamma）**：`feesEnabled: true`、`feeType: "crypto_btc_5m_15m_fees"`、`feeSchedule: {"exponent":1,"rate":0.05,"takerOnly":true,"rebateRate":0.2}`、`makerBaseFee: 1000`、`takerBaseFee: 1000`、`makerRebatesFeeShareBps: 10000`。公式 `fee = C × rate × p × (1−p)`。
**量级**：0.38 买入约 0.0118/股，0.53 卖出约 0.0125/股，往返约 **0.024/股 ≈ 0.15 目标的 16%**。
**关键**：`takerOnly: true` → **maker 零手续费**，叠加返佣。这使「挂限价单做 maker」成为收益最明确的结构性改动（`PlaceLimitBuyOrder` 已实现，现非主路径）。
**改法**：按上述公式在 PnL 侧计费；赎回 gas 估算入账；`src/clob_order.go:232-288` 的 `GetFeeRate` + 缓存 + 「降级返回 1000 bps」随 B-00 一并移除。
**验收**：单笔 PnL 可手工对账。

### R-03 模拟延迟「后视镜成交」
**位置**：`api/pattern_strategy.go:681,953`
**问题**：先 `time.Sleep(100~300ms)`，再用 sleep **之前**抓到的价格成交，等于白送一个未来信息窗口。
**改法**：sleep 后重读盘口；或直接移除这段伪延迟（移除比现状诚实）。
**验收**：代码注释与实际行为一致。

### R-04 真实交易闸门
**问题**：两条无人工触发的链上写入路径——① `main.go:184` 读 `ENABLE_PATTERN_STRATEGY`，**代码默认 `"true"`**；② `redeemer.Start()` 定时自动赎回（`src/redeem.go:237`，10 秒 ticker）。加上「单个环境变量 `TRADING_MODE` 即切换真假盘」，开关面积过大。
**改法**：`ENABLE_PATTERN_STRATEGY` 默认 `false`；启动时日志横幅 + Telegram 播报当前模式；real 模式需二次显式确认；`redeemer` 定时器默认关闭。
**验收**：默认启动不交易、不赎回。

### R-05 三条判定路径补测试
**问题**：`api/pattern_strategy.go`（1735 行）与 `api/strategy.go`（2317 行）——真正决定下单的代码——**零测试**。现有 1746 行测试中 1045 行属 EIP-712 / 签名。
**改法**：覆盖入场判定、出场判定、结算三条路径的关键分支。优先级高于覆盖率数字。
**验收**：三条路径关键分支有测试且 CI 通过。

### R-06 出场逻辑接线
**问题**：
1. `src/sniper.go:312` 的 `ShouldExitPosition` **全仓零调用**。实际出场在 `api/pattern_strategy.go:890-913`：现场重算裸 Z-Score，`|Z| < zscore_exit_threshold` 或 `priceGain >= cfg.SellThreshold` 二选一——**两者都不是「edge 收敛」**。
2. `sell_threshold: 0.15` 是常数，13 组全部相同。但每笔进场的 edge 大小不同（0.08 到 0.22），统一按 0.15 平仓等于一半没赚够就走、另一半等不到。
3. 5 个纯 Pattern 组**没有模型价**：`src/probability.go` 的 `ComputeEdge` / `ApplyTimeAwareness` 零调用；`api/pattern_strategy.go:1629-1642` 算 edge 的代码被注释。
4. `sell_threshold` 在 Sniper 分支语义重载（既是绝对价差止盈，又是 Sniper 止盈，`:911-913`）。
**改法**：接上 `ShouldExitPosition`；出场阈值改为按进场时的模型价推导；拆分 `sell_threshold` 为 `profit_target_abs` 与 `sniper_exit_gain`。
**验收**：8 个 Sniper 组出场由模型驱动而非常数。

### R-07 死代码清理
- `src/simulator.go`（374 行）：**零调用**的独立模拟器，逻辑与真实路径不同（无手续费、PnL 以价差计、入场条件硬编码）。**删除。**
- `NormalCDF` 用于尾部概率：改经验分布（见 L-00）。
**验收**：无零调用的误导性模拟器。

### N-04 EndTime 两路取值实测比对
**问题**：`api/strategy.go:1347` 用 `now.UTC().Truncate(15 * time.Minute)` 构造窗口，其余大量用本地 `time.Now()`。Go 的 `time.Time` 自带时区，比较本身安全，**不能静态断定为 bug**。但 `EndTime` 有两个来源：Gamma 的 `market.EndTime`（`:859,983`）与本地构造的 `currentWindow.Add(15*time.Minute)`（`:1334,1439`），两者必须一致否则时间止损在错误时刻触发。
**改法**：同一市场两路取值打印对比。
**验收**：两路一致，或差异有明确解释。

### S-07 orderMinSize 约束
**问题**：Gamma 实测 `orderMinSize: 5`，而配置 `leg1_share_amount_2: 4` / `leg1_share_amount_3: 3` **低于最低下单量，真实盘无法成交**。这两档覆盖价格 0.50–0.95 区间。模拟中无任何校验，故**模拟亏损里含真实盘不会发生的幻影亏损**（此偏差方向与「模拟 PnL 高估」相反，两者同时存在）。
**改法**：模拟路径加 `orderMinSize` 校验；配置档位调整或明确放弃该价格区间。另 `orderPriceMinTickSize: 0.01`，价格计算须对齐 tick。
**验收**：模拟拒绝低于 `orderMinSize` 的单；配置无不可成交档位。

### S-09 赔率结构不对称
**问题**：止盈封顶 +0.15/股，持有至决议的亏损为全部入场成本（0.38 至 0.95/股）。实测盈亏比 0.22–0.26，与 0.15/0.75 = 0.2 吻合。**这是「砍掉赢家、让亏家跑到零」的结构。**
保本胜率 = P/(P+0.15)：0.38 档需 71.7%、0.75 档需 83.3%、0.95 档需 86.4%；实测约 80%。计入价差与手续费后，0.38 档的保本门槛升至 **76.6%**，余量从 8.3pp 压到 **3.4pp**——而 n=105 时胜率标准误为 3.9pp，**余量在一个标准误以内，统计上不显著**。
**结论**：该结构对胜率极度敏感，**胜率下降 4 个百分点即由正转负**。
**改法**：重新设计出场的收益/风险不对称性。此项须在调整任何指标参数**之前**完成。
**验收**：出场规则的理论保本胜率有明确推导并记录在案。

### S-01 / S-02 / S-03 / S-05 / S-06 结算对齐
| ID | 位置 | 改法 |
|---|---|---|
| S-01 | `src/probability.go:28` `CalculateTheoreticalProb` | 目标变量是 60 秒 TWAP，方差应用 **σ²(T − 40)** 而非 σ²T（T 以秒计）。推导：`Var((1/τ)∫_{T−τ}^{T}W) = T − 2τ/3`，τ=60 → T−40。等价于「窗口提前 40 秒结束」。末段进场（T=120s）影响显著（标准差比 0.816） |
| S-02 | `api/strategy.go:1318-1321` | StrikePrice 改由 TWAP feed 取得。现用 Binance 现货 `kline.Open` 回退，而规则规定「price to beat 来自同一 feed」。设持续基差 b、σ≈价格 0.1%、b≈0.05%，则引入**恒定 0.5σ 的 Z 偏置**，而门槛是 1.3–2.0。影响全部 8 个 Sniper 组 |
| S-03 | `api/pattern_strategy.go:897` | Z-Score 分子改用 TWAP feed 现值 |
| S-05 | `src/probability.go` | σ 改在 TWAP 序列上估计（多时域混合）。Binance 的 σ 不适用于一个已平滑的目标变量 |
| S-06 | 新增 | s < 60 时的滚动部分 TWAP：`E[TWAP] = [(60−s)·已实现均值 + s·E[未来均值]]/60`。未知部分方差随 s 急剧收缩 |

**重要界定**：**指标不改用 TWAP 计算。** 指标测量市场状态与动量；用 60 秒均价计算只会得到更滞后的同款指标，且 TWAP 流约 1Hz 且本身已平滑（双重平滑、数据点不足）。该平滑属于**输出侧**（目标变量），不属于输入侧。S-06 是唯一的例外，因为那部分 TWAP 已经既成事实。
**Binance 的新角色**：用于 nowcast 未来 1–数秒的 TWAP 值（服务 L-02 与 L-04），以及作为 E-07 的检测输入之一——若有人推动 Binance 而 Chainlink 多源聚合尚未跟随，基差会先行扩大。

### S-08 重新评估时间止损
**问题**：`stop_loss_minutes_before_close: 3` 的设计意图是防止「最后归零」。但 60 秒 TWAP 已摊薄末段波动（社区实测末段翻转率 13%），**晚段反转风险低于代码假设**；而该止损与价格无关、必然触发，每次都要跨价差并付吃单手续费（B-03 的无条件成本条款）。
**待验证命题**：该止损的期望收益为负。
**改法**：对历史持仓分别计算「3 分钟前平仓」与「持有至 TWAP 结算」两条路径的费后结果。
**验收**：有数据支撑的保留 / 移除 / 调参结论。

### S-10 形态与 13 配置组降级
**依据**：旧规则下结算 = 到期瞬时价且参考价来自单一交易所，故 Binance 价不是对结算的**预测**而**就是结算本身**；「快速读 Binance + 在 Polymarket 下单」本质是对结算预言机的延迟套利，edge 来自速度与直连，不来自指标。**十个形态在 edge 有效期内从未与速度 edge 分离测量，因此无独立有效性证据。** TWAP + 多源聚合精确且刻意地消灭了这两项 edge 来源。
**改法**：`src/pattern.go` 与 13 个配置组保留但降级为**待验证研究素材**，不作为新设计主路径。
**验收**：主路径不依赖形态触发。

---

## 波次 3：协议迁移（真实交易前置）

### B-00 下单层协议迁移
**前置**：**P-02 必须先完成。不得据本文档的地址与字段直接编码。**
**问题**：订单签名字段为 `Taker` / `FeeRateBps` / `Nonce` / `Expiration`（`src/order/model/order.go:12-46`）——这四项在 2026-04-28 的 CLOB V2 中**全部移除**；V2 新增的 `timestamp` / `metadata` / `builder` 代码里一个都没有。合约地址与抵押物亦为 V1（`src/orderutils.go:108-124`，Exchange `0x4bFb41d5…`、Collateral `0x2791Bca1…` = USDC.e）。签名域版本未设为 "2"。
**官方口径**：CLOB V2 于 2026-04-28 上线，旧版 V1 SDK 与 V1 签名订单在生产环境不再受支持，无向后兼容。本仓库最后一次业务代码提交 2026-03-01。
**→ 真实交易当前不是「有风险」，是「不可能」：每一笔签出的订单都会被拒。**
**改法（推荐方案 B）**：官方只提供 TypeScript / Python / Rust 客户端，**无 Go 客户端**。因此「Go 调用官方代码」在实现上是**边车进程**（Python 或 TS 本地服务 + 本地 HTTP/IPC），Go 继续负责行情与策略。涉及资金的代码用官方维护实现。附带收益：可删除 `src/order/` 整棵树（约 1.1 万行）与 CycleTLS / uTLS 依赖（后者同时消除 Day 0 担心的 Go 1.27 跨版本编译风险，以及 TLS 指纹伪装的 ToS 议题——官方客户端均用普通 HTTP、不伪装 JA3，照样下单，说明伪装不是平台的技术门槛要求）。
**须同时处理**：抵押物路径（pUSD；若需 USDC.e → pUSD 则含 Collateral Onramp `wrap()`）、新授权范围、**按市场检测协议版本**（两套账本并存）。
**验收**：最小金额真实订单端到端通过（下单、撤单、查询、对账）；延迟实测并记录（边车多一次进程跳转）。

### B-06 Data API v1 → v2
**问题**：官方载明 Data API v2 已上线、**v1 于 2026-10-24 退役**。`src/endpoint.go:5` 的 `DataAPIURL` 被 **11 个调用点**使用，全为 v1 风格裸路径：`/positions`（`src/positions.go:77`）、`/closed-positions`（`:152`）、`/value`（`:185`）、`/trades`（`src/trades.go:72`）、`/traded`（`:100`）、`/activity`（`src/activity.go:83`）、`/holders`（`src/holders.go:38`）、`/oi`（`src/misc.go:29`）、`/live-volume`（`:57`）、`/`（`src/health.go:11`）、`src/client.go:31`。
**最要紧**：`/positions` 由 `syncPositionBalance` 使用，而该函数在**每一次真实买入后都会被调用**（`api/pattern_strategy.go:844`）。若失效，real 模式下持仓数量永远无法与链上对账——而对账是发现账实不符的唯一机制。
**另**：`src/events.go:12` 的 `/events?` 裸数组形式据第三方资料已带 Deprecation 与 Sunset 头、要求改用 `/events/keyset`。**待 P-02 核实。**
**验收**：11 个调用点全部迁移；`/positions` 对账链路实测通过。

### N-06 赎回路径按新协议重写
**位置**：`src/redeem.go` —— `Start()`（`:237`）→ `processLoop()`（`:266`，10 秒 ticker）→ `executeRedemption()`（`:301`）→ `submitViaRelayer()`（`:557`），带 `POLY_BUILDER_*` 签名头（`:693-696`）。real 模式下全自动。
**问题**：Protocol V2 下 split / merge / redeem 全部走 Router，故需**重写而非改地址**（含 `buildCTFRedeemData` `:350`、`buildNegRiskRedeemData` `:369`、代理交易编码 `:389`）。当前 15m 市场仍在 CTF 账本（P-02 实测），但须按市场检测。
**验收**：两套账本下赎回均可用；前两周手动执行，定时器不开。

---

## 波次 4：策略重设计

详细设计与**逐层证伪判据**见审计文档 `2026-11-29_strategy_redesign_proposal.md`。此处仅列任务与依赖。

**设计转向**：从「预测 BTC 方向」转为「判断合约定价是否正确」。前者是预测问题（与全球量化团队竞争），后者是测量问题。该品种有闭式解：`P(up) = Φ( ln(S/K) / (σ·√(s−40)) )`。

| ID | 任务 | 要点 | 前置 |
|---|---|---|---|
| L-00 | 定价引擎 | σ 在 TWAP 上估计；**尾部不得用正态分布**（改经验条件分布——`Φ()` 误差最大处恰是 L-03 所在的 P>0.95 区域）；输出须含不确定度 `σ_P` | S-01~S-06 |
| L-01 | 确定性套利 | `ask(UP) + ask(DOWN) < 1 − fees` 则两边买入持有至结算。**零预测、无方向风险。全仓现无此检查**（项目名为 ArbitrageTool 但 `checkBinanceArbitrage` 实际是方向性动量判断）。**建议最先实装**：它能廉价回答「执行链路能否参与速度竞争」，该答案决定 L-02 是否值得投入 | B-04 |
| L-02 | 终局收敛 | 剩余 s 秒时翻转所需未来均值 `F* = (60K − (60−s)A)/s`，分母是 s 故双曲式爆炸。示例：剩 15 秒、已实现 45 秒均值高于 K 0.1%，则需 15 秒内跌 0.4% ≈ **8σ**，结果已锁定；而按现价定价者可能标在 0.75。**先做离线测量（录盘口算偏差，不交易），成本极低** | L-00, S-06 |
| E-07 | 定向流检测与熔断 | **独立于定价模型的防线**，且是 L-03 / L-04 的**前置条件**。监测：成交量异常倍数、单侧深度突变、基差异常扩大、单向连续击穿报价。触发则停止报价 / 停止接单。原则：**宁可错误停止，不可错误参与**——漏机会的成本有上限，参与一次定向流没有 | B-04 |
| L-03 | 尾部错价 | 项目自身文档已有该洞察（`docs/project_comprehensive_intro.md:54`）。做对的版本需经验分布 + 显式模型不确定度。现有 `edge_threshold: 0.03` 是常数，但模型在 s=600 与 s=60 时可靠度差一个数量级，阈值必须随置信度缩放。**主要威胁是逆向选择**：「模型说 0.995、盘口挂 0.90」——若卖方正打算在末段把价格按回去，那不是错价而是逆向选择，且**模型越自信越容易成为目标**，无法靠改进模型解决 | L-00, E-07 |
| L-04 | 做市 | `takerOnly: true` → maker 零手续费，叠加 `makerRebatesFeeShareBps: 10000` 与流动性奖励（`rewardsMinSize` / `rewardsMaxSpread`）。该收入不依赖预测。**但做市在定义上就是向信息优势方提供流动性**，在有操纵记录的市场上这是核心风险而非边缘风险。E-07 未验证有效前不得投入真实资金 | L-00, E-07 |

**执行策略（横切）**：默认做 maker（E-1）；出场看 edge 收敛而非固定价差（E-2）；仅当模型判定「已基本确定」时持有至结算（E-3）；仓位按二元 Kelly `f* = (q−p)/(1−p)` 的 **1/5 ~ 1/10**（E-4，因 Kelly 假设已知 q 而实际不知）；硬风控独立于模型（E-5）；尊重 `orderMinSize`（E-6）。

---

## 流程要求

### P-03 每个 PR 必须回答的问题
本项目在一年内被三次平台变更击中，三次都是数月后才发现。失败模式不是「想不到」，是「没去看」。

**因此每个涉及外部接口、合约地址、协议字段、结算规则的 PR，必须在描述中回答：**
> 本次改动依赖的外部前提是什么？最后一次对照官方文档验证是在何时？出处链接。

无法回答的 PR 不予通过。

### 不得做的事
1. **P-02 完成前不得编写下单层代码。**
2. 不得据本文档中的合约地址、签名域版本、API 路径直接编码——须以官方文档为准。
3. 不得在 E-07 未验证有效前为 L-03 / L-04 投入真实资金。
4. 不得用 2026 年 2 月的历史数据调参：该数据采集于 2026-08-07 结算规则变更**之前**，描述的是一个已不存在的规则。
5. 不得在 S-09（赔率结构）完成前调整任何指标参数。

---

## 审计方的验收职责
按各任务的「验收标准」出 PASS / FAIL / PARTIAL 报告（含证据路径），不按「是否改了代码」判定。波次 4 各层若触发证伪判据，审计结论是**放弃该层**，而非调参。
