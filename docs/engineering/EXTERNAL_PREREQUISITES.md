# P-02 外部技术前提核对表

Refs #12。实施方：Codex；独立审核：Claude Code；最终审批：项目负责人。

核查日期：**2026-11-29 America/Guayaquil（UTC-05:00）**；证据采集始于 **2026-11-30 04:43:08 UTC**。逐请求实际时间、响应 Date、URL、状态码与原始体 SHA-256 见 [manifest](evidence/issue-12/manifest.json)。这是时点快照，不是后续市场的永久配置。

实施基线：fetch 最新 `origin/main` 后的 **`585ff47cf742a3393bf20ace9e96b9fab1ba3630`**；审计基线：**`3b758f0`**。二者不可互换；本文本地代码定位均以实施基线为准。独立 worktree / 分支：`codex/issue-12-p02-external-prerequisites`。仓库无已跟踪 `AGENTS.md`；已读 IMPLEMENTATION_TASKS、SAFETY_POLICY、PROJECT_CHARTER、ARCHITECTURE_BASELINE 与 Issue #12 原文及评论（0 条）。没有重新审计全仓，没有修改其他 Issue 文件。

## 结论及状态口径

**四币已处于混合账本：本次 04:30–04:45 UTC 的 BTC、ETH 为 CTF，SOL、XRP 为 Protocol V2。** SOL/XRP 虽同时有 `clobTokenIds`，也不能因此选 CTF。旧代码的签名域 `"1"` 和旧抵押物不能直接沿用。Data API v1 的官方退役日为 **2026-11-02**；旧 `/trades` 实测 410。TWAP 不是公开免鉴权流；本次核查时 Chainlink key 新要求已生效。

- **VERIFIED**：所述限定结论有官方明确说明，或已获公开只读响应；不表示真实下单、余额、结算或订阅已端到端验证。
- **PARTIAL**：只证实部分子命题，其余明确列为 UNVERIFIED。
- **UNVERIFIED**：官方资料未确认，或本任务无权/无法验证。
- **CONFLICTING**：审计假设、官方页面或接口快照间存在差异；保留各方证据，不自行裁定。具体冲突类型在下文说明。

所有条目的“核查时间”均为上面的核查日期，精确时间按证据文件名查 manifest。官方文档的相关原文和原始行号集中保存在 [official-sources.md](evidence/issue-12/official-sources.md)；下列链接是官方原出处。

## 逐项核对

