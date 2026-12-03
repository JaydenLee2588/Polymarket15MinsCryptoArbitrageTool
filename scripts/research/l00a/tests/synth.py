"""合成行情生成器（不含任何真实行情）。

生成与采集器同格式的 tick CSV：现价对数随机游走 → 60 秒尾部均值作为 TWAP。
σ 路径由调用方给定，因此预测力的「正确答案」已知。
"""
from __future__ import annotations

import csv
import math
import random

HEADER = ["recv_ms", "env_ts_ms", "seq", "channel", "symbol",
          "payload_ts_ms", "value", "window_seconds", "source", "is_snapshot", "dup"]
CH = "price.crypto.twap"


def twap_path(n_sec: int, sigma_fn, seed: int, p0: float = 100.0, hold_prob: float = 0.25):
    """返回长度 n_sec 的 TWAP 序列。sigma_fn(k) 给出第 k 秒的每秒 σ。
    hold_prob：以该概率该秒 TWAP 不更新（模拟真实数据中的「相同值」）。"""
    rng = random.Random(seed)
    lp = math.log(p0)
    spot = []
    for k in range(n_sec + 60):
        lp += sigma_fn(k - 60) * rng.gauss(0, 1)
        spot.append(math.exp(lp))
    out, run, last = [], sum(spot[:60]), None
    for k in range(n_sec):
        run += spot[k + 60] - spot[k]
        v = run / 60
        if last is not None and rng.random() < hold_prob:
            v = last
        out.append(v)
        last = v
    return out


def write_csv(path: str, start_ms: int, paths: dict, latency_ms: int = 400, rows_override=None):
    """paths: {symbol: [twap values per second]}。逐秒、逐币交错写出。"""
    rows = []
    seq = 0
    last = {}
    n = max(len(v) for v in paths.values())
    for k in range(n):
        ts = start_ms + k * 1000
        for sym, vals in paths.items():
            if k >= len(vals) or vals[k] is None:
                continue
            v = vals[k]
            dup = 1 if last.get(sym) == v else 0
            last[sym] = v
            seq += 1
            rows.append([ts + latency_ms, ts, seq, CH, sym, ts, repr(v) if isinstance(v, float) else v,
                         60, "chainlink", 0, dup])
    if rows_override:
        rows = rows_override(rows)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)
    return rows
