# Issue #12 只读证据与复核入口

主交付：[EXTERNAL_PREREQUISITES.md](../../EXTERNAL_PREREQUISITES.md)。

- `manifest.json`：每次有效采集的URL、客户端UTC时间、HTTP状态、选定响应头、原始下载体SHA-256、保留策略。原始文档的SHA并非摘录文件的SHA；存档文件校验用SHA256SUMS。四币目录429、Binance HTML202空体、误猜Gamma keyset schema路径404均保留失败元数据，未当成事实来源。后续Binance同一官方页面的`.md`版本200，仅用作文档阅读，不用于绕过任何服务鉴权/地域限制。
- `official-sources.md`：与14项核查相关的官方文档摘录、原始行号、固定官方SDK源。SDK commit `2a3f0b02b46de77afee2364881e0256eab4d75cb`，其package.json为legacy TS客户端1.3.1；只作静态证据，不是当前推荐新接入SDK。文档未提供不可变版本号，抓取时间/原始SHA用于追溯。
- `gamma-{btc,eth,sol,xrp}.json`：04:30–04:45 UTC窗口的精确市场响应；`gamma-sol-by-id.json`按ID交叉核对。仅公开市场元数据，无账户凭证。
- `book-{btc,eth,sol,xrp}.json`：相同资产公开盘口；**读取晚于窗口结束，不作可成交证明**。
- `data-legacy-trades.json` / `data-v2-trades.json`：不保存交易者记录，只保留顶层结构信息；410/200及header以manifest为准。这里的body hash标识脱敏后的结构，不是原始交易明细。没有钱包级positions探测。
- `data-v2-openapi.json`：官方公开schema原文，供B-06复核，不含真实用户记录。
- `issue-original.md`：连接器读取Issue原文的验收和范围快照。
- `self-check.json`：离线验证结果；`SHA256SUMS`：提交证据的文件完整性清单。

采集方法：系统curl保持正常TLS验证，仅HTTPS GET官方文档、GitHub公开源码、Gamma、CLOB book和Data公共trade路由；最多6并发，一次探测每URL。Python默认CA失败后改系统curl，未关闭证书校验。没有运行应用、安装SDK、使用私钥/真实交易凭证、注册账号、付费或提交WS鉴权。目录429后未重试。没有额外subagent。

复查可在仓库根运行（离线）：

```sh
cd docs/engineering/evidence/issue-12
shasum -a 256 -c SHA256SUMS
```

再次联网核查时不要覆盖这些快照，使用新目录/时间；优先查官方迁移指南而非沿用slug、地址、字段或费率。记录缓存Date与请求时间。实际订阅和资金操作不在本Issue授权内。