| # / 对象 | 原代码或审计假设 | 当前验证结果与边界 | 官方出处 / 本地证据 | 适用市场或版本 | 后续影响 | 状态 |
|---|---|---|---|---|---|---|
| 01 当前 CLOB | `src/orderutils.go` 使用旧 Exchange、域 `1`，订单含 nonce/feeRateBps/taker | CLOB V2 于 2026-04-28 上线；生产 host 仍是 `clob.polymarket.com`；无旧签名兼容。Protocol V2 又增加 ExchangeV3 路径，不能把“CLOB V2”当作所有市场统一签名域。未提交订单验证拒单 | [CLOB 迁移](https://docs.polymarket.com/v2-migration)、[changelog](https://docs.polymarket.com/changelog/predictions.md)，official-sources 对应节 | 生产 CLOB；CTF / Protocol V2 并存 | B-00 | VERIFIED（官方规则） |
| 02 两个 V2 的区别 | 审计曾将协议迁移与撮合升级混称；当前清单已提醒区分 | CLOB V2 是后端、Exchange、pUSD 和订单结构升级；Protocol V2 是新的 PositionManager 账本、Router 与模块化结算。CTF 域 `2`；Protocol V2 域 `3`。官方 rollout：SOL/XRP 等 5m/15m 从 11-23 08:30 ET 分阶段启用；不是全币一次切换 | [Protocol V2 总览](https://docs.polymarket.com/migrate/polymarket-v2/overview.md)、[API 迁移](https://docs.polymarket.com/migrate/polymarket-v2/api-integrations.md) | 每个市场的 `version` | B-00、N-06、B-02 | VERIFIED |
| 03 四币 15m 实际账本 | Issue/清单称四币 `v1`、无 positionIds、仍为 CTF | 同一窗口 BTC/ETH `v1`，SOL/XRP `v2`；后两币同时含 positionIds 与 clobTokenIds。SOL 按 ID 交叉查询一致；两币公开盘口也有 `version:v2`。账本归属按官方字段映射推断，未读链上余额/交易回执。不能外推下一窗口 | [Gamma SOL 市场](https://gamma-api.polymarket.com/markets/7441001)、[ID 选择规则](https://docs.polymarket.com/migrate/polymarket-v2/api-integrations.md)，gamma-*.json、book-*.json | 1796013000 窗口 / 4 个具体市场 | B-00、B-02、N-06 | CONFLICTING（审计假设 vs 本次实测；官方 rollout 与实测一致） |
| 04 合约和网络 | `src/orderutils.go:108` 仍为旧 Exchange/USDC.e；审计建议改地址 | 官方主网 Polygon `137` 地址见下表，SDK 固定 commit 可交叉核对；未做 eth_getCode/代理实现/链上部署验证。Neg Risk Adapter 的 changelog 与当前合约页有范围表述冲突，禁止当作一个地址替换问题 | [合约目录](https://docs.polymarket.com/resources/contracts.md)、[官方 SDK config](https://github.com/Polymarket/clob-client-v2/blob/2a3f0b02b46de77afee2364881e0256eab4d75cb/src/config.ts)，official-sources | Polygon mainnet；不将 Amoy 配置当生产证据 | B-00、N-06 | CONFLICTING（地址发布可核实，部分用途冲突） |
| 05 订单与签名 | `src/order/model/order.go`、`src/orderutils.go:153` 为旧结构/域 | 签名结构删 taker/expiration/nonce/feeRateBps，加 timestamp(ms)/metadata(bytes32)/builder(bytes32)；**expiration 仍在 HTTP body，未被签名**。域名仍 Polymarket CTF Exchange；CTF 域2、ExchangeV3 域3；API L1 ClobAuthDomain 仍域1。signatureType 还含 POLY_1271=3，现有 Go 枚举仅0/1/2 | [CLOB 迁移](https://docs.polymarket.com/v2-migration)、[Protocol API 迁移](https://docs.polymarket.com/migrate/polymarket-v2/api-integrations.md)、[SDK typed data](https://github.com/Polymarket/clob-client-v2/blob/2a3f0b02b46de77afee2364881e0256eab4d75cb/src/order-utils/model/ctfExchangeV2TypedData.ts) | CTFExchangeV2 / ExchangeV3；具体字段见下文 | B-00 | VERIFIED（静态文档及 SDK；未签名/发单） |
| 06 抵押物转换 | Go Collateral=USDC.e；审计提到 pUSD/wrap | 交易抵押物 pUSD，Polygon ERC20、6 位小数。Onramp wrap(asset,to,amount)，文档要求 asset=USDC.e 且需批准 Onramp；Offramp 对称 unwrap。CTF 另有 collateral adapter；Protocol V2 持仓不自动转换旧 CTF。暂停/权限/持有余额未测；文档“native USDC backing”与 USDC.e wrap 表述并存 | [pUSD](https://docs.polymarket.com/concepts/pusd.md)、[合约](https://docs.polymarket.com/resources/contracts.md)、[合约迁移](https://docs.polymarket.com/migrate/polymarket-v2/contract-integrations.md) | 两账本共享 pUSD 系统，持仓分离 | B-00、N-06 | PARTIAL（文档已确认；转换可执行性 UNVERIFIED） |
| 07 费用/返佣 | 审计用 BTC 0.05、rebateRate=0.2、1000bps；PnL 未扣费用 | 公式 C×r×p×(1−p)，maker=0；当前 BTC15m r=.05，ETH/SOL/XRP r=.01。100股@.5 分别1.25/.25。返佣已于11-20改为账户等级；Gamma rebateRate=.2 不是账户 maker 返佣率。费用页用 USDC、返佣页用 pUSD，单位措辞有差异，详见下文 | [Fees](https://docs.polymarket.com/trading/fees.md)、[Maker Rebates](https://docs.polymarket.com/programs/maker-rebates.md)、[Taker Rebates](https://docs.polymarket.com/programs/taker-rebates.md)，gamma-*.json | 当期具体市场 / 11-20后费制 | R-02、B-00 | CONFLICTING（文档单位；费率实测与分类表一致） |
| 08 Gamma 发现 | public-search 主路径；slug 回退；审计称 /events 退役 | 官方当前发现示例使用 `/events/keyset`；旧 `/events` 及 `/markets?slug=` 实测仍200且带 Deprecation:true、Sunset:2026-05-01。keyset 实测200。slug 能定位本次四市场，不证明长期格式保证；**未复测 public-search 是否缺失15m** | [发现文档](https://docs.polymarket.com/market-data/discover-markets.md)，manifest 的 gamma-events / gamma-keyset / gamma-* | Gamma 元数据；与 Data API v2 分开 | B-02 | CONFLICTING（Sunset 已过但仍服务；保留响应） |
| 09 时间/状态字段 | 清单称 eventStartTime 权威、startDate 是创建时间；可能追加 ready/funded 等门禁 | 样本 eventStartTime=04:30Z，endDate=04:45Z；startDate 前一天，**不能证明它就是 createdAt**。官方 schema 只给 eventStartTime 类型，未完整定义。Gamma 无 endTime，Go EndTime 是应用状态，不是 API 别名保证。active/closed/acceptingOrders 有官方定义；ready/funded/tradingEligible 未获充分语义，四币 ready=funded=false 但 acceptingOrders=tradingEligible=true | [市场细节](https://docs.polymarket.com/market-data/market-details.md)、[Gamma schema](https://docs.polymarket.com/api-reference/markets/get-market-by-id.md)，gamma-*.json | 15m 样本；状态不可代替实际盘口新鲜度 | B-02、N-04 | PARTIAL；额外状态语义 UNVERIFIED |
| 10 Data API | 清单称 v1于10-24退役；裸路径及数组响应 | 官方为11-02退役；v2 host不变、前缀 /v2、data/pagination envelope、snake_case、cursor、condition 替 market，旧 market/offset 参数400。旧 trades410；v2 trades200含data/pagination。未用真实钱包验证 positions；不将一次 trades 探测当成11调用点通过 | [Data迁移](https://docs.polymarket.com/migrate/data-api-v1-to-v2.md)、[OpenAPI](https://data-api.polymarket.com/v2/openapi.json)，data-*-trades.json / data-v2-openapi.json | Data API v2；不涉及 Gamma 路径前缀 | B-06、N-02、N-06 | VERIFIED（迁移契约及 trades传输）；positions对账 UNVERIFIED |
| 11 Chainlink 结算 | 代码用 Binance 现价/open；审计为60s TWAP | 8-07官方变更：15m使用60s回看，price-to-beat与终值来自相同 TWAP feed。四市场 cryptoMarketConfig 都 twapEnabled/60；各规则要求同币USD TWAP，终值≥起值为Up。**不是整段15分钟均值**，也不是每60秒才发布。到期时最终采用的具体 report/gap边界未做链上/实际结算对账 | [changelog](https://docs.polymarket.com/changelog/predictions.md)、[TWAP定义](https://docs.chain.link/data-streams/concepts/twap-streams)，gamma-*.json | 本次 BTC/ETH/SOL/XRP15m | S-04、S-01/02/03/05/06 | VERIFIED（规则）；终局report匹配 UNVERIFIED |
| 12 四币 TWAP 获取 | 清单仅第三方 PolyBolt 线索；现有 TopicCryptoPricesChainlink 被当潜在替代 | 官方 PolyBolt 提供四币60s TWAP；须 CLOB凭证 + Chainlink API key + provider=chainlink，11-30 00:00UTC生效。费用/账户许可未公开确认；目录四页各一次429，未重试、未绕过。直接 Chainlink 数据流为另一需鉴权/订阅的渠道，**不能假设与 PolyBolt key 通用** | [PolyBolt](https://docs.polymarket.com/api-reference/live-data/overview.md)、[Chainlink计费](https://docs.chain.link/data-streams/billing)、[限制](https://docs.chain.link/data-streams/rate-limits)，manifest / 下文四币表 | 现时权限与数据流；不是公开免鉴权订阅 | S-04（账户许可及费用前置）、B-04 | PARTIAL；实际订阅/报价/stream IDs UNVERIFIED |
| 13 Binance 合约 WS | `src/binance_ws.go:16` 为 fstream根 `/stream?streams=` | 官方现行 kline 属 `/market`，例如 `wss://fstream.binance.com/market/stream?streams=btcusdt@kline_15m`。高频深度走/public，用户数据/private；旧根路径4-23迁移后不能依赖其推送 kline。仅文档核对，未跑15分钟流或应用 | [Binance迁移通知](https://developers.binance.com/en/docs/products/derivatives-trading-usds-futures/websocket-market-streams/Important-WebSocket-Change-Notice)，official-sources:binance-doc.md | USDⓈ-M futures；不是spot或WS下单API | B-01 / Issue #6 | VERIFIED（端点归属）；运行验收 UNVERIFIED |
| 14 Go 与官方客户端 | 本仓为旧Go实现；清单称官方TS/Python/Rust、无Go | 当前推荐 unified TS `@polymarket/client`、Python `polymarket-client`；unified Rust在开发，legacy Rust仍有迁移路线。当前支持表没有Go，**不等于从未有官方Go工具**（本仓声明 vendored go-order-utils）。签名、账本选择、Data envelope、TWAP鉴权均落后。legacy SDK可作源码证据，不能当推荐新接入版本 | [SDK支持](https://docs.polymarket.com/getting-started/sdks-apis.md)、[SDK迁移](https://docs.polymarket.com/migrate/clob-sdk-to-unified-sdk.md)、[固定官方SDK](https://github.com/Polymarket/clob-client-v2/tree/2a3f0b02b46de77afee2364881e0256eab4d75cb)，official-sources | 现有Go vs 当前官方支持面 | B-00、B-06、S-04 | PARTIAL（版本资料本身有差异，见下文） |

## 四币样本与适用边界

窗口是 **2026-11-30 04:30:00–04:45:00 UTC**（当地 11-29 23:30–23:45）。首次四币 Gamma 请求在 04:44:38 UTC 左右发出；随后盘口交叉核对发生在窗口结束后，**不证明当时仍可交易**。响应缓存 Date 与客户端核查时间均保留，不能把较旧响应头当实时链上事实。

| 币种 | 市场 ID / slug | Gamma version / ID字段 | 按官方规则映射的账本、Exchange / 域 | feeSchedule.rate |
|---|---|---|---|---|
| BTC | 7441020 / btc-updown-15m-1796013000 | v1 / clobTokenIds；positionIds缺失 | CTF / CTFExchangeV2 / 2 | .05 |
| ETH | 7441021 / eth-updown-15m-1796013000 | v1 / clobTokenIds；positionIds缺失 | CTF / CTFExchangeV2 / 2 | .01 |
| SOL | 7441001 / sol-updown-15m-1796013000 | v2 / positionIds；也有clobTokenIds | PositionManager / ExchangeV3 / 3 | .01 |
| XRP | 7441004 / xrp-updown-15m-1796013000 | v2 / positionIds；也有clobTokenIds | PositionManager / ExchangeV3 / 3 | .01 |

上述是官方字段的解释，不是链上调用证明。当前样本均 negRisk=false。官方要求按 version 选 ID，即使两个字段同时存在；缺失或不支持的 version、ID 非十进制字符串、outcomes 与 ID 数量不匹配时，不应猜测协议。应保留十进制字符串精度。

额外观测：Gamma 的 BTC/SOL/XRP tick=.01、ETH=.001；稍后的四币 book tick均=.001，min_order_size均5。时间及缓存不同，不能认定同瞬间矛盾，也不能硬编码审计里的统一tick=.01。由 B-00/S-07 在有效盘口快照中重新核验。

## 官方地址、订单结构及持仓操作

下表仅记录 [官方合约目录](https://docs.polymarket.com/resources/contracts.md) 的 **Polygon mainnet（chainId=137）发布地址**，不保证已独立验证部署字节码。代理合约取 proxy，不取 implementation。

| 用途 | 地址 | 适用范围 |
|---|---|---|
| CTFExchangeV2 | `0xE111180000d2663C0091e4f400237545B87B996B` | CTF / domain2 |
| NegRisk CTFExchangeV2 | `0xe2222d279d744050d28e00520010520000310F59` | CTF neg-risk / domain2 |
| Conditional Tokens | `0x4D97DCd97eC945f40cF65F87097ACe5EA0476045` | CTF账本 |
| ExchangeV3 | `0xe3333700cA9d93003F00f0F71f8515005F6c00Aa` | Protocol V2 / domain3 |
| PositionManager | `0x006F54F7f9A22e0000CC2AB60031000000ae9fEF` | Protocol V2账本 |
| Router | `0x12121212006e4CD160D18e3f00711DA5c3372600` | V2 split/merge/redeem |
| BinaryModule | `0x1000008dD9001B968442c1000017eaE6E0dA00Ba` | V2二元市场 |
| NegRiskModule | `0x200000900045e3B6259600682756002200028933` | V2 neg-risk |
| AutoRedeemer | `0xa1200000d0002264C9a1698e001292D00E1b00af` | 官方称兼容两账本；本任务不批准授权/启用 |
| pUSD | `0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB` | 交易抵押物，6 decimals |
| CollateralOnramp | `0x93070a847efEf7F70739046A929D47a521F5B8ee` | USDC.e→pUSD |
| CollateralOfframp | `0x2957922Eb93258b93368531d39fAcCA3B4dC5854` | pUSD→USDC.e |
| USDC.e | `0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174` | wrap文档指定资产，非当前订单抵押物 |
| CtfCollateralAdapter | `0xAdA100Db00Ca00073811820692005400218FcE1f` | CTF抵押物操作 |
| NegRiskCtfCollateralAdapter | `0xadA2005600Dec949baf300f4C6120000bDB6eAab` | CTF neg-risk抵押物操作 |
| Neg Risk Adapter | `0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296` | 当前合约页仍列CTF neg-risk交易批准检查；见冲突 |

两个现行交易路径共享以下 **EIP-712 signed struct**（官方迁移指南及固定 SDK 一致）：

```text
Order(uint256 salt,address maker,address signer,uint256 tokenId,uint256 makerAmount,uint256 takerAmount,uint8 side,uint8 signatureType,uint256 timestamp,bytes32 metadata,bytes32 builder)
```

域为 `name="Polymarket CTF Exchange"`、`chainId=137`，其 version/verifyingContract 按账本选上表。signed side是0/1，wire side是BUY/SELL。timestamp毫秒；它不是expiration。metadata/builder为bytes32，未使用时官方示例为零。订单外层过期控制与签名字段必须分开对照，不能因签名移除 expiration 就从 HTTP body 一并移除。API L1认证域仍为1，与交易域不是同一个对象。[官方迁移依据](https://docs.polymarket.com/v2-migration)。

Protocol V2 的 BUY批准 pUSD→ExchangeV3，SELL批准 PositionManager→ExchangeV3；余额缓存条件资产类型为 `CONDITIONAL-V2`，CTF保留 `CONDITIONAL`。Router 的 split/merge/redeem 使用 bytes31 conditionId，redeem还需 outcomeIndex(YES=0/NO=1) 与显式amount（6位基准单位）；与CTF index sets=1/2不同。bytes32条件ID缩窄前需检查末字节为0。旧 CTF 持仓不会因为迁移 SDK 自动变为 V2；已有 CTF 路径仍需保留。[官方合约迁移依据](https://docs.polymarket.com/migrate/polymarket-v2/contract-integrations.md)。**这里只登记技术契约，没有执行批准、转换或赎回。**

## 费用与尚存差异

已核实费曲线 `fee = C × rate × p × (1-p)`；当前四币 exponent=1、takerOnly=true。`makerBaseFee=takerBaseFee=1000`、`makerRebatesFeeShareBps=10000` 仍出现在Gamma，不应将这些旧字段直接当当前账户费用或返佣比例。maker是实际增加并被动成交的流动性角色，不是所有限价单；主动穿价限价单仍可能是taker。

11-20后的 maker标准等级按30天加权量 `Σ C×p×(1-p)`：<200k=0%，200k–<1m=3%，1m–<4m=7%，4m–<10m=10%，≥10m=15%；每日pUSD支付，最低累计1pUSD，活动可能覆盖标准比例。每笔理论 rebate=该合格fill产生的taker费用×maker等级比例。Gamma `feeSchedule.rebateRate=.2` 官方称为市场级比例，明确不等于账户maker等级。[官方 Maker规则](https://docs.polymarket.com/programs/maker-rebates.md)、[字段定义](https://docs.polymarket.com/market-data/market-details.md#trading-fees)。

[Taker等级规则](https://docs.polymarket.com/programs/taker-rebates.md) 与11-20 changelog列 Gold/Platinum/Diamond/Obsidian/Onyx 为10/25/40/50/60%，不能预设本项目账户有任何返佣。未读账户、未取成交账单，实际费扣、舍入、返佣与gas均UNVERIFIED；收益核算应由R-02做独立对账。

必须保留的差异：

1. **官方文档 vs 官方文档**：Fees页用USDC说明计费/5位舍入，Maker页用pUSD说明计费/5位舍入与支付；Protocol V2 API页明确BUY费用增加抵押物支出、SELL费用从收入扣除。本文不把USDC/pUSD记账资产标识自行等同，应按实际返回及资产合约核验。
2. **官方文档 vs 官方文档**：7-14 changelog称旧Neg Risk Adapter退役、pUSD操作使用`0xadA200...`；当前Contracts页却明确`0xd91E80...`仍用于CTF neg-risk批准检查，且与`0xadA200...`用途不同。SDK config保留d91。可能是操作范围差异，但本次不自行消解，B-00/N-06应按具体操作重新核实。
3. **审计 vs 当前官方/实测**：四币全CTF、统一.05费率、v1在10-24退役均不适合作当前实现前提。只更正本文，不改其他Issue的任务清单。
4. **官方HTTP头 vs 接口行为**：旧Gamma/events和/markets带已过期Sunset却仍200；keyset可用。按接口分别迁移，不能宣称旧路由已不可用，也不能宣称它将永久保留。
5. **官方版本资料 vs 官方版本资料**：SDK迁移页 Rust段称current=0.7.0，而11-12 changelog列0.9.1支持Protocol V2的Amoy签名。不能仅靠“current”一词选版本，也不能将Amoy支持声明当生产端到端证明。

## 四币 TWAP 的获取、访问及限制

官方支持的 Polymarket渠道为 **`wss://ws-live-v2.polymarket.com/ws`**。先发送CLOB凭证auth，并在同一首auth帧提供 `chainlink_api_key`；随后按下表订阅。这里只给非可执行字段契约，不提供凭证或进行鉴权。

| 结算源目录（Gamma提供） | PolyBolt原生WS channel / filter | 官方支持 | 本次实测 / 权限和费用状态 |
|---|---|---|---|
| [BTC/USD TWAP60](https://data.chain.link/streams/btc-usd-twap-60s-streams) | price.crypto.twap / symbol=btcusd, window_seconds=60, provider=chainlink | 支持列表明确列出 | 目录429；未订阅；实际账户许可/价格/streamID UNVERIFIED |
| [ETH/USD TWAP60](https://data.chain.link/streams/eth-usd-twap-60s-streams) | price.crypto.twap / symbol=ethusd, window_seconds=60, provider=chainlink | 同上 | 目录429；未订阅；同上 |
| [SOL/USD TWAP60](https://data.chain.link/streams/sol-usd-twap-60s-streams) | price.crypto.twap / symbol=solusd, window_seconds=60, provider=chainlink | 同上 | 目录429；未订阅；同上 |
| [XRP/USD TWAP60](https://data.chain.link/streams/xrp-usd-twap-60s-streams) | price.crypto.twap / symbol=xrpusd, window_seconds=60, provider=chainlink | 同上 | 目录429；未订阅；同上 |

依据：[PolyBolt官方鉴权、支持币种与限制](https://docs.polymarket.com/api-reference/live-data/overview.md)。unified SDK topic名是 **`prices.crypto.twap`（复数）**，原生WebSocket channel是 **`price.crypto.twap`（单数）**，不能互换。Chainlink-only；其他window不供数据；选择Pyth/Binance现价不能替代相同结算TWAP。旧 `crypto_prices_chainlink` 不足以满足S-04。

自11-30 00:00UTC，显式provider与Chainlink key均已要求；官方key申请入口为[申请表](https://institutional.polymarket.com/request-chainlink-api-key)，本任务未提交申请。每连接64个(channel,filter)订阅对；订阅/退订帧20/s（batch算一次）；帧64KB；auth每连接8次；服务器每25s ping、两次未pong关闭。重连后应重新auth/订阅，并核对subscribed实际provider和source；初始snapshot约前两分钟，重发相同订阅不补snapshot。公开文档未给本项目key的价格、审批时限、四币许可范围或账户额度；不得据文档可读推出免费可用。

另一条官方渠道是直接 [Chainlink WebSocket](https://docs.chain.link/data-streams/reference/data-streams-api/interface-ws)：`wss://ws.dataengine.chain.link/api/v1/ws?feedIDs=...`，需要UUID/API key、secret/HMAC与准确的stream IDs；Go官方SDK教程存在。这与“Polymarket当前无Go交易SDK支持项”无冲突，是不同服务。直接服务的 [Billing](https://docs.chain.link/data-streams/billing) 采用订阅制、需咨询mainnet价格，旧pay-per-verification已弃用；[Rate limits](https://docs.chain.link/data-streams/rate-limits) 写明限额依服务协议，self-service示例每用户20并发WS、每REST端点10req/s，并禁止未经许可的代理再分发。**这些限额不能套用到PolyBolt。** 四币具体feedID、直接订阅许可、适用report schema、是否与PolyBolt终局值一致均UNVERIFIED。未购买、未调用可能收费的鉴权数据接口。

Chainlink定义TWAP为滑动回看，以观测时间为锚，按price×duration加权；底层报告通常约1秒，但报告跨gap时按覆盖区间权重处理。60s是回看长度，非更新频率；不应把“约1Hz”提升为服务SLA。S-04需在获授权的独立任务中验证provider、时间戳、断线缺口、终局report与参考价一致性。

## 后续 Issue 的具体影响

| 任务 | 本次可直接交付的前提 | 尚需后续验证 / 禁止据此假设 |
|---|---|---|
| B-00 | 现有Go为旧签名；两账本已同时出现在目标币种；必须分version/ID/domain/批准目标；expiration签名与wire分开 | 选择并固定当前官方客户端版本、离线签名向量、真实订单端到端验收属于后续授权；本PR未放行真实交易 |
| B-02 | events/keyset、字段类型和四币精确样本；eventStartTime与endDate匹配15m窗口；旧路由已带退役头 | 连续4回合四币发现、public-search覆盖、字段缺失策略及状态门禁；不要把ready/funded=false作为已证明拒绝条件 |
| B-06 | /v2契约、envelope/casing/cursor/filter迁移；旧trades410 | positions/closed-positions→统一positions(status)、traded→user-stats；health应按/v2/status语义核验，不能盲加前缀。11调用点逐一确认，真实钱包对账未测 |
| S-04 | 四币Chainlink-only60s订阅契约；生效中的双凭证要求；PolyBolt限制 | **缺许可与费用确认，实际订阅阻塞**。不得用现价替代、不买服务；需负责人在后续授权中解决账户访问，然后双源采集 |
| R-02 | BTC .05 vs其余.01、maker0、当前等级返佣与样本feeSchedule | 实际费用资产/舍入、fill角色、账户等级、gas、到账返佣逐笔核对；不得按20%或10000bps固定返佣 |
| N-06 | CTF保留；ProtocolV2 Router(bytes31,outcomeIndex,amount)、PositionManager批准和payout语义 | 不能仅改地址；Adapter冲突、Relayer支持范围、两账本赎回需后续独立验证；定时器不开 |

并影响B-01/#6（kline端点）、B-04（TWAP访问）、N-04（endDate/EndTime）、S-07（tick/min_size）。这里只登记影响，不修改其文件或实现方案。

## 自检及 Claude Code 交接

Issue #12原始验收为“一份带官方出处的现状表”，包含CLOB/合约、订单/签名域、抵押物、费用、发现、Data API、TWAP订阅，并要求P-02完成前不写下单层代码。本交付覆盖全部14项和8个记录维度（核查时间统一声明、逐请求manifest精确记录），**文档交付自检 PASS；外部接入就绪 PARTIAL**。UNVERIFIED/CONFLICTING仍保留，不能因现状表完成就认定B-00/S-04等门禁已满足。独立审核与负责人审批未执行。

证据目录：[evidence/issue-12](evidence/issue-12/README.md)。自检结果在self-check.json；验证仅为文档链接、JSON、哈希、范围和事实一致性，不启动应用、不运行含网络或交易初始化的测试。无业务代码/依赖变更，因此未运行Go build/test/race。主工作区既有未提交文档未动；未运行服务、未查看.env或账户凭证、未签名、未下单/撤单/赎回/授权、未购买服务、未绕过地理或访问限制。

Claude Code优先检查：

1. 从原始Gamma及book复核SOL/XRP已v2、双ID共存，避免沿用Issue原假设；注意客户端时间与缓存Date、窗口结束后的盘口边界。
2. 按固定SDK源和官方迁移页核对域2/3、signed struct、wire expiration；区别API auth域1。地址仅文档层验证，未证明链上部署。
3. 复核TWAP双凭证新要求与四币60s，确认S-04访问/费用仍阻塞；目录429没有绕过。
4. 保留Neg Risk Adapter、USDC/pUSD措辞、Rust版本、Gamma Sunset及tick时序差异；不能自行归一化后据以编写资金操作。
5. 复核Data API实际410与迁移契约，positions对账尚未验证；检查费率按币种、maker返佣按账户而非Gamma旧字段。

回滚为撤销本PR的文档/证据提交；不影响运行配置。PR使用Refs #12、保持Draft、不自动关闭Issue、不合并。
