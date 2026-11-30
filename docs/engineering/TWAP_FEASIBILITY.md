# #51 Chainlink 60s TWAP 访问与采集可行性

核查日期：**2026-11-30 America/Guayaquil（UTC−05:00）**。公开资料采集的逐请求 UTC 时间、HTTP 状态、响应 Date 与 SHA-256 见 [manifest](evidence/issue-51/manifest.json) 和 [补充 manifest](evidence/issue-51/manifest-extra.json)。本报告的“当前”仅指此快照。

任务：[Issue #51](https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/51)，关联 #12 / PR #48，阻塞 #14（S-04），影响 #13（B-04）。用户本次授权执行公开研究；不包含申请账户、生成或使用凭证、订阅、接受条款或付费。实施基线 **`0752c404ea14e2cc633994f7cb37595a6dc19d26`**；分支 `codex/issue-51-twap-feasibility`。无 AGENTS.md。仅新增本报告及证据，不改变策略和工程门禁。

## 决策结论

**优先考虑 Polymarket 提供的免费 key → PolyBolt 路径；当前实际采集为 BLOCKED。Chainlink 直连自助订阅在“无额外费用”条件下为 NO-GO。**

官方 [key 申请页](https://institutional.polymarket.com/request-chainlink-api-key) 明确提供免费申请渠道，并要求团队核验账户后发放 key。这补充了 #12 中“费用/许可未确认”的旧快照，但不证明本项目已获批准，亦不证明落盘、历史回补和任何规模的使用均免费。直连 [注册说明](https://docs.chain.link/data-streams/sign-up) 明确自助订阅无免费层；单 feed 选择起价 **USD 150/month**，按 30 天周期计费。此起价不是四币 TWAP 报价，不能直接乘四作为预算。

状态含义：GO = 当前授权范围内可以执行所列活动；BLOCKED = 有潜在路径，缺资格、授权或运行证据；NO-GO = 所列方案与零新增费用/相同结算源要求不符。**研究交付完成不解除 #14/#13 的数据门禁。** 独立审核、负责人决策仍待完成。

## 可行性与成本矩阵

以下所有行核查日期均为 2026-11-30；编号对应文末来源表。

| 路径 / 活动 | 四币 60s 覆盖与鉴权 | 费用与成本边界 | 资格、授权及未验证项 | 当前决定 |
|---|---|---|---|---|
| 官方公开资料、无鉴权 Discovery 元数据 | 不含受限价格报告；目录可公开查询 [C7] | 本研究未产生订阅费；不代表报告免费 | 已 GET 文档和目录；未访问账户 | **GO：仅研究** |
| Polymarket 免费 key + PolyBolt | 文档列 BTC/ETH/SOL/XRP；CLOB 三项凭证 + 专用 Chainlink key，显式 provider [P1–P3] | key 申请页标明免费；未公布本账户四币持续采集、存储/历史、SLA 的完整费率或承诺 | 需账户核验；未申请、未获 key、未订阅；个人/机构资格和数据许可待确认 | **BLOCKED**；零新增费用的优先候选 |
| Chainlink 主网直连自助订阅 | HMAC 身份与 secret、逐 feed entitlement；四币 60s feed ID 尚未取得 [C1,C5,C7] | 无免费层；单 feed 起价 $150/month，bundle 价格以目录/订单为准；四币总价、税费未确认 [C1,C2] | 需注册组织、Data Streams Admin、接受条款和支付；已有套餐是否覆盖本项目未知 | **NO-GO：零费用新增订阅**；若以后允许预算仍待授权 |
| 已有合法套餐/特别协议的直连 | 必须确认四币 TWAP 权限，不能借用他人 key | 可能没有增量费用，但本项目没有相关证据；不能套用免费 key 政策 | 负责人提供既有合同覆盖与服务方确认；PolyBolt key 不默认可用于直连 | **BLOCKED** |
| 旧 RTDS `crypto_prices_chainlink`、Binance/Pyth 现价或网页抓取 | 不是已核验的同源结算 TWAP；公开目录和网页展示也不是报告授权 | 即使免费也不满足目标 | 自算均价须另有基础报告及算法一致性证明，不能直接替代官方序列 | **NO-GO：作为结算 TWAP 替代** |

工程成本另计：双源时间对齐、持久化、重连去重、缺口标记、监控与结算对账。公开资料不足以承诺人天、实际延迟或 SLA。本任务只研究数据访问，未实施采集器。

## 四币渠道与发现证据

PolyBolt 原生地址为 `wss://ws-live-v2.polymarket.com/ws`，原生 channel 为 `price.crypto.twap`，每币 filter 为 `symbol` + `window_seconds:60` + `provider:chainlink`。Unified SDK topic 为 `prices.crypto.twap`（复数），不可与原生 channel 互换。[P1,P2]

| 币种 | PolyBolt symbol / 窗口 / 来源 | 结算目录链接（沿用 #12 规则证据） | 本次确认和剩余缺口 |
|---|---|---|---|
| BTC | `btcusd` / 60s / Chainlink | [BTC/USD TWAP60](https://data.chain.link/streams/btc-usd-twap-60s-streams) | 官方支持列表已列；账户订阅、feed ID、精度和终局 report 未验证 |
| ETH | `ethusd` / 60s / Chainlink | [ETH/USD TWAP60](https://data.chain.link/streams/eth-usd-twap-60s-streams) | 同上 |
| SOL | `solusd` / 60s / Chainlink | [SOL/USD TWAP60](https://data.chain.link/streams/sol-usd-twap-60s-streams) | 同上 |
| XRP | `xrpusd` / 60s / Chainlink | [XRP/USD TWAP60](https://data.chain.link/streams/xrp-usd-twap-60s-streams) | 同上 |

四币 15m 市场结算源和 `twapLookbackSeconds=60` 的市场证据引用 [#12 核对表](EXTERNAL_PREREQUISITES.md#四币-twap-的获取访问及限制) 及其原始 Gamma 文件；本任务未重新验证每个新市场，也未做终局对账。#12 的目录 HTTP 429 是历史事实；本次 web 工具尝试四个目录均报告 403，不能推断 TWAP 不存在，也不尝试绕过。

本次对 [公开 Discovery](https://api.dataengine.chain.link/api/v1/discovery?base_asset=BTC,ETH,SOL,XRP&quote_asset=USD&status=live) 进行一次无鉴权 GET，HTTP 200，返回 **8 条 CexPrice / V3**，四币各两条；没有匹配到 60s TWAP。响应保存在 [chainlink-public-discovery.json](evidence/issue-51/chainlink-public-discovery.json)。**这些现价 ID 不作为 TWAP ID。** 官方说明公开目录只列公开 streams，鉴权后才可见账户 entitled 的 hidden streams；故不能由这次响应否定 TWAP 存在或可申请性。[C7] 直接接入前仍须取得对应资产、USD、60s 窗口、主网、schema 和权限的完整映射。

## 账户、地域、申请和许可

**PolyBolt：** 先有 CLOB `apiKey/secret/passphrase`，再由官方申请入口取得 Chainlink key。原生协议在首个 auth 帧的顶层提供 `chainlink_api_key`，更换需新连接；CLOB authed 只证明该层认证成功，仍须逐项检查 subscribed ack、provider 与实际 TWAP 数据。[P1,P2,P6] 本研究未查阅任何本机秘密，也未生成或校验真实凭证。

官方申请表包含业务实体名、姓名、职位、邮箱、钱包地址，另有可选联系方式，以及 US / DeFi 平台选择（页面称一把 key 覆盖两者）。页面未说明无公司个人能否获批、审核时限、交易量门槛或是否有额外 KYC/KYB；不得把 US 选项解读为 DeFi 平台的地域豁免，也不得因本项目在研究/模拟就认定必获资格。[P3]

[地域文档](https://docs.polymarket.com/api-reference/geoblock) 的限制明确针对**下单**；其 IP 检查不能证明 PolyBolt 数据许可或账户所在地资格。本任务没有请求 geoblock 端点，没有存储用户 IP，时区 America/Guayaquil 也不能证明居住地。官方机构页说明资格在 onboarding 确认；未找到可证明本账户 TWAP 只读访问资格的完整地域清单。[P4,P5]

**数据用途：** 机构页要求 Capital Markets Entities 消费 Polymarket 数据时与 Polymarket/ICE 协商，范围包含原始、派生及匿名化数据。是否适用于本项目及 Chainlink TWAP 路径、个人内部研究与模拟落盘，须服务方确认，不自行认定全豁免或全面禁用。[P5] Chainlink 公平使用规则禁止把报告代理转发给许可外第三方，每个消费者应以自身凭证鉴权。[C3] 免费 key 不等于公开再分发权。内部原始留存期限、历史回补、派生指标、共享给审核者的边界、撤销/到期规则尚未获得书面确认。

**Chainlink 直连：** 需要邮箱/组织及 Data Streams Admin 权限，生成 HMAC 身份和 secret，并接受服务条款、为所选 feed 支付订阅。Candlestick 的 API key 与 core Data Streams secret 不可互换，更不能假设 Polymarket 代发 key 与它们通用。[C1,C5] 本次公共 terms 页面解析未给出可用的 Data Streams 专用合同条文，不能据此宣称已完成地域或合同审查；实际条款以申请/合同提供版本为准。

## 报价、配额与容量

| 项目 | PolyBolt [P1,P2] | Chainlink 直连 [C1–C3,C5] |
|---|---|---|
| 价格依据 | 免费申请 key；持续数据费和用途范围待核验 | 自助无免费层；单 feed 起价 $150/month；四币报价与 bundle 覆盖未知 |
| 计费边界 | 未见公开计费周期或自动续费说明；不假设有或无 | 30 天，整期收费、不按天折算；取消期末生效；bundle 与单 feed 可能重复计费；取消说明含人工确认 |
| 连接/订阅 | 每连接 64 个 `(channel,filter)`；4 个 TWAP 订阅占 4/64 | 自助每 user ID 20 个并发 WS；允许一个 WS 请求多个 feedIDs，但实际 entitlement 独立 |
| 控制/请求 | subscribe/unsubscribe 20 帧/s，batch 算一帧；64KB 帧限制；auth 每连接 8 次 | REST 每 user ID、每 endpoint 10 req/s（reports/latest/page/bulk）；合同限额可能不同 |
| 存活/重连 | 25s ping；漏两个 pong 关闭；429/503 遵守 Retry-After，带 jitter | 服务可主动正常断连；需重连与指数退避，429 遵守限额，不通过多 key 绕过 |
| 历史/缺口 | 新订阅快照含近 2 分钟；无数据可为空；不是无限历史回补保证 | REST 可取历史报告；套餐、保留期、完整性与回补费用未核验 |

容量判断是文档推导：四币订阅数在已公布的 PolyBolt 限额内，**不代表四币授权已开通、推送速率保证或已经通过负载验证**。60s 是回看窗口，不是每 60 秒才更新；约 1s 基础报告也不是端到端 SLA。[C4]

## 数据时间戳和缺口：后续采集契约

以下是建议给 #14/#13 的验收要求，尚未实现或实测。

- **PolyBolt 原始记录：** 保存 channel、symbol、window_seconds、source、`full_accuracy_value`（十进制字符串）、payload.timestamp、envelope.ts、seq、snapshot、dropped、connection_id 与本机 UTC/单调接收时间。源事件时间为 Unix **毫秒**；保留两处时间，不能换成到达时间。快照价格点与实时点结构不同，快照的 source/window 在批次层。[P1,P2]
- **序列与缺口：** seq 仅在同一连接、同一 channel 内比较；四币共用 channel，不能按单币期待 seq 连续。重连后重置，从新快照恢复并去重。seq 跳变、dropped、过期数据或断线要落盘质量标志；2 分钟以外仍未补齐的区间保留缺口，不插值成“官方 TWAP”。鉴权/策略错误须停止重试风暴；拒绝非 Chainlink 或非 60s 数据。[P1,P2]
- **Chainlink 报告：** 保留 feedId、完整报告、schema、价格缩放元数据、`validFromTimestamp` / `observationsTimestamp` / `expiresAt`。v2 TWAP 的 `price` 是该流窗口的均价，时间字段为 Unix **秒**；旧 nativeFee/linkFee 不是订阅账单。不能用 V3 现价 schema 解码 TWAP。[C6]
- **时间语义：** 基础报告可覆盖不同宽度区间；缺报可能由下一报告吸收，因此须读取 validFrom/observations。TWAP 锚定最新观测的滚动窗口，以价格覆盖时长加权；本机每秒平均不能保证复刻。到期秒没有报告时，按什么报告确定 opening/terminal TWAP 仍须平台确认及样本对账，不能自行选“最近一条”。[C4,C8]
- **Binance 双源：** 两条序列各保留源/接收时间、币种和报价单位；USD 与 USDT 不默认相同。只对时间匹配、质量合格样本统计基差及数据年龄，排除或单列缺口。未来用实测确定配对容差、陈旧门槛和样本量；本研究没有基差或延迟数值。来源选择不得通过静默切回现价掩盖 TWAP 故障。

## 提交负责人决策的事项（未执行）

建议先选择 **A：申请免费 PolyBolt key 的资格与许可确认**，保留零新增费用上限；如不批准则保持 #14/#13 BLOCKED。具体决策包如下，可分别批准，不能将询价视为订阅授权。

| 项目 | 建议授权内容 | 必须带回的证据 / 停止条件 |
|---|---|---|
| A 资格与免费条件 | 由负责人确认申请主体/账户/地域；授权提交 P3 所列个人及实体资料，并确认适用平台；允许向官方询问费用和许可 | 四币 60s 覆盖、是否需要做市或机构身份、免费期限/额度、是否接受个人；任何收费或额外条款均先返回决策 |
| B 许可 | 明确仅内部研究、落盘、基差统计和模拟；不对外提供原始报告 | 数据留存/历史/派生使用与机构许可范围的书面答复；未确认前不采集 |
| C 凭证与采集试验 | A/B 通过后另行授权安全凭证配置和受限时长的只读四币采集；不得使用生产交易凭证做测试 | 权限范围和隔离证明；四币 ack、有效快照/实时样本、重连/缺口证据、实际延迟/费用记录；不能只以 authed 判成功 |
| D 直连备选 | 仅当 A 不适用且负责人接受非零预算时，授权询问四币 TWAP feed ID、套餐/逐币价格、税费及地域条款 | 书面完整报价与权限清单、预算上限及取消条件；注册、付款、合同接受和订阅须分别获授权 |

可供负责人使用的询问文本（本任务未发送）：请确认本项目以内部量化研究、行情留存及模拟为目的，是否可免费通过 PolyBolt 获取 BTC/ETH/SOL/XRP 的 Chainlink USD 60s 结算 TWAP；申请人身份、账户和地域要求是什么；key 有效期、四币授权、并发/历史限制、额外收费及留存/派生用途许可是什么；是否可访问与市场 opening/terminal price 一致的报告及其时间边界？若免费 key 不能直连，请提供直接 Data Streams 的四币 feed ID 和单项/打包完整报价，未经批准不要开通收费服务。

## 验证、风险与回滚

本任务仅公开 HTTP GET 和静态文档/机器契约检查；未启动应用、未接入 WS、未执行交易/链上调用、未读取账户或数据库、未申请/付费。原始 #12 证据不改动。TLS 初次 Python 抓取因本地信任链失败，记录在 attempt-python-tls.json；后用系统 curl 保持证书验证成功归档，没有关闭 TLS 校验。HTTP 200 文档和 schema 示例不构成实际订阅可用证明。

文档验收：范围/固定基线、带日期出处的两渠道成本矩阵、四币映射、资格/地域未知项、时戳/缺口和决策事项均已覆盖。离线核验结果见 [validation.json](evidence/issue-51/validation.json)。本次未运行 Go 测试：无运行代码或配置变更。独立审核与负责人审批未执行；Issue 保持 open，不自动解除依赖。风险主要为资格/许可未批、免费条件变化、目录未公开 TWAP ID 和结算边界未对账。回滚只需撤回本 PR 新增文档与证据；无运行状态需要恢复。

## 官方来源索引

每个本地原始文件的时间、原 URL 和哈希均在 manifest 中；下表为可点击的官方出处。HTML 的 .txt 是去除脚本和样式的可读派生视图，原文仍保留。

| 编号 | 官方来源 | 本地证据文件（evidence/issue-51/ 下） |
|---|---|---|
| P1 | [PolyBolt 接入、四币与限额](https://docs.polymarket.com/api-reference/live-data/overview) | polybolt-overview.md |
| P2 | [消息参考](https://docs.polymarket.com/api-reference/wss/polybolt)、[AsyncAPI](https://ws-live-v2.polymarket.com/asyncapi.json) | polybolt-channel.md、polybolt-asyncapi.json |
| P3 | [免费 key 申请](https://institutional.polymarket.com/request-chainlink-api-key) | polybolt-key-request.html / .txt |
| P4 | [地域限制](https://docs.polymarket.com/api-reference/geoblock) | polymarket-geoblock.md |
| P5 | [机构资格及数据许可](https://institutional.polymarket.com/) | polymarket-institutional.html / .txt |
| P6 | [CLOB API 凭证](https://docs.polymarket.com/getting-started/api) | polymarket-api.md |
| C1 | [注册、价格与账期](https://docs.chain.link/data-streams/sign-up) | chainlink-sign-up.md |
| C2 | [订阅计费](https://docs.chain.link/data-streams/billing) | chainlink-billing.md |
| C3 | [限额与公平使用](https://docs.chain.link/data-streams/rate-limits) | chainlink-limits.md |
| C4 | [TWAP 定义与加权](https://docs.chain.link/data-streams/concepts/twap-streams) | chainlink-twap.md |
| C5 | [WS 与权限](https://docs.chain.link/data-streams/reference/data-streams-api/interface-ws)、[HMAC 鉴权](https://docs.chain.link/data-streams/reference/data-streams-api/authentication) | chainlink-ws.md、chainlink-auth.md |
| C6 | [v2 TWAP schema](https://docs.chain.link/data-streams/reference/report-schema-v2) | chainlink-schema-v2.md |
| C7 | [公开/授权目录](https://docs.chain.link/data-streams/reference/data-streams-api/discovery-endpoint) | chainlink-discovery.md、chainlink-public-discovery.json |
| C8 | [报告时戳及缺口](https://docs.chain.link/data-streams/how-report-timestamps-work) | chainlink-timestamps.md |
| C9 | [公共 terms 页面（未取得服务专用条款）](https://chain.link/terms) | chainlink-terms.html / .txt |
