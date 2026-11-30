# #51 公开研究证据

研究报告：[TWAP_FEASIBILITY.md](../../TWAP_FEASIBILITY.md)。固定实现基线：`0752c404ea14e2cc633994f7cb37595a6dc19d26`。核查日期 2026-11-30（America/Guayaquil）；精确采集时间在各 manifest 的 requested_at_utc / completed_at_utc。

- `manifest.json`：15 个官方资料/公开契约的无鉴权 GET。
- `manifest-extra.json`：机构许可页、公开 Discovery、CLOB 凭证文档，共 3 个无鉴权 GET。
- 原始体按 file 字段归档；SHA-256、字节数、状态、URL、响应 Date 单独记录。没有保存 Cookie、鉴权头或本机凭证；TLS 保持验证。网页表单仅下载 HTML，未提交。
- `attempt-python-tls.json`：最初 Python 抓取全部在 TLS 握手失败，没有得到 HTTP 状态或响应体。随后改用系统 curl 的可信证书配置。不是 401/403/429，也不计作服务端拒绝。
- 三个 HTML 的同名 `.txt` 为去除 script/style/svg 后的可读文本，不代替原始文件哈希。
- Web 工具额外访问四个 data.chain.link TWAP 目录均报告 403；只作访问失败记录（无可归档响应体），没有重试目录或绕过；不要与 #12 的 429 混为同次请求。
- `chainlink-public-discovery.json` 是公开元数据，不是价格报告；8 个结果均为 CexPrice/V3，不含已确认 TWAP ID。
- `polybolt-asyncapi.json`、消息样例和其他文档中的示例值均为官方文档内容，不能算本项目实测行情。

离线复核（仅 Python 标准库，不联网、不修改文件）：

```sh
python3 docs/engineering/evidence/issue-51/verify.py
git diff --check HEAD -- . ":(exclude)docs/engineering/evidence/issue-51/chainlink-terms.html"
```

`validation.json` 为固定期望与执行结果，验证原文完整性、报告本地链接、四币支持及 TWAP schema；不验证账户资格、数据许可、到账、延迟、费用或实际订阅。报告与证据均待独立审核；没有为本研究运行应用或 Go 测试。

原始 chainlink-terms.html 自带空白格式问题；为保留响应体与哈希一致性，空白检查仅排除此文件。所有自编文档和其他证据仍执行检查。
