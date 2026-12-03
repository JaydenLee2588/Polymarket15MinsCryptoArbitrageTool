"""L-00a 阶段 A1：数据质量清单（只做数据质量，不计算任何 σ / R² / 预测力相关量）。

用法（仓库根目录）：
  python3 scripts/research/l00a/dq.py \
      --protocol docs/research/L00A_PROTOCOL.md \
      --data-dir data/polybolt \
      --open-copy <进行中文件的只读一致性副本路径> \
      --out reports/research/l00a/data_quality_<YYYYMMDD>.md \
      --manifest-out reports/research/l00a/manifest_<YYYYMMDD>.json

只读 data/；输出只含汇总数字，不含逐行行情。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DAY_MS, build_manifest, clean_series, git_sha, load_params,  # noqa: E402
                    ms_to_day, ms_to_iso, quantile, read_ticks)


def fmt(x, nd=3):
    if x is None:
        return "缺失"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


_DAY_CACHE: dict = {}
LATE_THR_MS = 5000  # 运行时由 main() 用协议 grid.stale_tolerance_s 覆盖


def fday(ms: int) -> str:
    k = ms // DAY_MS
    d = _DAY_CACHE.get(k)
    if d is None:
        d = _DAY_CACHE[k] = ms_to_day(k * DAY_MS)
    return d


def day_start(ms: int) -> int:
    return ms - ms % DAY_MS


def analyze(series: dict, symbols, channels):
    """返回逐 (channel, symbol, day) 的统计 dict 与按 channel 的 seq 统计。"""
    res = {}
    seq_by_ch_day = defaultdict(set)
    seq_dec = defaultdict(int)
    for ch in channels:
        last_seq_in_file_order = None
        for sym in symbols:
            s = series.get((ch, sym))
            if s is None:
                continue
            for i in range(len(s.seq)):
                seq_by_ch_day[(ch, fday(s.recv[i]))].add(s.seq[i])
        _ = last_seq_in_file_order

    for ch in channels:
        for sym in symbols:
            s = series.get((ch, sym))
            if s is None:
                continue
            n = len(s.ts)
            # —— 文件顺序上的乱序 / 重复帧 / dup 标志复核 ——
            seen = set()
            run_max = -1
            per_day = defaultdict(lambda: defaultdict(int))
            prev_val = None
            for i in range(n):
                t = s.ts[i]
                d = fday(t)
                pd = per_day[d]
                pd["_digits"] = pd.get("_digits") or []
                pd["_digits"].append(s.vstr_digits[i])
                pd["rows"] += 1
                pd["dup_flag"] += s.dup[i]
                pd["snap_rows"] += s.snap[i]
                if t % 1000 != 0:
                    pd["non_whole_second"] += 1
                if t in seen:
                    pd["dup_ts_rows"] += 1
                elif t < run_max:
                    pd["out_of_order_rows"] += 1
                seen.add(t)
                run_max = max(run_max, t)
                recomputed = 1 if (prev_val is not None and s.value[i] == prev_val) else 0
                if recomputed != s.dup[i]:
                    pd["dup_flag_mismatch"] += 1
                prev_val = s.value[i]
                if not s.snap[i] and s.env_ts[i] != t:
                    pd["env_ts_ne_payload_ts_live"] += 1
                if s.value[i] <= 0:
                    pd["nonpositive_value"] += 1
            del seen

            c = clean_series(s)
            first_ts, last_ts = c.ts[0], c.ts[-1]
            # 按日切分 clean 序列
            by_day = defaultdict(list)
            for j, t in enumerate(c.ts):
                by_day[fday(t)].append(j)
            for d, js in sorted(by_day.items()):
                d0 = day_start(c.ts[js[0]])
                lo = max(d0, first_ts)
                hi = min(d0 + DAY_MS, last_ts + 1000)
                expected = (hi - lo) // 1000
                tss = [c.ts[j] for j in js]
                uniq = len(tss)
                # 缺口：期望范围 [lo, hi) 内缺失的整秒连续段
                gaps = []
                prev = lo - 1000
                for t in tss + [hi]:
                    if t - prev > 1000:
                        gaps.append((prev + 1000, t - 1000, (t - prev) // 1000 - 1))
                    prev = t
                # 行间隔（去重后）
                row_iv = sorted((tss[k] - tss[k - 1]) / 1000 for k in range(1, len(tss)))
                # 值变化间隔与逐小时不同值到达率（去重后序列）
                chg_ts = []
                hourly = defaultdict(lambda: [0, 0])
                for k, j in enumerate(js):
                    h = c.ts[j] // 3_600_000
                    hourly[h][1] += 1
                    if j > 0 and c.value[j] != c.value[j - 1] and c.ts[j] - c.ts[j - 1] == 1000:
                        hourly[h][0] += 1
                        chg_ts.append(c.ts[j])
                    elif j > 0 and c.value[j] != c.value[j - 1]:
                        chg_ts.append(c.ts[j])
                chg_iv = sorted((chg_ts[k] - chg_ts[k - 1]) / 1000 for k in range(1, len(chg_ts)))
                hr_rates = sorted(a / b for a, b in hourly.values() if b >= 3000)
                # 接收延迟（实时行）
                lat = sorted((c.recv[j] - c.ts[j]) / 1000 for j in js if not c.snap[j])
                # 快照回填区间：去重后序列中 is_snapshot=1 的连续段
                bf = []
                k = 0
                while k < len(js):
                    if c.snap[js[k]]:
                        a = k
                        while k + 1 < len(js) and c.snap[js[k + 1]] and c.ts[js[k + 1]] - c.ts[js[k]] == 1000:
                            k += 1
                        bf.append((c.ts[js[a]], c.ts[js[k]], k - a + 1))
                    k += 1
                # 迟到段：实时行接收延迟 > 陈旧容差（协议 grid.stale_tolerance_s）的连续秒段
                thr = LATE_THR_MS
                late = []
                k = 0
                while k < len(js):
                    j = js[k]
                    if not c.snap[j] and c.recv[j] - c.ts[j] > thr:
                        a, mx = k, c.recv[j] - c.ts[j]
                        while (k + 1 < len(js) and not c.snap[js[k + 1]]
                               and c.recv[js[k + 1]] - c.ts[js[k + 1]] > thr):
                            k += 1
                            mx = max(mx, c.recv[js[k]] - c.ts[js[k]])
                        late.append((c.ts[js[a]], c.ts[js[k]], k - a + 1, mx / 1000))
                    k += 1
                pd = per_day[d]
                digits = sorted(pd.get("_digits") or [])
                res[(ch, sym, d)] = {
                    "rows": pd["rows"], "uniq": uniq, "expected": expected,
                    "range": (lo, hi - 1000),
                    "coverage": uniq / expected if expected else None,
                    "gaps": gaps,
                    "out_of_order": pd["out_of_order_rows"], "dup_ts_rows": pd["dup_ts_rows"],
                    "non_whole_second": pd["non_whole_second"],
                    "dup_ratio": pd["dup_flag"] / pd["rows"],
                    "dup_flag_mismatch": pd["dup_flag_mismatch"],
                    "distinct_rate": 1 - pd["dup_flag"] / pd["rows"],
                    "hr_rates": hr_rates,
                    "row_iv": row_iv, "chg_iv": chg_iv, "lat": lat,
                    "snap_rows": pd["snap_rows"], "snap_share": pd["snap_rows"] / pd["rows"],
                    "backfill": bf,
                    "late": late,
                    "env_ne": pd["env_ts_ne_payload_ts_live"],
                    "nonpos": pd["nonpositive_value"],
                    "digits_max": digits[-1] if digits else None,
                    "digits_p50": quantile(digits, 0.5) if digits else None,
                    "win_values": sorted(set(s.win)),
                    "sources": dict(s.source),
                    "empty_fields": dict(s.empty_fields), "bad_rows": s.bad_rows,
                }
    # seq 连续性：按频道（跨币种共享计数器）× 接收日
    seq_stats = {}
    for (ch, d), ss in sorted(seq_by_ch_day.items()):
        v = sorted(ss)
        holes = sum(v[k] - v[k - 1] - 1 for k in range(1, len(v)) if v[k] - v[k - 1] > 1)
        hole_runs = sum(1 for k in range(1, len(v)) if v[k] - v[k - 1] > 1)
        seq_stats[(ch, d)] = {"min": v[0], "max": v[-1], "distinct": len(v),
                              "missing": holes, "missing_runs": hole_runs}
    # 文件顺序上的 seq 回退（按频道）
    for ch in channels:
        merged = []
        for sym in symbols:
            s = series.get((ch, sym))
            if s:
                merged.extend(zip(s.recv, s.seq))
        merged.sort()
        dec = sum(1 for k in range(1, len(merged)) if merged[k][1] < merged[k - 1][1] - 1000)
        seq_dec[ch] = dec
    return res, seq_stats, seq_dec


def render(p, res, seq_stats, seq_dec, manifest, args, code_sha):
    L = []
    w = L.append
    w("# L-00a 数据质量报告（阶段 A1）")
    w("")
    w(f"- 生成时间（UTC）：由脚本运行时决定，见文末复现命令；数据截止见下方 manifest")
    w(f"- 代码 SHA：`{code_sha}`")
    w(f"- 协议文件：`{os.path.relpath(p['_protocol_path'])}` sha256 `{p['_protocol_sha256']}`"
      "（本报告只用到协议的 dq 段参数：币种、频道、文件列表）")
    w("- 范围：**仅数据质量**。本报告不计算、不包含任何 σ、R²、收益分布或预测力相关量。")
    w("- 原始行情未入库（`data/` 被 .gitignore 排除）；本文件只含汇总统计。")
    w("")
    w("## 0. 数据清单与哈希")
    w("")
    w("| 文件 | 状态 | 字节 | sha256 |")
    w("|---|---|---:|---|")
    for f in manifest["files"]:
        if f["state"] == "closed":
            w(f"| {f['file']} | 已关闭 | {f['bytes']} | `{f['sha256']}` |")
        else:
            w(f"| {f['file']} | 进行中：一致性副本，取完整行前缀 | {f['bytes_prefix']}（前缀） | `{f['sha256_prefix']}`（前缀） |")
    w("")
    w("进行中文件的复核方法：待该文件关闭后执行 "
      "`head -c <前缀字节> data/polybolt/<文件> | shasum -a 256`，应与上表一致（采集器只追加写）。")
    w("")
    w("## 1. 口径声明（必读）")
    w("")
    w("1. **日归属按 payload_ts_ms（服务端行情时间）的 UTC 日**，不是文件名日期。文件按接收时刻"
      "（`recv_ms`）的 UTC 日滚动，因此每日 23:59:59 的行常落在次日文件；本报告合并读取全部文件后再按 payload_ts 归日。")
    w("2. **覆盖率 = 唯一 payload 秒数 / 期望秒数**。期望范围 = 当日 ∩ [该序列首个 payload_ts, 末个 payload_ts]。"
      "首日（11-30）与进行中日（12-03）是部分日，期望范围相应缩短，**覆盖率 100% 不代表全天**。")
    w("3. **覆盖 100% ≠ 连续在线。** 每次（重新）订阅，服务端推送约 117–119 秒的逐秒历史快照（`is_snapshot=1`）。"
      "短于该长度的断线会被快照自动回填、不产生缺口；更长的断线会留下不可回填缺口。第 6 节列出全部回填区间，"
      "据此可以看出哪些秒是事后回填的，而不是实时到达的。")
    w("4. **`dup` 字段语义（以采集器源码为准）**：`scripts/poc/polyboltrecorder/main.go` 中 `dup=1` 表示"
      "「该行 value 与同一 (频道,币种) 上一条**已写入**行的 value 相同」，即**相同值**，不是重复帧。"
      "采集器在写盘前按 `payload_ts <= 上一条已写 payload_ts` 丢弃帧，因此同一进程内重复帧与乱序帧"
      "**在写盘前已被丢弃、CSV 中不可见**；被丢弃的数量未落盘，属于**缺失**。CSV 中仍可能出现的重复 payload_ts "
      "只来自**进程重启**（采集器内存状态清零后，快照与已写数据重叠）——本报告第 2 节「重复 ts 行」即此类。")
    w("5. **去重后的序列不是等间隔序列。** 相同值（dup=1）是真实观测（该秒 TWAP 未变），不得删除；"
      "删除后得到的「不同值序列」时间间隔不等（见第 4 节变化间隔分位）。")
    w("6. **精度局限**：采集器源码优先写入 `full_accuracy_value` 字符串，缺失时才退化为浮点 `value`；"
      "CSV 只有一列 `value`，**无法从 CSV 区分某行来自哪一路**。第 7 节报告 value 字符串的有效数字位数："
      "若最大不超过 17 位且与 float64 `repr` 一致，则精度上限即 IEEE-754 双精度（约 15–17 位有效数字）。"
      "对 15 分钟对数收益与 1 秒级差分，双精度的相对舍入误差约 1e-16，远小于价格最小变动；但**不保证"
      "与结算方使用的十进制精确值逐位一致**，涉及结算价逐位复现的计算须另行取得 full_accuracy_value。")
    w("7. **seq 是按频道（跨币种共享）的信封计数器**，一个快照信封含多行、共享同一 seq。"
      "采集器丢弃整帧（重复/过旧）时 seq 会出现空洞而数据并未丢失，故 seq 空洞**只能作为上界参考**，不等于丢包数。")
    w("8. 断线/重启事件来自 `*_events.log` 与 `stdout.log`（凭证与钱包字段已脱敏后查阅）："
      "全程只有一次进程重启——2026-11-30 09:14:29Z 收到停止信号退出、09:15:48Z 重新启动（中断 79 秒，"
      "属人为停止而非网络断线）；此后至数据截止无「会话结束/重连」事件。")
    w("")

    syms, chs = p["dq"]["symbols"], p["dq"]["channels"]
    days = sorted({k[2] for k in res})
    w("## 2. 汇总：币 × 频道 × 日")
    w("")
    w("| 日(UTC) | 频道 | 币 | 原始行 | 唯一秒 | 期望秒 | 覆盖率 | 缺口段 | 缺口总秒 | 乱序行 | 重复ts行(值冲突) | 非整秒 | dup=1 比例 | 不同值到达率 | snapshot 行占比 |")
    w("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                if not r:
                    w(f"| {d} | {ch} | {sym} | 缺失 | | | | | | | | | | | |")
                    continue
                conf = r.get("dup_conf", "")
                w(f"| {d} | {ch} | {sym} | {r['rows']} | {r['uniq']} | {r['expected']} | "
                  f"{100*r['coverage']:.3f}% | {len(r['gaps'])} | {sum(g[2] for g in r['gaps'])} | "
                  f"{r['out_of_order']} | {r['dup_ts_rows']}{conf} | {r['non_whole_second']} | "
                  f"{100*r['dup_ratio']:.2f}% | {100*r['distinct_rate']:.2f}% | {100*r['snap_share']:.3f}% |")
    w("")
    w("期望范围（payload_ts，闭区间）：")
    w("")
    w("| 日 | 频道 | 币 | 起 | 止 |")
    w("|---|---|---|---|---|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                if r:
                    w(f"| {d} | {ch} | {sym} | {ms_to_iso(r['range'][0])} | {ms_to_iso(r['range'][1])} |")
    w("")
    w("## 3. 缺口清单")
    w("")
    any_gap = False
    w("| 日 | 频道 | 币 | 缺口起(UTC) | 缺口止(UTC) | 时长(秒) |")
    w("|---|---|---|---|---|---:|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                for g in (r["gaps"] if r else []):
                    any_gap = True
                    w(f"| {d} | {ch} | {sym} | {ms_to_iso(g[0])} | {ms_to_iso(g[1])} | {g[2]} |")
    if not any_gap:
        w("| — | — | — | 无 | 无 | 0 |")
    w("")
    w("## 4. 更新间隔与接收延迟（秒）")
    w("")
    w("「行间隔」= 去重后相邻 payload_ts 之差；「变化间隔」= 相邻两次**值发生变化**的 payload_ts 之差"
      "（即不同值到达间隔）；「接收延迟」= recv_ms − payload_ts，仅实时行（is_snapshot=0）。"
      "recv_ms 为本机时钟，payload_ts 为服务端时钟，延迟中含两钟偏差，负值表示本机时钟慢于服务端。")
    w("")
    w("| 日 | 频道 | 币 | 行间隔 P50/P90/P99/max | 变化间隔 P50/P90/P99/max | 接收延迟 min/P50/P90/P99/max |")
    w("|---|---|---|---|---|---|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                if not r:
                    continue
                q = lambda a: "/".join(fmt(quantile(a, x), 1) for x in (0.5, 0.9, 0.99)) + "/" + (fmt(a[-1], 1) if a else "缺失")  # noqa: E731
                lat = r["lat"]
                lq = (fmt(lat[0], 3) + "/" + "/".join(fmt(quantile(lat, x), 3) for x in (0.5, 0.9, 0.99))
                      + "/" + fmt(lat[-1], 3)) if lat else "缺失"
                w(f"| {d} | {ch} | {sym} | {q(r['row_iv'])} | {q(r['chg_iv'])} | {lq} |")
    w("")
    w("## 5. 不同值到达率的逐小时分布")
    w("")
    w("按 payload_ts 的 UTC 小时计算「相邻秒值发生变化的比例」（去重序列；仅统计样本 ≥3000 秒的小时）。"
      "列出该日各小时比例的 min / P10 / P50 / P90 / max。")
    w("")
    w("| 日 | 频道 | 币 | 小时数 | min | P10 | P50 | P90 | max |")
    w("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                if not r:
                    continue
                h = r["hr_rates"]
                if not h:
                    w(f"| {d} | {ch} | {sym} | 0 | 缺失 | 缺失 | 缺失 | 缺失 | 缺失 |")
                    continue
                w(f"| {d} | {ch} | {sym} | {len(h)} | {100*h[0]:.1f}% | {100*quantile(h,.1):.1f}% | "
                  f"{100*quantile(h,.5):.1f}% | {100*quantile(h,.9):.1f}% | {100*h[-1]:.1f}% |")
    w("")
    w("## 6. is_snapshot 回填区间")
    w("")
    w("去重后序列中由快照提供的连续秒段（同一秒若实时行更早到达，则保留实时行，不计入此处）。")
    w("")
    w("| 日 | 频道 | 币 | 回填起(UTC) | 回填止(UTC) | 秒数 |")
    w("|---|---|---|---|---|---:|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                for b in (r["backfill"] if r else []):
                    w(f"| {d} | {ch} | {sym} | {ms_to_iso(b[0])} | {ms_to_iso(b[1])} | {b[2]} |")
    w("")
    w("## 6b. 迟到段（实时行接收延迟 > 陈旧容差 τ）")
    w("")
    w(f"τ = {p['grid']['stale_tolerance_s']} 秒（协议 grid.stale_tolerance_s）。这些秒的数据**没有缺口**（覆盖率不受影响），"
      "但在实时环境中晚于 τ 到达：若决策时刻 T 落在段内，按严格因果规则（recv_ms ≤ T）该时刻附近的网格点会缺报。"
      "同一时段若四个币同时出现，指向本机或连接层面的停顿（如系统休眠、网络卡顿），而非单一行情源。")
    w("")
    w("| 日 | 频道 | 币 | 起(UTC, payload) | 止(UTC, payload) | 秒数 | 最大延迟(秒) |")
    w("|---|---|---|---|---|---:|---:|")
    anyl = False
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                for b in (r["late"] if r else []):
                    anyl = True
                    w(f"| {d} | {ch} | {sym} | {ms_to_iso(b[0])} | {ms_to_iso(b[1])} | {b[2]} | {b[3]:.3f} |")
    if not anyl:
        w("| — | — | — | 无 | 无 | 0 | — |")
    w("")
    w("## 7. 字段完整性与取值核查")
    w("")
    w("| 日 | 频道 | 币 | 空字段计数 | 解析失败行 | window_seconds 取值 | source 取值 | 实时行 env_ts≠payload_ts | value≤0 | value 有效数字 P50/max | dup 标志与重算不一致 |")
    w("|---|---|---|---|---:|---|---|---:|---:|---|---:|")
    for d in days:
        for ch in chs:
            for sym in syms:
                r = res.get((ch, sym, d))
                if not r:
                    continue
                ef = ", ".join(f"{k}:{v}" for k, v in r["empty_fields"].items()) or "0"
                w(f"| {d} | {ch} | {sym} | {ef} | {r['bad_rows']} | {r['win_values']} | "
                  f"{', '.join(r['sources'])} | {r['env_ne']} | {r['nonpos']} | "
                  f"{fmt(r['digits_p50'],0)}/{r['digits_max']} | {r['dup_flag_mismatch']} |")
    w("")
    w("注：空字段、解析失败行、source 取值按 (频道,币) 全期统计，在各日行重复显示。"
      "「dup 标志与重算不一致」= 按文件顺序重算「与上一行值相同」与 CSV 中 dup 列不一致的行数；"
      "预期只在进程重启后第一行出现（采集器内存状态清零）。")
    w("")
    w("## 8. seq 连续性（按频道，跨币种共享计数器；按接收日）")
    w("")
    w("| 接收日 | 频道 | min | max | 不同 seq 数 | 空洞总数 | 空洞段数 |")
    w("|---|---|---:|---:|---:|---:|---:|")
    for (ch, d), v in sorted(seq_stats.items(), key=lambda x: (x[0][1], x[0][0])):
        w(f"| {d} | {ch} | {v['min']} | {v['max']} | {v['distinct']} | {v['missing']} | {v['missing_runs']} |")
    w("")
    w("按接收时间排序后 seq 大幅回退（>1000，视为计数器重置，通常对应重连/重启）的次数："
      + "；".join(f"{ch} = {seq_dec[ch]}" for ch in chs))
    w("")
    w("## 9. 每币每日样本量（twap 频道，去重后唯一秒）")
    w("")
    w("| 币 | " + " | ".join(days) + " |")
    w("|---|" + "---:|" * len(days))
    tw = p["dq"]["primary_channel"]
    for sym in syms:
        w(f"| {sym} | " + " | ".join(str(res[(tw, sym, d)]["uniq"]) if (tw, sym, d) in res else "缺失"
                                    for d in days) + " |")
    w("")
    w("## 10. 复现命令")
    w("")
    w("```")
    w("cp data/polybolt/<进行中文件> <scratch>/open_copy.csv   # 只读一致性副本，不触碰采集器")
    w("python3 scripts/research/l00a/dq.py --protocol docs/research/L00A_PROTOCOL.md \\")
    w("    --data-dir data/polybolt --open-copy <scratch>/open_copy.csv \\")
    w(f"    --out {args.out} --manifest-out {args.manifest_out}")
    w("```")
    w("")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocol", required=True)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--open-copy", default=None, help="进行中日文件的只读拷贝（可选）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--manifest-out", required=True)
    args = ap.parse_args()

    p = load_params(args.protocol)
    dq = p["dq"]
    global LATE_THR_MS
    LATE_THR_MS = p["grid"]["stale_tolerance_s"] * 1000
    paths = [(os.path.join(args.data_dir, f"{d}_ticks.csv"), None) for d in dq["closed_files"]]
    if args.open_copy:
        paths.append((args.open_copy, None))
    series = read_ticks(paths, channels=set(dq["channels"]), symbols=set(dq["symbols"]))
    res, seq_stats, seq_dec = analyze(series, dq["symbols"], dq["channels"])
    # 值冲突附注
    for (ch, sym), s in series.items():
        c = clean_series(s)
        for k in res:
            if k[0] == ch and k[1] == sym and res[k]["dup_ts_rows"]:
                res[k]["dup_conf"] = f"（冲突 {c.n_dup_ts_conflict}）"
    manifest = build_manifest(args.data_dir, dq["closed_files"], dq.get("open_file"), args.open_copy)
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    code_sha = git_sha(repo)
    manifest["code_sha"] = code_sha
    manifest["protocol_sha256"] = p["_protocol_sha256"]
    manifest["payload_ts_range_utc"] = {
        f"{ch}/{sym}": [ms_to_iso(min(r['range'][0] for k, r in res.items() if k[:2] == (ch, sym))),
                        ms_to_iso(max(r['range'][1] for k, r in res.items() if k[:2] == (ch, sym)))]
        for (ch, sym) in sorted(series)}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(render(p, res, seq_stats, seq_dec, manifest, args, code_sha))
    with open(args.manifest_out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"wrote {args.out} and {args.manifest_out}")


if __name__ == "__main__":
    main()
