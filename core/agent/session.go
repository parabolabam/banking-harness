// Package agent owns conversation state for a single harness process.
package agent

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"math"
	"net"
	"net/url"
	"strings"
	"sync"
	"time"

	v1 "github.com/parabolabam/banking-harness/core/api/v1"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

type Prices struct{ Input, Output float64 } // USD per million tokens

type Config struct {
	Provider                                 Provider
	MaxSessions, MaxIterations, MaxToolCalls int
	IdleTimeout, Timeout                     time.Duration
	Now                                      func() time.Time
	Prices                                   *Prices
}

type Server struct {
	v1.UnimplementedAgentServer
	cfg      Config
	mu       sync.Mutex // protects membership, busy and idle timestamps; never held for inference
	sessions map[string]*session
}

type session struct {
	id      string
	busy    bool
	lastUse time.Time
	history []json.RawMessage
	turn    *turn
}

type turn struct {
	id         string
	deadline   time.Time
	pending    string
	calls      map[string]bool
	iterations int
	items      []json.RawMessage
	tokens     Tokens
	incomplete bool
}

func New(c Config) (*Server, error) {
	if c.Now == nil {
		c.Now = time.Now
	}
	if c.MaxSessions == 0 {
		c.MaxSessions = 100
	}
	if c.MaxIterations == 0 {
		c.MaxIterations = 20
	}
	if c.MaxToolCalls == 0 {
		c.MaxToolCalls = 50
	}
	if c.IdleTimeout == 0 {
		c.IdleTimeout = 30 * time.Minute
	}
	if c.Timeout == 0 {
		c.Timeout = time.Minute
	}
	if c.MaxSessions < 1 || c.MaxIterations < 1 || c.MaxToolCalls < 1 || c.IdleTimeout < 0 || c.Timeout < 0 {
		return nil, errors.New("limits must be positive")
	}
	if c.Prices != nil {
		rates := *c.Prices
		if rates.Input < 0 || rates.Output < 0 || math.IsNaN(rates.Input+rates.Output) || math.IsInf(rates.Input+rates.Output, 0) {
			return nil, errors.New("invalid prices")
		}
		c.Prices = &rates
	}
	p := &c.Provider
	u, err := url.Parse(p.Endpoint)
	if err != nil || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || !strings.HasSuffix(u.Path, "/v1/responses") || strings.TrimSpace(p.Model) == "" {
		return nil, errors.New("model and full /v1/responses endpoint required")
	}
	local := u.Hostname() == "localhost" || net.ParseIP(u.Hostname()).IsLoopback()
	if u.Scheme != "https" && !(u.Scheme == "http" && local && p.APIKey == "") {
		return nil, errors.New("HTTPS required except for credential-free loopback")
	}
	names := map[string]bool{}
	tools := make([]Tool, len(p.Tools))
	for i, t := range p.Tools {
		var schema struct{ Type string }
		if strings.TrimSpace(t.Name) == "" || names[t.Name] || t.Validate == nil || json.Unmarshal(t.Parameters, &schema) != nil || schema.Type != "object" {
			return nil, errors.New("each read-only tool requires a unique name, object schema and validator")
		}
		names[t.Name] = true
		t.Parameters = append(json.RawMessage(nil), t.Parameters...)
		tools[i] = t
	}
	p.Tools = tools
	return &Server{cfg: c, sessions: make(map[string]*session)}, nil
}

// acquire grants one RPC exclusive access to a session. Expiration is lazy
// and bounded by MaxSessions. Rejected continuations do not extend the TTL.
func (s *Server) acquire(req *v1.StepRequest) (*session, error) {
	if req == nil || req.Input == nil || (req.GetResult() == nil && strings.TrimSpace(req.GetMessage()) == "") {
		return nil, status.Error(codes.InvalidArgument, "message or tool result required")
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	now := s.cfg.Now()
	for id, c := range s.sessions {
		if c.busy || (c.turn != nil && now.Before(c.turn.deadline)) {
			continue // A pending tool call is active until its execution deadline.
		}
		if now.Sub(c.lastUse) >= s.cfg.IdleTimeout {
			delete(s.sessions, id)
		}
	}
	c := s.sessions[req.ConversationId]
	if req.ConversationId == "" {
		if req.ExecutionId != "" || req.GetResult() != nil {
			return nil, status.Error(codes.InvalidArgument, "start with a user message")
		}
		if len(s.sessions) >= s.cfg.MaxSessions {
			return nil, status.Error(codes.ResourceExhausted, "session capacity reached")
		}
		c = &session{id: rand.Text()}
		s.sessions[c.id] = c
	}
	if c == nil {
		return nil, status.Error(codes.NotFound, "unknown conversation")
	}
	if c.busy {
		return nil, status.Error(codes.Aborted, "conversation busy")
	}
	if r := req.GetResult(); r != nil {
		if c.turn == nil || req.ExecutionId != c.turn.id || r.CallId != c.turn.pending {
			return nil, status.Error(codes.FailedPrecondition, "unexpected tool result")
		}
	} else {
		if req.ExecutionId != "" {
			return nil, status.Error(codes.InvalidArgument, "execution ID only valid for tool results")
		}
		if c.turn != nil && now.Before(c.turn.deadline) {
			return nil, status.Error(codes.FailedPrecondition, "tool result pending")
		}
		c.turn = &turn{id: rand.Text(), deadline: now.Add(s.cfg.Timeout), calls: map[string]bool{}}
	}
	c.busy = true
	return c, nil
}

func (s *Server) release(c *session, abandon bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	c.busy = false
	c.lastUse = s.cfg.Now()
	if abandon {
		c.turn = nil
		if len(c.history) == 0 {
			delete(s.sessions, c.id)
		}
	}
}
