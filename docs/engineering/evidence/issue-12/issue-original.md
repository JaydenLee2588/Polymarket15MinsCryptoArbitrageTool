# Issue #12 原始验收快照

来源：https://github.com/JaydenLee2588/Polymarket15MinsCryptoArbitrageTool/issues/12

连接器读取于2026-11-30 04:43 UTC所在实施时段；原始updated_at=2026-11-30T04:29:59Z；state=open；评论0。标题：[W0][P-02] 外部前提核对表。来源任务blob d436695db46b02d3e9c9969cc89ba9fe380129af；审计基线3b758f0；任务P-02，Wave0，阻塞B-00/B-06。

原文改法：从官方文档与changelog建立现状表，列明当前CLOB协议版本与合约地址、订单结构与签名域版本、抵押物、费用模型、市场发现接口、Data API版本、TWAP流订阅方式。

原文验收：**一份带官方出处的现状表。此项完成前不得编写任何下单层代码。**

原文已知实测假设：15m返回clobTokenIds、无positionIds、version:v1，仍在CTF账本，目标CLOB V2而非Protocol V2；但须按市场检测协议。此条是本次待核验输入，不当作已验证事实。

原文约束：固定基线、单变量实验、功能与性能回归、独立PR、脱敏证据，按原文验收PASS/FAIL/PARTIAL；外部前提按P-03核验。负责人在本次任务消息已明确授权技术调研、文档、commit、push和Draft PR，仍禁止真实资金/订单/凭证/付费/绕过限制。

本文件为结构化摘记，非GitHub完整原始响应；完整Issue以链接为准。
