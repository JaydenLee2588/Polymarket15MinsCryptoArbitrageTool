"""L-00a 合成测试（A4）。只使用合成数据，不触碰 data/。

运行：python3 -m unittest discover -s scripts/research/l00a/tests -v
"""
from __future__ import annotations

import copy
import json
import math
import os
import random
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(PKG)))
sys.path.insert(0, PKG)
sys.path.insert(0, HERE)

import common  # noqa: E402
import dq  # noqa: E402
import l00a  # noqa: E402
import synth  # noqa: E402

REAL_PROTOCOL = os.path.join(REPO, "docs", "research", "L00A_PROTOCOL.md")
D0 = common.iso_to_ms("2030-01-01T00:00:00Z")
H = 3_600_000
SYMS = ["aaa", "bbb"]


def make_protocol(tmp: str, test_end_h: int = 20, **over) -> str:
    """以真实协议参数块为模板，替换为合成场景的日期/币种/规模，写入临时协议文件。"""
    p = common.load_params(REAL_PROTOCOL)
    p = {k: v for k, v in p.items() if not k.startswith("_")}
    p["status"] = "FROZEN"
    p["data"]["symbols"] = SYMS
    p["features"]["horizons_s"] = [900, 3600]
    iso = common.ms_to_iso
    p["splits"] = {
        "order": ["train", "validation", "test_screen_48h", "test_formal"],
        "train": [iso(D0), iso(D0 + 10 * H)],
        "validation": [iso(D0 + 10 * H), iso(D0 + 12 * H)],
        "test_screen_48h": [iso(D0 + 12 * H), iso(D0 + test_end_h * H)],
        "test_formal": [iso(D0 + 12 * H), iso(D0 + test_end_h * H)],
    }
    p["bootstrap"]["n_resamples"] = 300
    for k, v in over.items():
        sec, key = k.split("__")
        p[sec][key] = v
    path = os.path.join(tmp, "PROTO.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# synthetic protocol\n\n```json l00a-params\n" + json.dumps(p, ensure_ascii=False) + "\n```\n")
    return path


def regime_sigma(block_s: int, lo: float, hi: float, seed: int):
    rng = random.Random(seed)
    levels = {}

    def f(k):
        b = (k + 10 * block_s) // block_s
        if b not in levels:
            levels[b] = hi if rng.random() < 0.5 else lo
        return levels[b]
    return f


def gen(tmp, sigma_fns, n_sec=20 * 3600 + 120, name="t.csv", seed=1, **kw):
    paths = {s: synth.twap_path(n_sec, sigma_fns[s], seed + i) for i, s in enumerate(SYMS)}
    fp = os.path.join(tmp, name)
    synth.write_csv(fp, D0, paths, **kw)
    return fp, paths


def load(fp, p):
    return common.read_ticks([(fp, None)], channels={p["data"]["channel"]}, symbols=set(p["data"]["symbols"]))


