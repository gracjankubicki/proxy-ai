package openai

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/gin-gonic/gin"
	"github.com/gorilla/websocket"
	"github.com/router-for-me/CLIProxyAPI/v8/internal/config"
	"github.com/router-for-me/CLIProxyAPI/v8/internal/registry"
	runtimeexecutor "github.com/router-for-me/CLIProxyAPI/v8/internal/runtime/executor"
	"github.com/router-for-me/CLIProxyAPI/v8/sdk/api/handlers"
	coreauth "github.com/router-for-me/CLIProxyAPI/v8/sdk/cliproxy/auth"
	"github.com/tidwall/gjson"
)

// A response.interrupt for an unknown id, sent as soon as the client saw the
// terminal event, gets exactly one reply (an error), is never written upstream,
// and never produces a made-up response.incomplete.
func TestLateInterruptExactlyOneReply(t *testing.T) {
	for _, upstreamMode := range []string{"ws", "http"} {
		for _, terminal := range []string{"response.completed", "response.incomplete"} {
			t.Run(upstreamMode+"_"+terminal, func(t *testing.T) {
				gin.SetMode(gin.TestMode)
				terminalJSON := fmt.Sprintf(`{"type":%q,"response":{"id":"r1","status":"completed","output":[]}}`, terminal)
				release := make(chan struct{})
				interrupts := make(chan string, 8)
				var httpCalls atomic.Int32
				upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
					if strings.EqualFold(r.Header.Get("Upgrade"), "websocket") {
						conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
						if err != nil {
							return
						}
						defer func() { _ = conn.Close() }()
						first := true
						for {
							_, msg, err := conn.ReadMessage()
							if err != nil {
								return
							}
							switch gjson.GetBytes(msg, "type").String() {
							case "response.interrupt":
								interrupts <- string(msg)
							case "response.create":
								if first {
									first = false
									_ = conn.WriteMessage(websocket.TextMessage, []byte(`{"type":"response.created","response":{"id":"r1"}}`))
									_ = conn.WriteMessage(websocket.TextMessage, []byte(terminalJSON))
								} else {
									_ = conn.WriteMessage(websocket.TextMessage, []byte(`{"type":"response.created","response":{"id":"r2"}}`))
									_ = conn.WriteMessage(websocket.TextMessage, []byte(`{"type":"response.completed","response":{"id":"r2","status":"completed","output":[]}}`))
								}
							}
						}
					}
					w.Header().Set("Content-Type", "text/event-stream")
					if httpCalls.Add(1) == 1 {
						fmt.Fprintf(w, "data: {\"type\":\"response.created\",\"response\":{\"id\":\"r1\"}}\n\ndata: %s\n\n", terminalJSON)
						w.(http.Flusher).Flush()
						select { // keep the stream open: the local-interrupt window
						case <-release:
						case <-r.Context().Done():
						}
						return
					}
					fmt.Fprint(w, "data: {\"type\":\"response.created\",\"response\":{\"id\":\"r2\"}}\n\ndata: {\"type\":\"response.completed\",\"response\":{\"id\":\"r2\",\"status\":\"completed\",\"output\":[]}}\n\n")
				}))
				defer upstream.Close()
				defer func() {
					select {
					case <-release:
					default:
						close(release)
					}
				}()
				cfg := &config.Config{}
				manager := coreauth.NewManager(nil, nil, nil)
				manager.SetConfig(cfg)
				manager.RegisterExecutor(runtimeexecutor.NewCodexAutoExecutor(cfg))
				authID, model := "lateint-matrix-"+t.Name(), "lateint-matrix-model-"+upstreamMode+terminal
				if _, err := manager.Register(context.Background(), &coreauth.Auth{
					ID: authID, Provider: "codex", Status: coreauth.StatusActive,
					Attributes: map[string]string{"api_key": "k", "base_url": upstream.URL, "websockets": fmt.Sprint(upstreamMode == "ws")},
				}); err != nil {
					t.Fatal(err)
				}
				registry.GetGlobalRegistry().RegisterClient(authID, "codex", []*registry.ModelInfo{{ID: model}})
				defer registry.GetGlobalRegistry().UnregisterClient(authID)
				handler := NewOpenAIResponsesAPIHandler(handlers.NewBaseAPIHandlers(&cfg.SDKConfig, manager))
				router := gin.New()
				router.GET("/v1/responses", handler.ResponsesWebsocket)
				downstream := httptest.NewServer(router)
				defer downstream.Close()
				client, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(downstream.URL, "http")+"/v1/responses", nil)
				if err != nil {
					t.Fatal(err)
				}
				defer func() { _ = client.Close() }()
				read := func(d time.Duration) (string, string, bool) {
					_ = client.SetReadDeadline(time.Now().Add(d))
					_, p, err := client.ReadMessage()
					if err != nil {
						return "", "", false
					}
					return gjson.GetBytes(p, "type").String(), gjson.GetBytes(p, "response.id").String(), true
				}
				send := func(s string) {
					if err := client.WriteMessage(websocket.TextMessage, []byte(s)); err != nil {
						t.Fatal(err)
					}
				}
				send(fmt.Sprintf(`{"type":"response.create","model":%q,"input":[]}`, model))
				if ev, id, ok := read(5 * time.Second); !ok || ev != "response.created" || id != "r1" {
					t.Fatalf("want created r1, got %q %q %v", ev, id, ok)
				}
				if ev, _, ok := read(5 * time.Second); !ok || ev != terminal {
					t.Fatalf("want %s, got %q %v", terminal, ev, ok)
				}
				send(`{"type":"response.interrupt","response_id":"unknown"}`)
				ev, id, ok := read(2 * time.Second)
				if !ok {
					select {
					case got := <-interrupts:
						t.Fatalf("late interrupt got no reply; it was written to the upstream socket: %s", got)
					case <-time.After(time.Second):
						t.Fatal("late interrupt got no reply and did not reach upstream")
					}
				}
				if ev != "error" {
					t.Fatalf("late interrupt reply = %s (id %q), want error", ev, id)
				}
				select {
				case got := <-interrupts:
					t.Fatalf("late interrupt reached upstream: %s", got)
				default:
				}
				// Anything else the interrupt produced shows up before the next turn's created.
				close(release)
				send(fmt.Sprintf(`{"type":"response.create","model":%q,"previous_response_id":"r1","input":[]}`, model))
				for {
					ev, id, ok := read(5 * time.Second)
					if !ok {
						t.Fatal("next create got no response.created")
					}
					if ev == "response.created" && id == "r2" {
						break
					}
					t.Fatalf("extra frame after the single reply: %s %s", ev, id)
				}
			})
		}
	}
}

