package api

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"testing"

	"Polymarket15MinsCryptoArbitrageTool/internal/database"
)

// Dummy credentials only. Never log header or environment values.
func TestControlPlaneOperationCode(t *testing.T) {
	for _, tc := range []struct {
		name, configured, supplied string
		want                       bool
	}{
		{"unset", "", "", false},
		{"unset_with_header", "", "test-only-control-code", false},
		{"whitespace", " \t", " \t", false},
		{"missing", "test-only-control-code", "", false},
		{"wrong", "test-only-control-code", "wrong-test-code", false},
		{"valid", "test-only-control-code", "test-only-control-code", true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			t.Setenv("OPERATION_CODE", tc.configured)
			if tc.name == "unset" || tc.name == "unset_with_header" {
				if err := os.Unsetenv("OPERATION_CODE"); err != nil {
					t.Fatal(err)
				}
			}
			called := false
			handler := RequireOperationCode(func(w http.ResponseWriter, r *http.Request) { called = true; w.WriteHeader(http.StatusNoContent) })
			req := httptest.NewRequest(http.MethodPost, "/", nil)
			req.Header.Set("X-Operation-Code", tc.supplied)
			rec := httptest.NewRecorder()
			handler(rec, req)
			if called != tc.want {
				t.Fatal("unexpected authorization result")
			}
			wantStatus := http.StatusUnauthorized
			if tc.want {
				wantStatus = http.StatusNoContent
			}
			if rec.Code != wantStatus {
				t.Fatalf("status=%d want=%d", rec.Code, wantStatus)
			}
		})
	}
}