class Base(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = self._td.name

    def tearDown(self):
        self._td.cleanup()


class TestProtocolGuard(Base):
    def test_params_only_from_protocol_and_unique_block(self):
        p = common.load_params(REAL_PROTOCOL)
        self.assertEqual(p["grid"]["primary_step_s"], 60)
        bad = os.path.join(self.tmp, "bad.md")
        with open(bad, "w") as f:
            f.write("```json l00a-params\n{}\n```\n```json l00a-params\n{}\n```\n")
        with self.assertRaises(ValueError):
            common.load_params(bad)

    def test_guard_refuses_unfrozen_or_wrong_sha(self):
        p = common.load_params(REAL_PROTOCOL)
        if p["status"] != "FROZEN":
            with self.assertRaises(l00a.ProtocolError):
                l00a.check_guard(p, p["_protocol_sha256"], None, None)
        pf = common.load_params(make_protocol(self.tmp))
        with self.assertRaises(l00a.ProtocolError):
            l00a.check_guard(pf, "0" * 64, None, None)
        l00a.check_guard(pf, pf["_protocol_sha256"], None, None)  # 不抛

    def test_guard_detects_data_hash_change(self):
        pf = common.load_params(make_protocol(self.tmp))
        fp, _ = gen(self.tmp, {s: (lambda k: 1e-4) for s in SYMS}, n_sec=600)
        man = os.path.join(self.tmp, "m.json")
        with open(man, "w") as f:
            json.dump({"files": [{"file": "t.csv", "state": "closed", "sha256": common.sha256_file(fp)}]}, f)
        l00a.check_guard(pf, pf["_protocol_sha256"], man, self.tmp)
        with open(fp, "a") as f:
            f.write("tamper\n")
        with self.assertRaises(l00a.ProtocolError):
            l00a.check_guard(pf, pf["_protocol_sha256"], man, self.tmp)


class TestTimeLeakage(Base):
    def setUp(self):
        super().setUp()
        self.p = common.load_params(make_protocol(self.tmp))
        self.fp, _ = gen(self.tmp, {s: regime_sigma(3600, 5e-5, 2e-4, 7) for s in SYMS}, n_sec=6 * 3600)

    def feats(self, series, T):
        c = common.clean_series(series[(synth.CH, "aaa")])
        return [l00a.sigma_feature(c, T, h, self.p) for h in self.p["features"]["horizons_s"]]

    def test_features_invariant_to_future_payloads(self):
        s = load(self.fp, self.p)
        T = D0 + 3 * H
        before = self.feats(s, T)
        ser = s[(synth.CH, "aaa")]
        for i in range(len(ser.ts)):
            if ser.ts[i] > T:
                ser.value[i] *= 1.0 + 0.5 * math.sin(i)  # 剧烈篡改未来
        self.assertEqual(before, self.feats(s, T))

    def test_features_ignore_rows_not_yet_received(self):
        """payload_ts ≤ T 但 recv_ms > T 的行（迟到/快照回填）不得进入 T 时刻特征。"""
        s = load(self.fp, self.p)
        T = D0 + 3 * H
        ser = s[(synth.CH, "aaa")]
        # 把 [T-300s, T] 的行改为「T+60s 才通过快照到达」，并篡改其值
        for i in range(len(ser.ts)):
            if T - 300_000 <= ser.ts[i] <= T:
                ser.recv[i] = T + 60_000
                ser.snap[i] = 1
        late = self.feats(s, T)
        for i in range(len(ser.ts)):
            if T - 300_000 <= ser.ts[i] <= T:
                ser.value[i] *= 3.0
        self.assertEqual(late, self.feats(s, T))
        # 迟到期间的网格点缺报 → 1h 特征有效率 55/60 仍 ≥0.9，15m 特征 10/15 < 0.9 → None
        self.assertIsNone(late[0])
        self.assertIsNotNone(late[1])

    def test_label_not_in_feature_lookback(self):
        """标签只用 [T, T+W]，特征只用 ≤T：篡改 T 之前数据不改变标签。"""
        s = load(self.fp, self.p)
        T = D0 + 3 * H
        c = common.clean_series(s[(synth.CH, "aaa")])
        lab = l00a.labels(c, T, self.p)
        ser = s[(synth.CH, "aaa")]
        for i in range(len(ser.ts)):
            if ser.ts[i] < T:
                ser.value[i] *= 2.0
        self.assertEqual(lab, l00a.labels(common.clean_series(ser), T, self.p))

    def test_unpredictable_sigma_gives_no_skill(self):
        """σ 按窗口 i.i.d. 抽取（与历史无关）：诚实管线的样本外 R² 应接近 0，不得通过。
        若出现高 R²，说明存在时间泄漏。"""
        rng = random.Random(3)
        draws = {}

        def f(k):
            w = (k + 3600) // 900
            if w not in draws:
                draws[w] = math.exp(rng.gauss(math.log(1e-4), 0.6))
            return draws[w]
        fp, _ = gen(self.tmp, {s: f for s in SYMS}, name="iid.csv")
        p = common.load_params(make_protocol(self.tmp, decision__formal_min_windows_per_coin=1))
        rows = l00a.build_dataset(load(fp, p), p, ["test_screen_48h"])
        res = l00a.evaluate_rows(rows, p, "test_screen_48h")
        self.assertLess(res["r2_pool"], 0.1)
        self.assertLess(res["ci_r2_pool"][0], 0.1)
        self.assertNotEqual(res["verdict"]["label"], "PASS")


class TestKnownAnswer(Base):
    def test_persistent_regimes_are_predictable(self):
        """σ 按 2 小时区块切换（高度持续）：预测力应显著 > 阈值且优于常数基线。"""
        fp, _ = gen(self.tmp, {s: regime_sigma(3600, 4e-5, 2e-4, 11 + i) for i, s in enumerate(SYMS)},
                    n_sec=48 * 3600 + 120)
        p = common.load_params(make_protocol(self.tmp, test_end_h=48, decision__formal_min_windows_per_coin=1))
        rows = l00a.build_dataset(load(fp, p), p, ["test_screen_48h"])
        res = l00a.evaluate_rows(rows, p, "test_screen_48h")
        self.assertGreater(res["r2_pool"], 0.3)
        self.assertGreater(res["skill_vs_const"], 0.3)
        self.assertGreater(res["ci_r2_pool"][0], 0.1)

    def test_screening_never_pass_or_fail(self):
        fp, _ = gen(self.tmp, {s: regime_sigma(7200, 4e-5, 2e-4, 11 + i) for i, s in enumerate(SYMS)})
        p = common.load_params(make_protocol(self.tmp))  # formal_min = 600 > 可得窗口
        rows = l00a.build_dataset(load(fp, p), p, ["test_screen_48h"])
        res = l00a.evaluate_rows(rows, p, "test_screen_48h")
        self.assertFalse(res["verdict"]["formal"])
        self.assertIn(res["verdict"]["label"], ("PARTIAL", "INCONCLUSIVE"))

    def test_label_definition_exact(self):
        """主标签 = 60s 网格 15 个对数收益平方和的平方根；abs_end = |终点对数收益|。"""
        p = common.load_params(make_protocol(self.tmp))
        vals = [100.0 * math.exp(0.001 * (k // 60) * (1 if (k // 60) % 2 else -1)) for k in range(2000)]
        fp = os.path.join(self.tmp, "x.csv")
        synth.write_csv(fp, D0, {"aaa": vals, "bbb": vals})
        c = common.clean_series(load(fp, p)[(synth.CH, "aaa")])
        lab = l00a.labels(c, D0, p)
        r = [math.log(vals[60 * k] / vals[60 * (k - 1)]) for k in range(1, 16)]
        self.assertAlmostEqual(lab["rv"], math.sqrt(sum(x * x for x in r)), places=12)
        self.assertAlmostEqual(lab["abs_end"], abs(math.log(vals[900] / vals[0])), places=12)
        self.assertNotAlmostEqual(lab["rv"], lab["abs_end"], places=6)


class TestDataDefects(Base):
    def setUp(self):
        super().setUp()
        self.p = common.load_params(make_protocol(self.tmp))
        self.sig = {s: regime_sigma(3600, 5e-5, 2e-4, 5 + i) for i, s in enumerate(SYMS)}

    def dataset(self, fp):
        return [(r.sym, r.T, r.split, r.y, r.y1, r.yabs, tuple(sorted(r.v.items())))
                for r in l00a.build_dataset(load(fp, self.p), self.p, ["test_screen_48h"])]

    def test_duplicate_frames_ignored(self):
        fp, _ = gen(self.tmp, self.sig, name="a.csv")
        base = self.dataset(fp)

        def dupe(rows):
            out = []
            for r in rows:
                out.append(r)
                if r[5] % 7000 == 0:
                    rr = list(r)
                    rr[0] += 50_000  # 同 payload_ts，更晚到达（重启快照重叠）
                    rr[9] = 1
                    out.append(rr)
            return out
        fp2, _ = gen(self.tmp, self.sig, name="b.csv", rows_override=dupe)
        self.assertEqual(base, self.dataset(fp2))

    def test_conflicting_duplicate_keeps_earliest_recv(self):
        s = common.Series("c", "x")
        for recv, ts, v in [(1500, 1000, 1.0), (900_000, 1000, 9.0), (2500, 2000, 2.0)]:
            s.recv.append(recv); s.ts.append(ts); s.value.append(v); s.snap.append(0)  # noqa: E702
        c = common.clean_series(s)
        self.assertEqual(c.value, [1.0, 2.0])
        self.assertEqual((c.n_dup_ts_rows, c.n_dup_ts_conflict), (1, 1))

    def test_out_of_order_invariance(self):
        fp, _ = gen(self.tmp, self.sig, name="a.csv")
        base = self.dataset(fp)
        fp2, _ = gen(self.tmp, self.sig, name="b.csv",
                     rows_override=lambda rows: random.Random(9).sample(rows, len(rows)))
        self.assertEqual(base, self.dataset(fp2))

    def test_gap_invalidates_label_and_no_bridging(self):
        T = D0 + 13 * H  # 测试段内的一个窗口
        g0, g1 = T + 300_000, T + 480_000  # 3 分钟缺口

        def cut(rows):
            out = []
            for r in rows:
                if g0 <= r[5] < g1:
                    continue
                if r[5] >= g1:
                    r = list(r)
                    r[6] = repr(float(r[6]) * 1.5)  # 缺口后整体跳升 50%
                out.append(r)
            return out
        fp, _ = gen(self.tmp, self.sig, name="g.csv", rows_override=cut)
        s = load(fp, self.p)
        c = common.clean_series(s[(synth.CH, "aaa")])
        self.assertIsNone(l00a.labels(c, T, self.p)["rv"])  # 缺口窗口标签缺失，不插值
        # 下一窗口起点的 1h 特征：回看含 3 分钟缺口（57/60 有效 ≥ 0.9）→ 有效，且不含跨缺口的跳升
        T2 = T + 15 * 60_000 * 3
        v1h = l00a.sigma_feature(c, T2, 3600, self.p)
        self.assertIsNotNone(v1h)
        self.assertLess(v1h, 0.05)  # 若跨缺口连接，ln(1.5)=0.405 会让 v1h > 0.05
        # 15m 特征在缺口所在窗口之后紧邻的窗口：缺 3 分钟 → 有效率 12/15 < 0.9 → None
        self.assertIsNone(l00a.sigma_feature(c, T + 900_000, 900, self.p))

    def test_constant_target_blocked(self):
        fp, _ = gen(self.tmp, {"aaa": lambda k: 0.0, "bbb": self.sig["bbb"]}, name="c.csv")
        p = common.load_params(make_protocol(self.tmp))
        rows = l00a.build_dataset(load(fp, p), p, ["test_screen_48h"])
        with self.assertRaises(l00a.Blocked):
            l00a.evaluate_rows(rows, p, "test_screen_48h")

    def test_single_coin_all_nan_blocked(self):
        def nanify(rows):
            return [r if r[4] != "bbb" else (r[:6] + ["nan"] + r[7:]) for r in rows]
        fp, _ = gen(self.tmp, self.sig, name="n.csv", rows_override=nanify)
        s = load(fp, self.p)
        self.assertNotIn((synth.CH, "bbb"), {k for k, v in s.items() if len(v.ts)})
        rows = l00a.build_dataset(s, self.p, ["test_screen_48h"])
        with self.assertRaises(l00a.Blocked):
            l00a.evaluate_rows(rows, self.p, "test_screen_48h")


class TestBoundary(Base):
    def setUp(self):
        super().setUp()
        self.p = common.load_params(make_protocol(self.tmp))
        self.sig = {s: regime_sigma(3600, 5e-5, 2e-4, 21 + i) for i, s in enumerate(SYMS)}

    def test_purge_windows_touching_boundary(self):
        act = l00a.active_splits(self.p, "test_screen_48h")
        last_train = D0 + 10 * H - 900_000
        self.assertIsNone(l00a.split_of(last_train, self.p, act))
        self.assertEqual(l00a.split_of(last_train - 900_000, self.p, act), "train")
        self.assertEqual(l00a.split_of(D0 + 12 * H, self.p, act), "test_screen_48h")
        self.assertIsNone(l00a.split_of(D0 + 20 * H - 900_000, self.p, act))

    def test_fit_rejects_non_train_rows(self):
        fp, _ = gen(self.tmp, self.sig)
        rows = l00a.build_dataset(load(fp, self.p), self.p, ["test_screen_48h"])
        tr = [r for r in rows if r.split == "train"]
        te = [r for r in rows if r.split != "train"]
        with self.assertRaises(l00a.LeakageError):
            l00a.fit(tr + te[:1], self.p)
        bad = copy.copy(tr[0])
        bad.T = common.iso_to_ms(self.p["splits"]["train"][1]) - 600_000
        with self.assertRaises(l00a.LeakageError):
            l00a.fit(tr + [bad], self.p)

    def test_test_period_data_cannot_change_parameters(self):
        fp, _ = gen(self.tmp, self.sig, name="a.csv")
        rows = l00a.build_dataset(load(fp, self.p), self.p, ["test_screen_48h"])
        m1 = l00a.fit([r for r in rows if r.split == "train"], self.p)
        cut = D0 + 10 * H

        def wreck(rs):
            return [r if r[5] < cut else (r[:6] + [repr(float(r[6]) * (1 + (r[5] % 13) / 10))] + r[7:]) for r in rs]
        fp2, _ = gen(self.tmp, self.sig, name="b.csv", rows_override=wreck)
        rows2 = l00a.build_dataset(load(fp2, self.p), self.p, ["test_screen_48h"])
        m2 = l00a.fit([r for r in rows2 if r.split == "train"], self.p)
        self.assertEqual(m1["beta"], m2["beta"])
        self.assertEqual(m1["smear"], m2["smear"])

    def test_nested_formal_split_not_shadowed(self):
        act = l00a.active_splits(self.p, "test_formal")
        self.assertNotIn("test_screen_48h", act)
        self.assertEqual(l00a.split_of(D0 + 12 * H, self.p, act), "test_formal")


class TestDQ(Base):
    def test_dq_counts_on_fixture(self):
        """DQ 统计对构造缺陷给出已知答案：重启重复 ts、乱序、缺口、快照回填、dup 标志。"""
        fp = os.path.join(HERE, "fixtures", "dq_fixture.csv")
        s = common.read_ticks([(fp, None)], channels={synth.CH}, symbols={"aaa"})
        res, seq_stats, _ = dq.analyze(s, ["aaa"], [synth.CH])
        r = res[(synth.CH, "aaa", "2030-01-01")]
        with open(os.path.join(HERE, "fixtures", "dq_fixture_expected.json")) as f:
            exp = json.load(f)
        self.assertEqual(r["rows"], exp["rows"])
        self.assertEqual(r["uniq"], exp["uniq"])
        self.assertEqual(r["expected"], exp["expected"])
        self.assertEqual([g[2] for g in r["gaps"]], exp["gap_lengths"])
        self.assertEqual(r["out_of_order"], exp["out_of_order"])
        self.assertEqual(r["dup_ts_rows"], exp["dup_ts_rows"])
        self.assertEqual([b[2] for b in r["backfill"]], exp["backfill_lengths"])
        self.assertEqual(r["dup_flag_mismatch"], exp["dup_flag_mismatch"])


if __name__ == "__main__":
    unittest.main()
