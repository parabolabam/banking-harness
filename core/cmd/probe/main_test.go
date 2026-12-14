package main

import (
	"net"
	"testing"

	"google.golang.org/grpc"
	"google.golang.org/grpc/health"
	pb "google.golang.org/grpc/health/grpc_health_v1"
)

func TestProbe(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	address := listener.Addr().String()
	s := grpc.NewServer()
	h := health.NewServer()
	pb.RegisterHealthServer(s, h)
	go s.Serve(listener)
	defer s.Stop()
	if err := check(address); err != nil {
		t.Fatal(err)
	}
	h.Shutdown()
	if err := check(address); err == nil {
		t.Fatal("accepted NOT_SERVING")
	}
	s.Stop()
	if err := check(address); err == nil {
		t.Fatal("accepted unreachable endpoint")
	}
}
