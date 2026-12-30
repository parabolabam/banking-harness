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
	"go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

// Prices are USD per million tokens. A nil CachedInput bills cached tokens
// at the full input rate.
type Prices struct {
	Input, Output float64
	CachedInput   *float64
}

type Config struct {
	// InitialHistory is a complete transcript supplied by trusted startup code.
	// It applies to every session. Use a separate server for each private history.
	InitialHistory                           []json.RawMessage
	Tracer                                   trace.Tracer // Optional metadata-only execution traces.
	ResolveContext                           Resolver
	Provider                                 Provider
	MaxSessions, MaxIterations, MaxToolCalls int
	MaxToolCorrections                       int // Extra attempts to correct a rejected call per turn. Zero disables feedback.
	IdleTimeout, Timeout                     time.Duration
	Now                                      func() time.Time
	Prices                                   *Prices
}

type Server struct {
	v1.UnimplementedAgentServer
	cfg      Config
	tools    map[string]registered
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
	spans       executionTrace
	snapshot    Execution
	id          string
	deadline    time.Time
	pending     string
	calls       map[string]bool
	iterations  int
	corrections int
	items       []json.RawMessage
	tokens      Tokens
	cached      int64
	incomplete  bool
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
		if rates.CachedInput != nil {
			cached := *rates.CachedInput
			if !(cached >= 0 && cached <= rates.Input) {
				return nil, errors.New("invalid cached input price")
			}
			rates.CachedInput = &cached
		}
		c.Prices = &rates
	}
	c.InitialHistory = append([]json.RawMessage(nil), c.InitialHistory...)
	for i, item := range c.InitialHistory {
		var object map[string]json.RawMessage
		if json.Unmarshal(item, &object) != nil || len(object) == 0 {
			return nil, errors.New("invalid initial history item")
		}
		c.InitialHistory[i] = append(json.RawMessage(nil), item...)
	}
	p := &c.Provider
	if c.MaxToolCorrections < 0 || p.MaxOutputTokens < 0 || p.MaxRequestBytes < 0 || p.MaxRetries < 0 || p.MaxOutputRetries < 0 {
		return nil, errors.New("optional limits cannot be negative")
	}
	u, err := url.Parse(p.Endpoint)
	if err != nil || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || !strings.HasSuffix(u.Path, "/v1/responses") || strings.TrimSpace(p.Model) == "" {
		return nil, errors.New("model and full /v1/responses endpoint required")
	}
	local := u.Hostname() == "localhost" || net.ParseIP(u.Hostname()).IsLoopback()
	if u.Scheme != "https" && !(u.Scheme == "http" && local && p.APIKey == "") {
		return nil, errors.New("HTTPS required except for credential-free loopback")
	}
	p.Tools = append([]Tool(nil), p.Tools...)
	for i := range p.Tools {
		p.Tools[i].Parameters = append(json.RawMessage(nil), p.Tools[i].Parameters...)
	}
	tools, err := register(p.Tools)
	if err != nil {
		return nil, err
	}
	return &Server{cfg: c, tools: tools, sessions: make(map[string]*session)}, nil
}

// acquire grants one RPC exclusive access to a session. Expiration is lazy
// and bounded by MaxSessions. Rejected continuations do not extend the TTL.
func (s *Server) acquire(req *v1.StepRequest) (*session, error) {
	if req == nil || req.Input == nil || (req.GetResult() == nil && strings.TrimSpace(req.GetMessage()) == "") {
		return nil, status.Error(codes.InvalidArgument, "message or tool result required")
	}
	s.mu.Lock()
	var expired []executionTrace
	defer func() {
		s.mu.Unlock()
		for _, spans := range expired {
			spans.finish("deadline")
		}
	}()
	now := s.cfg.Now()
	for id, c := range s.sessions {
		if c.busy || (c.turn != nil && now.Before(c.turn.deadline)) {
			continue // A pending tool call is active until its execution deadline.
		}
		if c.turn != nil && c.turn.spans.root != nil {
			expired = append(expired, c.turn.spans)
			c.turn.spans = executionTrace{}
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
		c = &session{id: rand.Text(), history: append([]json.RawMessage(nil), s.cfg.InitialHistory...)}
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
		if len(c.history) == len(s.cfg.InitialHistory) {
			delete(s.sessions, c.id)
		}
	}
}
