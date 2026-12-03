"""L-00a 研究管线：因果网格、σ 特征、15m 实现波动标签、时序拆分、模型、指标、bootstrap、判定。

所有研究参数来自协议文档 docs/research/L00A_PROTOCOL.md 的 l00a-params 代码块
（经 common.load_params 读取）；本文件不含研究参数魔数。

对真实数据运行 `evaluate` 需同时满足：
  (1) 协议 status == "FROZEN"；(2) --approve-sha 等于协议文件 sha256；
  (3) manifest 中每个文件的哈希与磁盘一致。
否则拒绝运行——这是「先冻结协议再看结果」的程序化护栏。
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import os
import random
import sys
from dataclasses import dataclass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (Clean, clean_series, git_sha, iso_to_ms, load_params,  # noqa: E402
                    ms_to_day, ms_to_iso, quantile, read_ticks, sha256_file)


class ProtocolError(RuntimeError):
    """协议护栏触发（未冻结 / 哈希不符 / 数据不符）。"""


class LeakageError(RuntimeError):
    """检测到时间泄漏或训练/测试边界污染。"""


class Blocked(RuntimeError):
    """数据或指标不可计算，判定为 BLOCKED（不是 PASS/FAIL）。"""


# ───────────────────────── 因果网格 ─────────────────────────

def value_at(c: Clean, g: int, stale_ms: int, as_of: int | None) -> float | None:
    """网格点 g 的取值：payload_ts ∈ [g − stale_ms, g] 中最晚的一行；
    若给定 as_of（决策时刻），还要求该行 recv_ms ≤ as_of（实际已到达）。
    找不到则返回 None（缺报）。不插值，不向未来取值。"""
    i = bisect.bisect_right(c.ts, g) - 1
    while i >= 0 and c.ts[i] >= g - stale_ms:
        if as_of is None or c.recv[i] <= as_of:
            return c.value[i]
        i -= 1
    return None


def grid_returns(c: Clean, start: int, end: int, step: int, stale_ms: int, as_of: int | None):
    """网格 start, start+step, ..., end 上的对数收益。
    只在相邻两点都有值时计算收益；任一端缺失则该收益缺失（跨缺口禁止连接）。
    返回 (收益列表, 期望收益个数, 网格点缺失个数)。"""
    pts = list(range(start, end + 1, step))
    vals = [value_at(c, g, stale_ms, as_of) for g in pts]
    rets = []
    for a, b in zip(vals[:-1], vals[1:]):
        if a is not None and b is not None and a > 0 and b > 0:
            rets.append(math.log(b / a))
    return rets, len(pts) - 1, sum(v is None for v in vals)


# ───────────────────────── 特征与标签 ─────────────────────────

def sigma_feature(c: Clean, T: int, horizon_s: int, p: dict) -> float | None:
    """主 σ 估计（协议 §4）：决策时刻 T 的每秒波动率 σ̂_s(H)，再换算为 15m 尺度 v_H。

    σ̂_s(H) = sqrt( Σ r_k² / (n_valid · Δ) )，r_k 为 [T−H, T] 上 Δ 秒网格的对数收益，
    网格取值只用 payload_ts ≤ 网格点 且 recv_ms ≤ T 的行（严格因果）。
    v_H = σ̂_s(H) · sqrt(W)，W = 窗口秒数。有效收益占比 < min_valid_return_frac 时返回 None。
    """
    g = p["grid"]
    step = g["primary_step_s"] * 1000
    rets, n_exp, _ = grid_returns(c, T - horizon_s * 1000, T, step, g["stale_tolerance_s"] * 1000, as_of=T)
    if n_exp == 0 or len(rets) < p["features"]["min_valid_return_frac"] * n_exp:
        return None
    sig_s = math.sqrt(sum(r * r for r in rets) / (len(rets) * g["primary_step_s"]))
    return sig_s * math.sqrt(p["window"]["length_s"])


def labels(c: Clean, T: int, p: dict) -> dict:
    """窗口 [T, T+W] 的标签（事后真值，按 payload_ts，不受 recv 约束）。
    主标签 rv：Δ 秒网格对数收益平方和的平方根，要求全部网格点有值。
    次要标签 rv_1s、abs_end 见协议 §6.3（不参与判定）。"""
    g = p["grid"]
    W = p["window"]["length_s"] * 1000
    stale = g["stale_tolerance_s"] * 1000
    out = {"rv": None, "rv_1s": None, "abs_end": None}
    rets, n_exp, miss = grid_returns(c, T, T + W, g["primary_step_s"] * 1000, stale, None)
    if miss == 0 and len(rets) == n_exp:
        out["rv"] = math.sqrt(sum(r * r for r in rets))
        out["abs_end"] = abs(sum(rets))  # = |ln A(T+W)/A(T)|，与 rv 不同，见协议 §6.2
    rets1, n1, miss1 = grid_returns(c, T, T + W, g["secondary_step_s"] * 1000, stale, None)
    if miss1 == 0 and len(rets1) == n1:
        out["rv_1s"] = math.sqrt(sum(r * r for r in rets1))
    return out


# ───────────────────────── 拆分 ─────────────────────────

def active_splits(p: dict, eval_split: str) -> list[str]:
    """嵌套测试段约定（协议 §12.1）：只保留 train、validation 与本次评估段。"""
    keep = {"train", "validation", eval_split}
    return [s for s in p["splits"]["order"] if s in keep]


def split_of(T: int, p: dict, active: list[str]) -> str | None:
    """按窗口起点 T 归属拆分段；标签闭区间 [T, T+W] 触及或跨越所在段终点则清除（purge）。"""
    W = p["window"]["length_s"] * 1000
    for name in active:
        a, b = (iso_to_ms(x) for x in p["splits"][name])
        if a <= T < b:
            if T + W >= b:
                return None
            return name
    return None


@dataclass
class Row:
    sym: str
    T: int
    split: str
    y: float | None
    y1: float | None
    yabs: float | None
    v: dict  # horizon_s -> v_H or None


def build_dataset(series: dict, p: dict, eval_splits: list[str]) -> list[Row]:
    """eval_splits 只允许一个评估段（列表形式保留以便扩展）。"""
    if len(eval_splits) != 1:
        raise ValueError("一次只评估一个段")
    ch = p["data"]["channel"]
    W = p["window"]["length_s"] * 1000
    cutoff = max(iso_to_ms(p["splits"][s][1]) for s in eval_splits)
    first = min(iso_to_ms(p["splits"][s][0]) for s in p["splits"]["order"])
    active = active_splits(p, eval_splits[0])
    rows = []
    for sym in p["data"]["symbols"]:
        s = series.get((ch, sym))
        c = clean_series(s) if s is not None and len(s.ts) else Clean([], [], [], [], 0, 0)
        # 截断：不读取 cutoff 之后的任何行情（防止越界使用数据）
        k = bisect.bisect_left(c.ts, cutoff + 1)
        c = Clean(c.ts[:k], c.recv[:k], c.value[:k], c.snap[:k], c.n_dup_ts_rows, c.n_dup_ts_conflict)
        T = first
        while T + W <= cutoff:
            sp = split_of(T, p, active)
            if sp is not None and sp in eval_splits + ["train"]:
                lab = labels(c, T, p) if c.ts else {"rv": None, "rv_1s": None, "abs_end": None}
                feats = {h: (sigma_feature(c, T, h, p) if c.ts else None) for h in p["features"]["horizons_s"]}
                rows.append(Row(sym, T, sp, lab["rv"], lab["rv_1s"], lab["abs_end"], feats))
            T += W
    return rows


# ───────────────────────── 线性代数（小规模 OLS） ─────────────────────────

def solve(A, b):
    n = len(A)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-12:
            raise Blocked("OLS 设计矩阵奇异（常量特征或样本不足）")
        M[col], M[piv] = M[piv], M[col]
        for r in range(n):
            if r != col:
                f = M[r][col] / M[col][col]
                for k in range(col, n + 1):
                    M[r][k] -= f * M[col][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def ols(X, y):
    k = len(X[0])
    A = [[sum(x[i] * x[j] for x in X) for j in range(k)] for i in range(k)]
    b = [sum(x[i] * yy for x, yy in zip(X, y)) for i in range(k)]
    return solve(A, b)


# ───────────────────────── 模型 ─────────────────────────

def _design(r: Row, syms, horizons, log: bool):
    fe = [1.0 if r.sym == s else 0.0 for s in syms]
    xs = [r.v[h] for h in horizons]
    return fe + ([math.log(x) for x in xs] if log else xs)


def fit(rows: list[Row], p: dict, target: str = "y") -> dict:
    """主模型（协议 §7.1）：池化 log-HAR，币种固定效应 + 共享斜率，Duan smearing 回变换。
    只接受 split == 'train' 的行，且标签终点必须早于训练段终点——否则抛 LeakageError。"""
    syms, horizons = p["data"]["symbols"], p["features"]["horizons_s"]
    W = p["window"]["length_s"] * 1000
    train_end = iso_to_ms(p["splits"]["train"][1])
    X, Y, dropped = [], [], 0
    for r in rows:
        if r.split != "train":
            raise LeakageError(f"非训练段样本进入拟合：{r.sym} {ms_to_iso(r.T)} split={r.split}")
        if r.T + W >= train_end:
            raise LeakageError(f"训练样本标签越过训练段终点：{r.sym} {ms_to_iso(r.T)}")
        yv = getattr(r, target)
        if yv is None or any(r.v[h] is None for h in horizons):
            continue
        if yv <= 0 or any(r.v[h] <= 0 for h in horizons):
            dropped += 1
            continue
        X.append(_design(r, syms, horizons, True))
        Y.append(math.log(yv))
    present = {s for s in syms if any(x[i] for x in X for i in [syms.index(s)])}
    if len(present) < len(syms):
        raise Blocked(f"训练段缺少币种的有效样本：{sorted(set(syms) - present)}")
    if len(X) <= len(X[0]) if X else True:
        raise Blocked("训练样本不足以拟合主模型")
    beta = ols(X, Y)
    resid = [yy - sum(b * x for b, x in zip(beta, xx)) for xx, yy in zip(X, Y)]
    smear = sum(math.exp(e) for e in resid) / len(resid)
    # 训练期常数基线：每币训练期标签均值
    const = {}
    for s in syms:
        ys = [getattr(r, target) for r in rows if r.sym == s and getattr(r, target) is not None]
        const[s] = sum(ys) / len(ys)
    return {"beta": beta, "smear": smear, "n_train": len(X), "n_train_dropped_nonpositive": dropped,
            "const": const, "target": target}


def predict(model: dict, r: Row, p: dict) -> float | None:
    syms, horizons = p["data"]["symbols"], p["features"]["horizons_s"]
    if any(r.v[h] is None or r.v[h] <= 0 for h in horizons):
        return None
    x = _design(r, syms, horizons, True)
    return math.exp(sum(b * xx for b, xx in zip(model["beta"], x))) * model["smear"]


# ───────────────────────── 指标 ─────────────────────────

def r2_pooled(obs: list[tuple]) -> tuple[float, dict]:
    """obs: [(sym, y, yhat)]。R²_pool = 1 − ΣSSE_c / ΣSST_c，SST_c 以该币**测试期**均值为中心
    （去除币种间水平差异，避免池化 R² 虚高）。任一币 SST=0 → Blocked。"""
    by = {}
    for s, y, yh in obs:
        by.setdefault(s, []).append((y, yh))
    sse_t = sst_t = 0.0
    per = {}
    for s, v in by.items():
        ys = [a for a, _ in v]
        m = sum(ys) / len(ys)
        sst = sum((a - m) ** 2 for a in ys)
        sse = sum((a - b) ** 2 for a, b in v)
        if sst <= 0:
            raise Blocked(f"{s} 测试期标签方差为 0（常量目标），R² 无定义")
        per[s] = {"n": len(v), "r2": 1 - sse / sst, "mae": sum(abs(a - b) for a, b in v) / len(v),
                  "sse": sse, "sst": sst}
        sse_t += sse
        sst_t += sst
    return 1 - sse_t / sst_t, per


def skill(obs_model, obs_base) -> float:
    sse_m = sum((y - yh) ** 2 for _, y, yh in obs_model)
    sse_b = sum((y - yh) ** 2 for _, y, yh in obs_base)
    return 1 - sse_m / sse_b if sse_b > 0 else float("nan")


def block_bootstrap(times: list[int], by_time: dict, p: dict, stat_fn, block_len=None) -> list[float]:
    """循环块 bootstrap：在测试窗口的**时间索引**上重抽连续块；每个被抽中的时刻
    带入该时刻**全部币种**的观测（保留跨币同动与序列相关）。模型参数不重拟合。"""
    b = p["bootstrap"]
    L = block_len or b["block_len_windows"]
    rng = random.Random(b["seed"])
    n = len(times)
    out = []
    for _ in range(b["n_resamples"]):
        idx = []
        while len(idx) < n:
            st = rng.randrange(n)
            idx.extend((st + k) % n for k in range(L))
        idx = idx[:n]
        sample = [o for i in idx for o in by_time[times[i]]]
        try:
            out.append(stat_fn(sample))
        except Blocked:
            continue
    out.sort()
    return out


# ───────────────────────── 评估与判定 ─────────────────────────

def evaluate_rows(rows: list[Row], p: dict, eval_split: str, n_theoretical: int | None = None) -> dict:
    syms = p["data"]["symbols"]
    W = p["window"]["length_s"] * 1000
    model = fit([r for r in rows if r.split == "train"], p)
    ev = [r for r in rows if r.split == eval_split]
    # 评估集 = 标签、主模型、两个基线全部有效的窗口（三者同一集合）
    obs_m, obs_c, obs_p, used = [], [], [], []
    for r in ev:
        if r.y is None:
            continue
        yh = predict(model, r, p)
        pers = r.v[p["features"]["persistence_horizon_s"]]
        if yh is None or pers is None:
            continue
        obs_m.append((r.sym, r.y, yh))
        obs_c.append((r.sym, r.y, model["const"][r.sym]))
        obs_p.append((r.sym, r.y, pers))
        used.append(r)
    counts = {s: sum(1 for r in used if r.sym == s) for s in syms}
    missing = [s for s in syms if counts[s] == 0]
    if missing:
        raise Blocked(f"评估段以下币种无有效窗口：{missing}")
    r2, per = r2_pooled(obs_m)
    r2_const, _ = r2_pooled(obs_c)
    r2_pers, _ = r2_pooled(obs_p)
    res = {
        "eval_split": eval_split,
        "model": model,
        "n_by_coin": counts,
        "r2_pool": r2, "per_coin": per,
        "r2_pool_const_baseline": r2_const, "r2_pool_persistence_baseline": r2_pers,
        "skill_vs_const": skill(obs_m, obs_c), "skill_vs_persistence": skill(obs_m, obs_p),
        "mae_pool": sum(abs(y - yh) for _, y, yh in obs_m) / len(obs_m),
    }
    # 分日稳定性
    days = sorted({ms_to_day(r.T) for r in used})
    res["by_day"] = {}
    for d in days:
        sub = [o for o, r in zip(obs_m, used) if ms_to_day(r.T) == d]
        try:
            res["by_day"][d] = {"n": len(sub), "r2_pool": r2_pooled(sub)[0]}
        except Blocked as e:
            res["by_day"][d] = {"n": len(sub), "r2_pool": None, "note": str(e)}
    # 块 bootstrap（R² 与两个 skill 共用同一批重抽样索引的同一随机种子）
    times = sorted({r.T for r in used})
    by_time = {}
    for o_m, o_c, o_p, r in zip(obs_m, obs_c, obs_p, used):
        by_time.setdefault(r.T, []).append((o_m, o_c, o_p))
    b = p["bootstrap"]
    lo_q, hi_q = b["ci"]

    def ci(vals):
        return [quantile(vals, lo_q), quantile(vals, hi_q)] if vals else [None, None]

    boot_r2 = block_bootstrap(times, by_time, p, lambda s: r2_pooled([x[0] for x in s])[0])
    boot_sc = block_bootstrap(times, by_time, p, lambda s: skill([x[0] for x in s], [x[1] for x in s]))
    boot_sp = block_bootstrap(times, by_time, p, lambda s: skill([x[0] for x in s], [x[2] for x in s]))
    res["ci_r2_pool"] = ci(boot_r2)
    res["ci_skill_vs_const"] = ci(boot_sc)
    res["ci_skill_vs_persistence"] = ci(boot_sp)
    res["boot_se_r2"] = (math.sqrt(sum((v - sum(boot_r2) / len(boot_r2)) ** 2 for v in boot_r2) / (len(boot_r2) - 1))
                         if len(boot_r2) > 1 else None)
    res["n_boot_valid"] = len(boot_r2)
    res["ci_r2_pool_sensitivity"] = {
        str(L): ci(block_bootstrap(times, by_time, p, lambda s: r2_pooled([x[0] for x in s])[0], block_len=L))
        for L in b["sensitivity_block_lens"]}
    res["verdict"] = verdict(res, p)
    return res


def verdict(res: dict, p: dict) -> dict:
    """判定规则（协议 §9）。阈值来自协议；此处只实现，不调参。"""
    d = p["decision"]
    thr = d["r2_threshold"]
    lo, hi = res["ci_r2_pool"]
    min_n = min(res["n_by_coin"].values())
    formal = min_n >= d["formal_min_windows_per_coin"]
    reasons = []
    if lo is None:
        return {"label": "BLOCKED", "formal": formal, "reasons": ["bootstrap 无有效重抽样"]}
    if not formal:
        reasons.append(f"每币评估窗口最少 {min_n} < 正式门禁要求 {d['formal_min_windows_per_coin']}：仅初筛，不得宣称通过或证伪")
        if lo < thr < hi or lo == thr or hi == thr:
            label = "INCONCLUSIVE"
            reasons.append(f"R² 区间 [{lo:.4f}, {hi:.4f}] 跨越阈值 {thr}")
        else:
            label = "PARTIAL"
            side = "高于" if lo > thr else "低于"
            reasons.append(f"R² 区间 [{lo:.4f}, {hi:.4f}] 整体{side}阈值 {thr}，但样本未达正式门禁")
    else:
        sc_lo = res["ci_skill_vs_const"][0]
        sp_lo = res["ci_skill_vs_persistence"][0]
        if lo < thr < hi or lo == thr or hi == thr:
            label = "INCONCLUSIVE"
            reasons.append(f"R² 区间 [{lo:.4f}, {hi:.4f}] 跨越阈值 {thr}")
        elif hi < thr:
            label = "FAIL"
            reasons.append(f"R² 区间上界 {hi:.4f} < {thr}：按证伪原则建议放弃相关定价层（不调参重试）")
        elif sc_lo is not None and sp_lo is not None and sc_lo > 0 and sp_lo > 0:
            label = "PASS"
            reasons.append("R² 区间下界 ≥ 阈值，且相对两个基线的 skill 区间下界 > 0；达到门槛不代表盈利")
        else:
            label = "PARTIAL"
            reasons.append("R² 区间下界 ≥ 阈值，但未稳定优于至少一个基线")
    # 后续样本量估计（协议 §9.4）：SE ∝ 1/sqrt(n)
    se, r2 = res.get("boot_se_r2"), res["r2_pool"]
    if se and abs(r2 - thr) > 1e-12:
        n_now = min_n
        n_need = math.ceil(n_now * (d["z_for_sample_size"] * se / abs(r2 - thr)) ** 2)
        est = {"min_windows_per_coin_needed": n_need, "days_needed_approx": round(n_need / (86400 / p["window"]["length_s"]), 1),
               "assumption": "bootstrap SE 按 1/sqrt(n) 缩放，点估计不变；仅作规划参考"}
    else:
        est = {"min_windows_per_coin_needed": None, "assumption": "点估计等于阈值或 SE 不可得，无法估计"}
    return {"label": label, "formal": formal, "reasons": reasons, "sample_size_estimate": est}


# ───────────────────────── 次要分析（不参与判定） ─────────────────────────

def secondary(rows: list[Row], p: dict, eval_split: str) -> dict:
    out = {}
    syms, H = p["data"]["symbols"], p["features"]["horizons_s"]
    for tgt in ("y1", "yabs"):
        try:
            m = fit([r for r in rows if r.split == "train"], p, target=tgt)
            obs = [(r.sym, getattr(r, tgt), predict(m, r, p)) for r in rows
                   if r.split == eval_split and getattr(r, tgt) is not None and predict(m, r, p) is not None]
            out[f"target_{tgt}_r2_pool"] = r2_pooled(obs)[0]
        except Blocked as e:
            out[f"target_{tgt}_r2_pool"] = f"BLOCKED: {e}"
    for h in H:
        obs = [(r.sym, r.y, r.v[h]) for r in rows if r.split == eval_split and r.y is not None and r.v[h] is not None]
        try:
            out[f"raw_v{h}_r2_pool"] = r2_pooled(obs)[0]
        except Blocked as e:
            out[f"raw_v{h}_r2_pool"] = f"BLOCKED: {e}"
    _ = syms
    return out


# ───────────────────────── 护栏与入口 ─────────────────────────

def check_guard(p: dict, approve_sha: str | None, manifest_path: str | None, data_dir: str | None):
    if p.get("status") != "FROZEN":
        raise ProtocolError(f"协议 status={p.get('status')!r}，未冻结；阶段 B 未获批准，拒绝在真实数据上计算")
    if approve_sha != p["_protocol_sha256"]:
        raise ProtocolError("--approve-sha 与协议文件 sha256 不符")
    if manifest_path:
        with open(manifest_path, encoding="utf-8") as f:
            man = json.load(f)
        for fe in man["files"]:
            path = os.path.join(data_dir, fe["file"])
            if fe["state"] == "closed":
                if sha256_file(path) != fe["sha256"]:
                    raise ProtocolError(f"数据哈希不符：{fe['file']}")
            else:
                if sha256_file(path, limit=fe["bytes_prefix"]) != fe["sha256_prefix"]:
                    raise ProtocolError(f"数据前缀哈希不符：{fe['file']}")


def run(protocol: str, data_dir: str, files: list[str], eval_split: str) -> dict:
    p = load_params(protocol)
    paths = [(os.path.join(data_dir, f), None) for f in files]
    series = read_ticks(paths, channels={p["data"]["channel"]}, symbols=set(p["data"]["symbols"]))
    rows = build_dataset(series, p, [eval_split])
    res = evaluate_rows(rows, p, eval_split)
    res["secondary"] = secondary(rows, p, eval_split)
    res["validation"] = None
    if eval_split != "validation" and "validation" in p["splits"]["order"]:
        rows_v = build_dataset(series, p, ["validation"])
        try:
            v = evaluate_rows(rows_v, p, "validation")
            res["validation"] = {"r2_pool": v["r2_pool"], "n_by_coin": v["n_by_coin"], "ci_r2_pool": v["ci_r2_pool"]}
        except Blocked as e:
            res["validation"] = f"BLOCKED: {e}"
    res["protocol_sha256"] = p["_protocol_sha256"]
    return res


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("--protocol", required=True)
    e.add_argument("--data-dir", required=True)
    e.add_argument("--manifest", required=True)
    e.add_argument("--approve-sha", required=True)
    e.add_argument("--eval-split", required=True)
    e.add_argument("--out", required=True)
    a = ap.parse_args()
    p = load_params(a.protocol)
    check_guard(p, a.approve_sha, a.manifest, a.data_dir)
    with open(a.manifest, encoding="utf-8") as f:
        files = [fe["file"] for fe in json.load(f)["files"] if fe["state"] == "closed"]
    try:
        res = run(a.protocol, a.data_dir, files, a.eval_split)
    except Blocked as ex:
        res = {"verdict": {"label": "BLOCKED", "reasons": [str(ex)]}}
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    res["code_sha"] = git_sha(repo)
    res["files"] = files
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2, default=str)
    print(json.dumps(res.get("verdict"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