func TestControlPlaneRoutes(t *testing.T) {
	if runControlPlaneTestProcess(t) {
		return
	}
	if database.GetDB() != nil || IsPatternStrategyRunning() {
		t.Fatal("isolated process must not contain an active database or pattern worker")
	}
	dir := t.TempDir()
	if err := database.InitDB(filepath.Join(dir, "trades.db")); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { database.CloseDB() })
	sqlDB := database.GetDB()
	if _, err := sqlDB.Exec(`INSERT INTO simulation_trades (market_slug,side,price,amount,cost) VALUES ('test-market','UP',0.5,2,1)`); err != nil {
		t.Fatal(err)
	}
	configPath := filepath.Join(dir, "config.yaml")
	originalFile := []byte("groups:\n  - id: file-sentinel\n")
	if err := os.WriteFile(configPath, originalFile, 0600); err != nil {
		t.Fatal(err)
	}
	// Preserve globals and use a fake running simulation. This makes an accidental
	// start harmless and an accidental stop observable without any trading worker.
	oldConfigs, oldPath, oldInitialized, oldBase := globalConfigs, configFilePath, configInitialized, defaultBaseConfig
	oldRunning, oldStop, oldDone := isSimRunning, simStopChan, simDoneChan
	oldEnableMainStrategy := enableMainStrategy
	oldAPIDB := db
	t.Setenv("ENABLE_MAIN_STRATEGY", "false")
	// Registered before restoration: LIFO runs this check after restoration,
	// and before closing the disposable database.
	t.Cleanup(func() {
		if !reflect.DeepEqual(globalConfigs, oldConfigs) || configFilePath != oldPath || configInitialized != oldInitialized || !reflect.DeepEqual(defaultBaseConfig, oldBase) ||
			isSimRunning != oldRunning || simStopChan != oldStop || simDoneChan != oldDone || enableMainStrategy != oldEnableMainStrategy || db != oldAPIDB {
			t.Error("control-plane test globals were not restored")
		} else {
			t.Log("restored configuration, strategy flag/channels and API database reference")
		}
	})
	globalConfigs = []StrategyConfig{{ID: "memory-sentinel"}}
	configFilePath, configInitialized = configPath, true
	isSimRunning, simStopChan, simDoneChan = true, make(chan struct{}), make(chan struct{})
	close(simDoneChan)
	t.Cleanup(func() {
		globalConfigsMu.Lock()
		globalConfigs, configFilePath, configInitialized, defaultBaseConfig = oldConfigs, oldPath, oldInitialized, oldBase
		globalConfigsMu.Unlock()
		simMu.Lock()
		enableMainStrategy = oldEnableMainStrategy
		isSimRunning, simStopChan, simDoneChan = oldRunning, oldStop, oldDone
		simMu.Unlock()
		SetDatabase(oldAPIDB)
	})
	baseline := append([]StrategyConfig(nil), globalConfigs...)
	mux := http.NewServeMux()
	RegisterRoutes(mux)
	request := func(method, path, code string, body []byte) *httptest.ResponseRecorder {
		req := httptest.NewRequest(method, path, bytes.NewReader(body))
		req.Header.Set("X-Operation-Code", code)
		rec := httptest.NewRecorder()
		mux.ServeHTTP(rec, req)
		return rec
	}
	writes := []struct{ method, path string }{
		{"DELETE", "/api/v1/trades"},
		{"PUT", "/api/v1/config"},
		{"POST", "/api/v1/config/reload"},
	}
	// Start/stop mutate state regardless of HTTP method, including GET/HEAD.
	for _, path := range []string{"/api/v1/sim-copy-trading?type=2", "/api/v1/sim-stop-trading"} {
		for _, method := range []string{"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"} {
			writes = append(writes, struct{ method, path string }{method, path})
		}
	}
	for _, auth := range []struct{ name, configured, supplied string }{
		{"unconfigured", "", ""}, {"unconfigured_header", "", "test-only-control-code"},
		{"missing", "test-only-control-code", ""}, {"wrong", "test-only-control-code", "wrong-test-code"},
	} {
		t.Run(auth.name, func(t *testing.T) {
			t.Setenv("OPERATION_CODE", auth.configured)
			for _, endpoint := range writes {
				rec := request(endpoint.method, endpoint.path, auth.supplied, []byte(`{"groups":[{"id":"changed"}]}`))
				if rec.Code != http.StatusUnauthorized {
					t.Fatalf("%s %s status=%d", endpoint.method, endpoint.path, rec.Code)
				}
				var count int
				if err := sqlDB.QueryRow("SELECT COUNT(*) FROM simulation_trades").Scan(&count); err != nil {
					t.Fatal(err)
				}
				if count != 1 {
					t.Fatal("unauthorized request changed database")
				}
				gotFile, err := os.ReadFile(configPath)
				if err != nil {
					t.Fatal(err)
				}
				if !bytes.Equal(gotFile, originalFile) || !reflect.DeepEqual(globalConfigs, baseline) || !isSimRunning {
					t.Fatal("unauthorized request changed application/config state")
				}
				select {
				case <-simStopChan:
					t.Fatal("unauthorized request signalled stop")
				default:
				}
			}
		})
	}
	t.Setenv("OPERATION_CODE", "")
	for _, path := range []string{"/api/v1/config", "/api/v1/sim-stats"} {
		rec := request("GET", path, "", nil)
		var result map[string]interface{}
		if rec.Code != http.StatusOK || json.Unmarshal(rec.Body.Bytes(), &result) != nil || result["success"] != true {
			t.Fatalf("read-only route failed: %s", path)
		}
	}
	t.Setenv("OPERATION_CODE", "test-only-control-code")
	if rec := request("DELETE", "/api/v1/trades", "test-only-control-code", nil); rec.Code != http.StatusOK {
		t.Fatalf("authorized delete status=%d", rec.Code)
	}
	var count int
	if err := sqlDB.QueryRow("SELECT COUNT(*) FROM simulation_trades").Scan(&count); err != nil || count != 0 {
		t.Fatal("authorized delete did not clear temporary database")
	}
	// Check successful authentication on every other route without starting workers.
	for _, endpoint := range []struct {
		method, path string
		want         int
	}{
		{"GET", "/api/v1/sim-copy-trading", http.StatusBadRequest}, // Missing type: no worker.
		{"GET", "/api/v1/sim-stop-trading", http.StatusOK},         // Fake worker only.
		{"PUT", "/api/v1/config", http.StatusOK},
		{"POST", "/api/v1/config/reload", http.StatusOK},
	} {
		rec := request(endpoint.method, endpoint.path, "test-only-control-code", []byte(`{"groups":[{"id":"authorized-test"}]}`))
		if rec.Code != endpoint.want {
			t.Fatalf("authorized %s %s status=%d", endpoint.method, endpoint.path, rec.Code)
		}
	}
}

// Database.InitDB owns a package-private singleton with no restoration API.
// Run DB-owning cases in disposable test processes so no closed DB handle or
// strategy/configuration state can leak into other tests, including -count runs.
func runControlPlaneTestProcess(t *testing.T) bool {
	t.Helper()
	if os.Getenv("CONTROL_PLANE_TEST_CHILD") == t.Name() {
		return false
	}
	cmd := exec.Command(os.Args[0], "-test.run=^"+t.Name()+"$", "-test.v")
	// Do not forward real credentials or application configuration to the child.
	cmd.Env = []string{"CONTROL_PLANE_TEST_CHILD=" + t.Name(), "PATH=" + os.Getenv("PATH"), "TMPDIR=" + os.TempDir()}
	if os.Getenv("CONTROL_PLANE_FRONTEND_HTTP") == "1" {
		cmd.Env = append(cmd.Env, "CONTROL_PLANE_FRONTEND_HTTP=1")
	}
	output, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("isolated test failed: %v\n%s", err, output)
	}
	t.Logf("isolated test output:\n%s", output)
	return true
}
