package main

import (
	"context"
	"log"
	"net"
	"os"
	"os/signal"
	"syscall"
	"time"

	"google.golang.org/grpc"
	"google.golang.org/grpc/health"
	pb "google.golang.org/grpc/health/grpc_health_v1"
)

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	listener, err := net.Listen("tcp", ":50051")
	if err != nil {
		log.Fatal(err)
	}

	server := grpc.NewServer()
	if err := registerAgent(server, os.Getenv); err != nil {
		log.Fatal(err)
	}
	status := health.NewServer()
	pb.RegisterHealthServer(server, status)
	done := make(chan error, 1)
	go func() { done <- server.Serve(listener) }()
	log.Printf("gRPC listening on %s", listener.Addr())

	select {
	case err := <-done:
		if err != nil {
			log.Fatal(err)
		}
	case <-ctx.Done():
		status.Shutdown()
		// Long-lived health watches must not block container termination.
		timer := time.AfterFunc(5*time.Second, server.Stop)
		defer timer.Stop()
		server.GracefulStop()
	}
}
