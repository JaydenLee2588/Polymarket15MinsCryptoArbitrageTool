"""L-00a 公共工具：协议参数加载、tick CSV 读取、数据清单（manifest）。

纯标准库（Python >= 3.10），不依赖 numpy/pandas，便于在任何 Mac 上单命令复现。
本模块只读数据文件，绝不写入 data/。
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import math
import os
import re
import subprocess
from array import array
from dataclasses import dataclass, field

CSV_HEADER = [
    "recv_ms", "env_ts_ms", "seq", "channel", "symbol",
    "payload_ts_ms", "value", "window_seconds", "source", "is_snapshot", "dup",
]

PARAMS_FENCE = re.compile(r"```json l00a-params\n(.*?)\n```", re.S)


# ───────────────────────── 协议参数 ─────────────────────────

def sha256_file(path: str, limit: int | None = None) -> str:
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            if limit is not None and n + len(chunk) > limit:
                chunk = chunk[: limit - n]
            h.update(chunk)
            n += len(chunk)
            if limit is not None and n >= limit:
                break
    return h.hexdigest()


def load_params(protocol_path: str) -> dict:
    """从协议文档中唯一的 ```json l00a-params 代码块读取全部参数。

    脚本中不出现任何研究参数魔数；参数只来自协议文档。
    返回的 dict 额外带 _protocol_path / _protocol_sha256。
    """
    with open(protocol_path, encoding="utf-8") as f:
        text = f.read()
    blocks = PARAMS_FENCE.findall(text)
    if len(blocks) != 1:
        raise ValueError(f"协议文档必须恰有一个 l00a-params 代码块，实际 {len(blocks)} 个")
    p = json.loads(blocks[0])
    p["_protocol_path"] = protocol_path
    p["_protocol_sha256"] = sha256_file(protocol_path)
    return p


def git_sha(repo_dir: str) -> str:
    try:
        sha = subprocess.check_output(["git", "-C", repo_dir, "rev-parse", "HEAD"], text=True).strip()
        dirty = subprocess.check_output(
            ["git", "-C", repo_dir, "status", "--porcelain", "--", "scripts/research/l00a", "docs/research"],
            text=True).strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:  # noqa: BLE001
        return "unknown"


# ───────────────────────── 时间 ─────────────────────────

def iso_to_ms(s: str) -> int:
    d = _dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    return int(d.timestamp()) * 1000


def ms_to_iso(ms: int) -> str:
    return _dt.datetime.fromtimestamp(ms / 1000, tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ms_to_day(ms: int) -> str:
    return _dt.datetime.fromtimestamp(ms / 1000, tz=_dt.timezone.utc).strftime("%Y-%m-%d")


DAY_MS = 86_400_000


# ───────────────────────── 数据读取 ─────────────────────────

@dataclass
class Series:
    """单个 (channel, symbol) 的原始行，保持文件读入顺序。"""
    channel: str
    symbol: str
    recv: array = field(default_factory=lambda: array("q"))
    env_ts: array = field(default_factory=lambda: array("q"))
    seq: array = field(default_factory=lambda: array("q"))
    ts: array = field(default_factory=lambda: array("q"))
    value: array = field(default_factory=lambda: array("d"))
    win: array = field(default_factory=lambda: array("q"))
    snap: array = field(default_factory=lambda: array("b"))
    dup: array = field(default_factory=lambda: array("b"))
    vstr_digits: array = field(default_factory=lambda: array("b"))  # value 字符串的有效数字位数
    source: dict = field(default_factory=dict)  # source -> count
    bad_rows: int = 0  # 字段缺失/解析失败
    empty_fields: dict = field(default_factory=dict)


def _sig_digits(s: str) -> int:
    d = s.lstrip("+-").replace(".", "").lstrip("0")
    d = d.split("e")[0].split("E")[0]
    return min(len(d), 127)


def read_ticks(paths: list[tuple[str, int | None]], channels=None, symbols=None) -> dict:
    """读取若干 tick CSV。paths 为 [(path, byte_limit)]；byte_limit 用于一致性副本前缀。

    返回 {(channel, symbol): Series}。若 byte_limit 截在半行，丢弃末尾不完整行。
    """
    out: dict = {}
    for path, limit in paths:
        with open(path, "rb") as fb:
            raw = fb.read() if limit is None else fb.read(limit)
        if not raw.endswith(b"\n"):
            raw = raw[: raw.rfind(b"\n") + 1]
        text = raw.decode("utf-8")
        rd = csv.reader(text.splitlines())
        header = next(rd)
        if header != CSV_HEADER:
            raise ValueError(f"{path}: 表头不符 {header}")
        for row in rd:
            if len(row) != len(CSV_HEADER):
                k = ("?", "?")
                out.setdefault(k, Series("?", "?")).bad_rows += 1
                continue
            ch, sym = row[3], row[4]
            if channels and ch not in channels:
                continue
            if symbols and sym not in symbols:
                continue
            s = out.get((ch, sym))
            if s is None:
                s = out[(ch, sym)] = Series(ch, sym)
            for i, name in enumerate(CSV_HEADER):
                if row[i] == "":
                    s.empty_fields[name] = s.empty_fields.get(name, 0) + 1
            try:
                s.recv.append(int(row[0]))
                s.env_ts.append(int(row[1]) if row[1] else 0)
                s.seq.append(int(row[2]) if row[2] else -1)
                s.ts.append(int(row[5]))
                fv = float(row[6])
                if not math.isfinite(fv):
                    raise ValueError("non-finite value")
                s.value.append(fv)
                s.win.append(int(row[7]) if row[7] else -1)
                s.snap.append(int(row[9]))
                s.dup.append(int(row[10]))
                s.vstr_digits.append(_sig_digits(row[6]))
            except ValueError:
                # 回滚本行已追加的部分，保持列等长
                n = min(len(s.recv), len(s.env_ts), len(s.seq), len(s.ts), len(s.value),
                        len(s.win), len(s.snap), len(s.dup), len(s.vstr_digits))
                for a in (s.recv, s.env_ts, s.seq, s.ts, s.value, s.win, s.snap, s.dup, s.vstr_digits):
                    del a[n:]
                s.bad_rows += 1
                continue
            s.source[row[8]] = s.source.get(row[8], 0) + 1
    return out


@dataclass
class Clean:
    """去重并按 payload_ts 排序后的序列（每秒至多一行）。

    去重规则（协议 §3.2）：同一 payload_ts 多行时保留 recv_ms 最早的一行
    （最早可用时刻决定因果可用性）；值冲突单独计数。
    """
    ts: list
    recv: list
    value: list
    snap: list
    n_dup_ts_rows: int
    n_dup_ts_conflict: int


def clean_series(s: Series) -> Clean:
    idx = sorted(range(len(s.ts)), key=lambda i: (s.ts[i], s.recv[i]))
    ts, recv, val, snap = [], [], [], []
    ndup = nconf = 0
    for i in idx:
        if ts and s.ts[i] == ts[-1]:
            ndup += 1
            if s.value[i] != val[-1]:
                nconf += 1
            continue
        ts.append(s.ts[i])
        recv.append(s.recv[i])
        val.append(s.value[i])
        snap.append(s.snap[i])
    return Clean(ts, recv, val, snap, ndup, nconf)


# ───────────────────────── 数据清单 ─────────────────────────

def build_manifest(data_dir: str, days: list[str], open_day: str | None, open_copy: str | None) -> dict:
    """已关闭文件记录全文件哈希；进行中文件用一致性副本（只读拷贝）记录
    前缀字节数与前缀哈希——日后文件关闭后可用 `head -c N | shasum -a 256` 复核。"""
    files = []
    for d in days:
        p = os.path.join(data_dir, f"{d}_ticks.csv")
        st = os.stat(p)
        files.append({"file": os.path.basename(p), "bytes": st.st_size, "sha256": sha256_file(p),
                      "state": "closed"})
    if open_day and open_copy:
        with open(open_copy, "rb") as f:
            raw = f.read()
        n = raw.rfind(b"\n") + 1
        files.append({"file": f"{open_day}_ticks.csv", "bytes_prefix": n,
                      "sha256_prefix": hashlib.sha256(raw[:n]).hexdigest(),
                      "state": "open (consistent copy, complete-line prefix)"})
    return {"data_dir": "data/polybolt (local only, not committed)", "files": files}


def quantile(sorted_vals: list, q: float):
    """线性插值分位数（同 numpy 默认 'linear'）。"""
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)
