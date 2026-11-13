package main

import (
	"strconv"
	"testing"

	"github.com/tidwall/gjson"
)

// Codex tool_search (upstream.claude.tool-search) dodaje do historii Responses
// pozycje tool_search_call i tool_search_output. Translator zamienia klientowe
// tool_search_call na zwykly tool_use, wiec podpisane thinking przed wyszukaniem
// nalezy do tego tool_use, a nie do pozniejszego function_call.

const (
	toolSearchSigA = "signed-thinking-search"
	toolSearchSigB = "signed-thinking-call"
)

const toolSearchTurnContent = `[` +
	`{"type":"thinking","thinking":"need a calendar tool","signature":"` + toolSearchSigA + `"},` +
	`{"type":"tool_use","id":"call_ts1","name":"tool_search","input":{"query":"calendar"}}]`

const toolSearchCallTurnContent = `[` +
	`{"type":"thinking","thinking":"create the event","signature":"` + toolSearchSigB + `"},` +
	`{"type":"tool_use","id":"call_2","name":"mcp__codex_apps__calendar_create_event","input":{"title":"Standup"}}]`

const toolSearchMixedTurnContent = `[` +
	`{"type":"thinking","thinking":"search and list","signature":"` + toolSearchSigA + `"},` +
	`{"type":"tool_use","id":"call_ts1","name":"tool_search","input":{"query":"calendar"}},` +
	`{"type":"tool_use","id":"call_3","name":"exec_command","input":{"cmd":"ls"}}]`

const toolSearchCallItem = `{"type":"tool_search_call","call_id":"call_ts1","status":"completed","execution":"client","arguments":{"query":"calendar"}}`
const toolSearchOutputItem = `{"type":"tool_search_output","call_id":"call_ts1","status":"completed","execution":"client","tools":[{"type":"function","name":"mcp__codex_apps__calendar_create_event","defer_loading":true,"parameters":{"type":"object"}}]}`

const toolSearchTranslatedSearchTurn = `{"role":"assistant","content":[{"type":"tool_use","id":"call_ts1","name":"tool_search","input":{"query":"calendar"}}]},` +
	`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_ts1","content":[{"type":"tool_reference","tool_name":"mcp__codex_apps__calendar_create_event"}]}]}`

func toolSearchPrepare(t *testing.T, r *replayRuntime, requestID, input, messages string) ([]byte, bool, int) {
	t.Helper()
	req := replayRequest(requestID, testAuth, true, false)
	req.OriginalRequest = []byte(`{"model":"claude-opus-5","input":[{"type":"message","role":"user","content":"create a calendar event"},` + input + `]}`)
	req.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"user","content":[{"type":"text","text":"create a calendar event"}]},` + messages + `]}`)
	got := r.prepare(req)
	return got.Body, got.Terminate, got.StatusCode
}

func assertThinkingBefore(t *testing.T, body []byte, message int, signature, toolID string) {
	t.Helper()
	content := gjson.GetBytes(body, "messages."+strconv.Itoa(message)+".content")
	parts := content.Array()
	if len(parts) < 2 {
		t.Fatalf("message %d content = %s", message, content.Raw)
	}
	if parts[0].Get("type").String() != "thinking" || parts[0].Get("signature").String() != signature {
		t.Fatalf("message %d first block = %s, want thinking %s", message, parts[0].Raw, signature)
	}
	if parts[1].Get("type").String() != "tool_use" || parts[1].Get("id").String() != toolID {
		t.Fatalf("message %d second block = %s, want tool_use %s", message, parts[1].Raw, toolID)
	}
}

// (a) myslenie -> tool_search_call -> tool_search_output -> kolejna tura.
func TestReplayToolSearchRestoresThinkingBeforeSearch(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-ts-a", toolSearchTurnContent)

	body, terminate, status := toolSearchPrepare(t, r, "ts-a",
		`{"type":"reasoning","encrypted_content":"`+toolSearchSigA+`","summary":[{"type":"summary_text","text":"s"}]},`+toolSearchCallItem+`,`+toolSearchOutputItem,
		toolSearchTranslatedSearchTurn)
	if terminate {
		t.Fatalf("prepare terminated with %d", status)
	}
	assertThinkingBefore(t, body, 1, toolSearchSigA, "call_ts1")
	if got := gjson.GetBytes(body, "messages.1.content.0.thinking").String(); got != "need a calendar tool" {
		t.Fatalf("restored thinking = %q", got)
	}
	if got := gjson.GetBytes(body, "messages.2.content.0.content.0.type").String(); got != "tool_reference" {
		t.Fatalf("tool_reference result changed: %s", gjson.GetBytes(body, "messages.2").Raw)
	}
}

// (b) wyszukanie, a w nastepnej odpowiedzi zwykle narzedzie z wlasnym thinking.
// Przed poprawka podpis wyszukania byl doklejany do function_call i tura
// konczyla sie lokalnym 400 (signature-not-in-cache).
func TestReplayToolSearchThenFunctionCallKeepsSignaturesPerTurn(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-ts-b1", toolSearchTurnContent)
	warmWithContent(t, r, "warm-ts-b2", toolSearchCallTurnContent)

	body, terminate, status := toolSearchPrepare(t, r, "ts-b",
		`{"type":"reasoning","encrypted_content":"`+toolSearchSigA+`","summary":[{"type":"summary_text","text":"s"}]},`+toolSearchCallItem+`,`+toolSearchOutputItem+`,`+
			`{"type":"reasoning","encrypted_content":"`+toolSearchSigB+`","summary":[{"type":"summary_text","text":"s"}]},`+
			`{"type":"function_call","call_id":"call_2","name":"mcp__codex_apps__calendar_create_event","arguments":"{\"title\":\"Standup\"}"},`+
			`{"type":"function_call_output","call_id":"call_2","output":"ok"}`,
		toolSearchTranslatedSearchTurn+`,`+
			`{"role":"assistant","content":[{"type":"tool_use","id":"call_2","name":"mcp__codex_apps__calendar_create_event","input":{"title":"Standup"}}]},`+
			`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_2","content":"ok"}]}`)
	if terminate {
		t.Fatalf("prepare terminated with %d", status)
	}
	assertThinkingBefore(t, body, 1, toolSearchSigA, "call_ts1")
	assertThinkingBefore(t, body, 3, toolSearchSigB, "call_2")
}

