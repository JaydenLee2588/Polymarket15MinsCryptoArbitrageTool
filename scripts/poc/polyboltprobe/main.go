// PolyBolt 参考价探针 —— 只读，不下单，不动资金。
//
// 目的：确认获取结算所用 Chainlink TWAP 的免费路径是否可行。
// 官方文档自相矛盾（PolyBolt 参考页只要求 CLOB 凭证；某处 changelog 片段称
// 2026-11-30 起 Chainlink 系订阅还需 Chainlink API key）。文档读不出答案，实测。
//
// 同时测三件事：
//   A) price.crypto.twap  —— 官方 60 秒 TWAP（就是结算值）
//   B) price.crypto       —— Chainlink 现价（TWAP 的底层同源数据，可自算 TWAP）
//   C) 不认证直连         —— 这两个频道到底是否真的被 gate（-noauth）
//
// 安全：
//   - 私钥只从环境变量 PROBE_PRIVATE_KEY 读取，不走命令行参数（避免进 shell 历史）。
//   - 建议用一个全新的、零余额钱包。派生 CLOB 凭证不需要任何余额。
//   - 脚本只打印凭证的掩码形态，绝不输出完整 secret。
//   - 全程只订阅、只读，没有任何下单或链上写入路径。
//
// 用法：
//   export PROBE_PRIVATE_KEY=0x....         # 新建的空钱包
//   go run ./scripts/poc/polyboltprobe            # 完整测试（认证 + A + B）
//   go run ./scripts/poc/polyboltprobe -noauth    # 测是否真的需要认证
//   go run ./scripts/poc/polyboltprobe -secs 180  # 观察更久
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"sort"
	"sync"
	"time"

	ethcrypto "github.com/ethereum/go-ethereum/crypto"
	"github.com/gorilla/websocket"

	"Polymarket15MinsCryptoArbitrageTool/src"
)

const polyboltURL = "wss://ws-live-v2.polymarket.com/ws"

type chanStat struct {
	name       string
	msgs       int
	first      time.Time
	last       time.Time
	gaps       []float64 // 相邻消息间隔（秒）
	sourceSeen map[string]int
	sample     string
	subscribed bool
	errCode    string
	errRaw     string
}

func mask(s string) string {
	if s == "" {
		return "(空)"
	}
	if len(s) <= 6 {
		return fmt.Sprintf("***(len=%d)", len(s))
	}
	return fmt.Sprintf("%s...***(len=%d)", s[:6], len(s))
}

