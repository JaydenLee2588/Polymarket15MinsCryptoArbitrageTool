package api

import (
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"Polymarket15MinsCryptoArbitrageTool/internal/database"
)

func TestControlPlaneFrontendHTTP(t *testing.T) {
	if os.Getenv("CONTROL_PLANE_FRONTEND_HTTP") != "1" {
		t.Skip("opt-in Node.js HTTP integration: set CONTROL_PLANE_FRONTEND_HTTP=1")
	}
	if runControlPlaneTestProcess(t) {
		return
	}
	node, err := exec.LookPath("node")
	if err != nil {
		t.Fatal("BLOCKED: Node.js is required for frontend contract / HTTP integration")
	}
	if database.GetDB() != nil {
		t.Fatal("isolated process must not have an existing database")
	}
	if err := database.InitDB(filepath.Join(t.TempDir(), "trades.db")); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { database.CloseDB() })
	oldConfigs, oldInitialized := globalConfigs, configInitialized
	globalConfigs, configInitialized = []StrategyConfig{}, true
	t.Cleanup(func() { globalConfigs, configInitialized = oldConfigs, oldInitialized })
	page, err := os.ReadFile("../front/api-test.html")
	if err != nil {
		t.Fatal(err)
	}
	mux := http.NewServeMux()
	RegisterRoutes(mux)
	mux.HandleFunc("/api-test.html", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(page)
	})
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	server := httptest.NewUnstartedServer(mux)
	server.Listener = listener
	server.Start()
	t.Cleanup(server.Close) // Stop HTTP before restoring globals or closing DB.
	for _, mode := range []string{"unconfigured", "configured"} {
		t.Run(mode, func(t *testing.T) {
			t.Setenv("OPERATION_CODE", "")
			if mode == "configured" {
				t.Setenv("OPERATION_CODE", "test-only-control-code")
			}
			if _, err := database.GetDB().Exec(`DELETE FROM simulation_trades; INSERT INTO simulation_trades (market_slug,side,price,amount,cost,final_resolution) VALUES ('temporary-test','UP',0.5,2,1,'UP')`); err != nil {
				t.Fatal(err)
			}
			cmd := exec.Command(node, "testdata/control_plane_frontend.cjs", server.URL, mode)
			cmd.Env = []string{"PATH=" + os.Getenv("PATH"), "TMPDIR=" + os.TempDir()}
			output, err := cmd.CombinedOutput()
			if err != nil {
				t.Fatalf("frontend HTTP test: %v\n%s", err, output)
			}
			t.Logf("%s", output)
			var count int
			if err := database.GetDB().QueryRow("SELECT COUNT(*) FROM simulation_trades").Scan(&count); err != nil {
				t.Fatal(err)
			}
			want := 1
			if mode == "configured" {
				want = 0
			}
			if count != want {
				t.Fatal("unexpected temporary DB row count")
			}
		})
	}
}
