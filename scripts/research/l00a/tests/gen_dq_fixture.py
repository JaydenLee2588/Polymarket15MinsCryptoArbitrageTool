"""生成 DQ 合成 fixture（纯构造，无真实行情）。已知缺陷：
- 秒 100..109 缺口（10 秒，不可回填）
- 秒 50/51 文件行序互换（1 行乱序）
- 秒 200 处进程重启：快照重发 150..199（50 行重复 payload_ts，recv 更晚，is_snapshot=1）
- 秒 250..279 断线，重连快照回填（30 行 is_snapshot=1，是这些秒的唯一来源）
- 秒 10 的 dup 标志故意写错（1 行标志不一致）
"""
import csv, json, os
D0 = 1893456000000  # 2030-01-01T00:00:00Z
HERE = os.path.dirname(os.path.abspath(__file__))
val = lambda k: round(100 + (k // 2) * 0.01, 2)
rows = []
def add(k, recv_off, snap):
    rows.append([D0 + k*1000 + recv_off, D0 + k*1000, 0, "price.crypto.twap", "aaa", D0 + k*1000, repr(val(k)), 60, "chainlink", snap, 0])
for k in range(0, 200):
    if 100 <= k < 110: continue
    add(k, 400, 0)
for k in range(150, 200): add(k, 60_000, 1)          # 重启快照重叠
for k in range(200, 250): add(k, 400, 0)
for k in range(250, 280): add(k, (281-k)*1000, 1)    # 重连快照回填
for k in range(280, 300): add(k, 400, 0)
i50 = next(i for i, r in enumerate(rows) if r[5] == D0 + 50_000)
rows[i50], rows[i50+1] = rows[i50+1], rows[i50]
prev = None
for i, r in enumerate(rows):
    r[2] = i + 1
    r[10] = 1 if (prev is not None and float(r[6]) == prev) else 0
    prev = float(r[6])
    if r[5] == D0 + 10_000: r[10] = 1 - r[10]
with open(os.path.join(HERE, "fixtures", "dq_fixture.csv"), "w", newline="") as f:
    w = csv.writer(f); w.writerow(["recv_ms","env_ts_ms","seq","channel","symbol","payload_ts_ms","value","window_seconds","source","is_snapshot","dup"]); w.writerows(rows)
json.dump({"rows": 340, "uniq": 290, "expected": 300, "gap_lengths": [10], "out_of_order": 1,
           "dup_ts_rows": 50, "backfill_lengths": [30], "dup_flag_mismatch": 1},
          open(os.path.join(HERE, "fixtures", "dq_fixture_expected.json"), "w"), indent=2)
