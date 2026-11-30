package main

import (
	"net"
	"os"
	"testing"
)

func TestControlPlaneListenAddress(t *testing.T) {
	t.Setenv("HOST", "")
	if err := os.Unsetenv("HOST"); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PORT", "")
	if httpListenAddress() != "127.0.0.1:8090" {
		t.Fatal("unexpected default port")
	}
	t.Setenv("PORT", "0")
	addr := httpListenAddress()
	if addr != "127.0.0.1:0" {
		t.Fatalf("unexpected default address: %s", addr)
	}
	listener, err := net.Listen("tcp", addr)
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	if !listener.Addr().(*net.TCPAddr).IP.IsLoopback() {
		t.Fatal("listener is not loopback")
	}
	t.Setenv("HOST", "")
	if httpListenAddress() != "127.0.0.1:0" {
		t.Fatal("empty HOST must use loopback")
	}
	t.Setenv("HOST", "192.0.2.1") // Documentation-only address; do not bind it.
	if httpListenAddress() != "192.0.2.1:0" {
		t.Fatal("explicit HOST was not preserved")
	}
}