// (c) wyszukanie i zwykle narzedzie w jednej odpowiedzi.
func TestReplayToolSearchMixedCallsInOneResponse(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-ts-c", toolSearchMixedTurnContent)

	body, terminate, status := toolSearchPrepare(t, r, "ts-c",
		`{"type":"reasoning","encrypted_content":"`+toolSearchSigA+`","summary":[{"type":"summary_text","text":"s"}]},`+toolSearchCallItem+`,`+
			`{"type":"function_call","call_id":"call_3","name":"exec_command","arguments":"{\"cmd\":\"ls\"}"},`+
			toolSearchOutputItem+`,{"type":"function_call_output","call_id":"call_3","output":"ok"}`,
		`{"role":"assistant","content":[{"type":"tool_use","id":"call_ts1","name":"tool_search","input":{"query":"calendar"}},{"type":"tool_use","id":"call_3","name":"exec_command","input":{"cmd":"ls"}}]},`+
			`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_ts1","content":[{"type":"tool_reference","tool_name":"mcp__codex_apps__calendar_create_event"}]},{"type":"tool_result","tool_use_id":"call_3","content":"ok"}]}`)
	if terminate {
		t.Fatalf("prepare terminated with %d", status)
	}
	assertThinkingBefore(t, body, 1, toolSearchSigA, "call_ts1")
	if got := gjson.GetBytes(body, "messages.1.content.2.id").String(); got != "call_3" {
		t.Fatalf("block order changed: %s", gjson.GetBytes(body, "messages.1.content").Raw)
	}
}

// Brak cache dla tury z wyszukaniem musi konczyc sie dotychczasowym
// bezpiecznym odrzuceniem, a nie wyslaniem tool_use bez podpisanego thinking.
func TestReplayToolSearchWithoutCacheFailsClosed(t *testing.T) {
	r, _ := newTestRuntime(t)
	_, terminate, status := toolSearchPrepare(t, r, "ts-miss",
		`{"type":"reasoning","encrypted_content":"`+toolSearchSigA+`","summary":[{"type":"summary_text","text":"s"}]},`+toolSearchCallItem+`,`+toolSearchOutputItem,
		toolSearchTranslatedSearchTurn)
	if !terminate || status != 400 {
		t.Fatalf("terminate=%v status=%d, want fail-closed 400", terminate, status)
	}
}

// Serwerowe (hostowane) tool_search_call nie maja tool_use po stronie Claude,
// wiec nie moga tworzyc wymagania replay.
func TestExactReplayRequirementsIgnoresHostedToolSearch(t *testing.T) {
	original := []byte(`{"input":[{"type":"message","role":"user","content":"x"},` +
		`{"type":"reasoning","encrypted_content":"sig","summary":[{"type":"summary_text","text":"s"}]},` +
		`{"type":"tool_search_call","call_id":"call_h","status":"completed","execution":"server","arguments":{"query":"q"}},` +
		`{"type":"function_call","call_id":"call_f","name":"f","arguments":"{}"}]}`)
	requirements := exactReplayRequirements(original)
	if len(requirements) != 1 || requirements[0].toolCallID != "call_f" {
		t.Fatalf("requirements = %#v, want only call_f", requirements)
	}
}