func main() {
	noAuth := flag.Bool("noauth", false, "跳过认证，测试频道是否真的被 gate")
	secs := flag.Int("secs", 90, "观察时长（秒）")
	symbol := flag.String("symbol", "btcusd", "符号")
	genKey := flag.Bool("genkey", false, "生成一个全新的一次性钱包并退出（不要向它转入任何资金）")
	flag.Parse()

	if *genKey {
		k, err := ethcrypto.GenerateKey()
		if err != nil {
			fmt.Printf("生成失败: %v\n", err)
			os.Exit(1)
		}
		fmt.Println("=== 一次性探针钱包（零余额，仅用于派生只读 CLOB 凭证）===")
		fmt.Printf("地址   : %s\n", ethcrypto.PubkeyToAddress(k.PublicKey).Hex())
		fmt.Printf("私钥   : 0x%x\n", ethcrypto.FromECDSA(k))
		fmt.Println()
		fmt.Println("用法   : export PROBE_PRIVATE_KEY=0x<上面的私钥>")
		fmt.Println("注意   : 不要向此地址转入资金；不要提交进仓库；不要贴给任何人（含 AI）。")
		fmt.Println("         用完即弃，这把钥匙唯一用途是向 CLOB 证明你控制一个地址。")
		return
	}

	fmt.Printf("=== PolyBolt 探针 ===\n端点: %s\n符号: %s\n观察: %d 秒\n认证: %v\n\n",
		polyboltURL, *symbol, *secs, !*noAuth)

	var creds *src.ClobAPICredentials
	if !*noAuth {
		pk := os.Getenv("PROBE_PRIVATE_KEY")
		if pk == "" {
			fmt.Println("[FAIL] 未设置 PROBE_PRIVATE_KEY。请用一个全新的零余额钱包。")
			os.Exit(1)
		}
		ac, err := src.NewAuthClient(pk)
		if err != nil {
			fmt.Printf("[FAIL] 解析私钥失败: %v\n", err)
			os.Exit(1)
		}
		fmt.Printf("[1/4] 钱包地址: %s\n", ac.GetAddress())

		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		creds, err = ac.DeriveAPICredentials(ctx)
		cancel()
		if err != nil {
			fmt.Printf("[FAIL] 派生 CLOB 凭证失败: %v\n", err)
			fmt.Println("       → 若为 4xx，说明该钱包无法获取 CLOB 凭证（可能需在网页端激活一次）。")
			os.Exit(1)
		}
		fmt.Printf("[2/4] CLOB 凭证已获取  key=%s  secret=%s  passphrase=%s\n",
			mask(creds.APIKey), mask(creds.APISecret), mask(creds.Passphrase))
	} else {
		fmt.Println("[1-2/4] 跳过认证（-noauth）")
	}

	dialer := websocket.Dialer{HandshakeTimeout: 15 * time.Second}
	conn, resp, err := dialer.Dial(polyboltURL, nil)
	if err != nil {
		code := 0
		if resp != nil {
			code = resp.StatusCode
		}
		fmt.Printf("[FAIL] 连接失败 (HTTP %d): %v\n", code, err)
		os.Exit(1)
	}
	defer conn.Close()
	fmt.Println("[3/4] WebSocket 已连接")

	conn.SetPingHandler(func(data string) error {
		return conn.WriteControl(websocket.PongMessage, []byte(data),
			time.Now().Add(5*time.Second))
	})

	rid := 1
	var wmu sync.Mutex
	send := func(v map[string]interface{}) error {
		v["rid"] = fmt.Sprintf("r%d", rid)
		rid++
		b, _ := json.Marshal(v)

		// 打印前把 auth 块替换为掩码，避免明文 secret 进入终端或日志。
		var shown map[string]interface{}
		_ = json.Unmarshal(b, &shown)
		if a, ok := shown["auth"].(map[string]interface{}); ok {
			for k, val := range a {
				if sv, ok := val.(string); ok {
					a[k] = mask(sv)
				}
			}
			shown["auth"] = a
		}
		sb, _ := json.Marshal(shown)
		fmt.Printf("  → %s\n", string(sb))

		wmu.Lock()
		defer wmu.Unlock()
		return conn.WriteMessage(websocket.TextMessage, b)
	}

	if !*noAuth {
		if err := send(map[string]interface{}{
			"op": "auth",
			"auth": map[string]string{
				"apiKey":     creds.APIKey,
				"secret":     creds.APISecret,
				"passphrase": creds.Passphrase,
			},
		}); err != nil {
			fmt.Printf("[FAIL] 发送 auth 帧失败: %v\n", err)
			os.Exit(1)
		}
		time.Sleep(1500 * time.Millisecond)
	}

	stats := map[string]*chanStat{
		"price.crypto.twap": {name: "price.crypto.twap", sourceSeen: map[string]int{}},
		"price.crypto":      {name: "price.crypto", sourceSeen: map[string]int{}},
	}

	if err := send(map[string]interface{}{
		"op": "subscribe",
		"subscriptions": []map[string]interface{}{
			{"channel": "price.crypto.twap",
				"filter": map[string]interface{}{"symbol": *symbol, "window_seconds": 60}},
			{"channel": "price.crypto",
				"filter": map[string]interface{}{"symbol": *symbol}},
		},
	}); err != nil {
		fmt.Printf("[FAIL] 发送订阅帧失败: %v\n", err)
		os.Exit(1)
	}

	fmt.Printf("[4/4] 已订阅，观察 %d 秒...\n\n", *secs)

	stopPing := make(chan struct{})
	go func() {
		t := time.NewTicker(15 * time.Second)
		defer t.Stop()
		for {
			select {
			case <-stopPing:
				return
			case <-t.C:
				_ = send(map[string]interface{}{"op": "ping"})
			}
		}
	}()
	defer close(stopPing)

	deadline := time.Now().Add(time.Duration(*secs) * time.Second)
	raw := 0
	for time.Now().Before(deadline) {
		conn.SetReadDeadline(deadline.Add(10 * time.Second))
		_, msg, err := conn.ReadMessage()
		if err != nil {
			fmt.Printf("\n[读取结束] %v\n", err)
			break
		}
		raw++

		var env map[string]interface{}
		if json.Unmarshal(msg, &env) != nil {
			fmt.Printf("  ← (非 JSON) %s\n", truncate(string(msg), 200))
			continue
		}

		op, _ := env["op"].(string)
		ch, _ := env["channel"].(string)

		switch op {
		case "pong":
			continue
		case "authed":
			fmt.Println("  ← [认证成功] authed")
			continue
		case "subscribed":
			if s, ok := stats[ch]; ok {
				s.subscribed = true
			}
			fmt.Printf("  ← [订阅成功] %s  %s\n", ch, truncate(string(msg), 300))
			continue
		case "error":
			code, _ := env["code"].(string)
			if s, ok := stats[ch]; ok {
				s.errCode = code
				s.errRaw = truncate(string(msg), 400)
			}
			fmt.Printf("  ← [错误] channel=%s code=%s  %s\n", ch, code, truncate(string(msg), 400))
			continue
		}

		s, ok := stats[ch]
		if !ok {
			fmt.Printf("  ← (其他) %s\n", truncate(string(msg), 200))
			continue
		}
		now := time.Now()
		if s.msgs == 0 {
			s.first = now
			s.sample = truncate(string(msg), 500)
		} else {
			s.gaps = append(s.gaps, now.Sub(s.last).Seconds())
		}
		s.last = now
		s.msgs++
		if src1, ok := env["source"].(string); ok {
			s.sourceSeen[src1]++
		} else if p, ok := env["payload"].(map[string]interface{}); ok {
			if src2, ok := p["source"].(string); ok {
				s.sourceSeen[src2]++
			}
		}
		if p, ok := env["payload"].(map[string]interface{}); ok && s.msgs <= 3 {
			fmt.Printf("     payload: value=%v full=%v source=%v ts=%v snapshot=%v\n",
				p["value"], p["full_accuracy_value"], p["source"], p["timestamp"], p["snapshot"])
		}
		if s.msgs <= 3 {
			fmt.Printf("  ← [%s #%d] %s\n", ch, s.msgs, truncate(string(msg), 300))
		}
	}

	fmt.Printf("\n════════ 结论 ════════\n总帧数: %d\n\n", raw)
	names := make([]string, 0, len(stats))
	for k := range stats {
		names = append(names, k)
	}
	sort.Strings(names)
	for _, n := range names {
		s := stats[n]
		fmt.Printf("── %s\n", s.name)
		fmt.Printf("   订阅确认 : %v\n", s.subscribed)
		if s.errCode != "" || s.errRaw != "" {
			fmt.Printf("   错误     : code=%s  %s\n", s.errCode, s.errRaw)
		}
		fmt.Printf("   消息数   : %d\n", s.msgs)
		if s.msgs > 1 {
			sum := 0.0
			mn, mx := s.gaps[0], s.gaps[0]
			for _, g := range s.gaps {
				sum += g
				if g < mn {
					mn = g
				}
				if g > mx {
					mx = g
				}
			}
			fmt.Printf("   间隔(秒) : 均值=%.3f  最小=%.3f  最大=%.3f  （约 %.2f Hz）\n",
				sum/float64(len(s.gaps)), mn, mx, float64(len(s.gaps))/sum)
		}
		if len(s.sourceSeen) > 0 {
			fmt.Printf("   source   : %v\n", s.sourceSeen)
		}
		if s.sample != "" {
			fmt.Printf("   样本     : %s\n", s.sample)
		}
		fmt.Println()
	}

	fmt.Println("判读:")
	fmt.Println("  twap 有数据            → 路径 A 可行，免费拿到官方结算值，数据源问题解决")
	fmt.Println("  twap 报错、crypto 有数据 → 路径 B：用 Chainlink 现价自算 60 秒 TWAP（同源）")
	fmt.Println("  两个都报要 Chainlink key → 免费路径关闭，需评估 $150/月 或退回路径 C")
	fmt.Println("  -noauth 也能收到数据    → 频道未实际 gate，连 CLOB 凭证都不需要")
}

func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + "...(截断)"
}
