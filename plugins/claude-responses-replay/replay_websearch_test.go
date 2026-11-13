package main

import (
	"strings"
	"testing"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginapi"
	"github.com/tidwall/gjson"
)

// Codex przechowuje web_search_call wylacznie jako id/status/action, wiec wyniki
// wyszukiwania nie wracaja w kolejnych turach. Translator odtwarza wtedy
// web_search_tool_result z pustym content i bez caller. Ponizsze zadania maja
// dokladnie ten ksztalt; przed poprawka pierwszy scenariusz konczyl sie lokalnym
// 400 (odtworzone 2026-09-29 12:45:26), a drugi wysylal Claude puste wyniki.

const webSearchLoopContent = `[` +
	`{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},` +
	`{"type":"server_tool_use","id":"srvtoolu_ws1","name":"web_search","input":{"query":"meta ads"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_ws1","caller":{"type":"direct"},"content":[` +
	`{"type":"web_search_result","url":"https://a.example","title":"A","encrypted_content":"enc-a","page_age":null},` +
	`{"type":"web_search_result","url":"https://b.example","title":"B","encrypted_content":"enc-b"}]},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]`

const webSearchTextContent = `[` +
	`{"type":"server_tool_use","id":"srvtoolu_ws2","name":"web_search","input":{"query":"google ads"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_ws2","caller":{"type":"direct"},"content":[` +
	`{"type":"web_search_result","url":"https://c.example","title":"C","encrypted_content":"enc-c"}]},` +
	`{"type":"text","text":"Wynik A","citations":[{"type":"web_search_result_location","url":"https://c.example","encrypted_index":"idx-c"}]},` +
	`{"type":"text","text":" i B."}]`

func warmWithContent(t *testing.T, r *replayRuntime, requestID, content string) {
	t.Helper()
	if prepared := r.prepare(replayRequest(requestID, testAuth, false, false)); !prepared.Handled || prepared.Terminate {
		t.Fatalf("warm prepare = %#v", prepared)
	}
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(`{"content":` + content + `}`)})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: requestID, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
}

func TestReplayRestoresWebSearchBlocksDroppedByCodexInToolLoop(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-ws-loop", webSearchLoopContent)

	req := replayRequest("ws-loop", testAuth, true, false)
	req.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"assistant","content":[` +
		`{"type":"server_tool_use","id":"srvtoolu_ws1","name":"web_search","input":{"query":"meta ads"}},` +
		`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_ws1","content":[]},` +
		`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]},` +
		`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`)
	got := r.prepare(req)
	if got.Terminate {
		t.Fatalf("prepare terminated with %d: %s", got.StatusCode, got.ResponseBody)
	}
	result := gjson.GetBytes(got.Body, "messages.0.content.2")
	if result.Get("type").String() != "web_search_tool_result" || result.Get("caller.type").String() != "direct" {
		t.Fatalf("web search result not restored verbatim: %s", result.Raw)
	}
	if result.Get("content.#").Int() != 2 || result.Get("content.1.encrypted_content").String() != "enc-b" {
		t.Fatalf("restored results = %s", result.Get("content").Raw)
	}
	if gjson.GetBytes(got.Body, "messages.0.content.0.signature").String() != testSignature {
		t.Fatal("signed thinking not restored alongside web search blocks")
	}
}

func TestReplayRestoresWebSearchTextTurnAndClearsItAfterUpstreamRejection(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-ws-text", webSearchTextContent)

	next := func(requestID string) pluginapi.ReasoningReplayPrepareRequest {
		req := replayRequest(requestID, testAuth, false, false)
		req.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[` +
			`{"role":"user","content":"szukaj"},` +
			`{"role":"assistant","content":[` +
			`{"type":"server_tool_use","id":"srvtoolu_ws2","name":"web_search","input":{"query":"google ads"}},` +
			`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_ws2","content":[]},` +
			`{"type":"text","text":"Wynik A i B."}]},` +
			`{"role":"user","content":"dalej"}]}`)
		return req
	}

	got := r.prepare(next("ws-text"))
	if got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	assistant := gjson.GetBytes(got.Body, "messages.1.content")
	if assistant.Get("1.content.0.encrypted_content").String() != "enc-c" {
		t.Fatalf("search results not restored: %s", assistant.Raw)
	}
	if assistant.Get("2.citations.0.encrypted_index").String() != "idx-c" {
		t.Fatalf("cited text blocks not restored: %s", assistant.Raw)
	}

	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "ws-text", Outcome: pluginapi.ReasoningReplayOutcomeFailed, StatusCode: 400}); err != nil {
		t.Fatal(err)
	}
	after := r.prepare(next("ws-text-after"))
	if gjson.GetBytes(after.Body, "messages.1.content.1.content.#").Int() != 0 {
		t.Fatalf("rejected restore survived: %s", after.Body)
	}
}

func TestReplayDoesNotLendWebSearchResultsToAnotherSearch(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-ws-other", webSearchTextContent)

	req := replayRequest("ws-other", testAuth, false, false)
	req.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"assistant","content":[` +
		`{"type":"server_tool_use","id":"srvtoolu_other","name":"web_search","input":{"query":"google ads"}},` +
		`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_other","content":[]},` +
		`{"type":"text","text":"Wynik A i B."}]},{"role":"user","content":"dalej"}]}`)
	got := r.prepare(req)
	if got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	if gjson.GetBytes(got.Body, "messages.0.content.1.content.#").Int() != 0 {
		t.Fatalf("results of another search were substituted: %s", got.Body)
	}
}

// Ksztalty zmierzone 2026-10-05 w rozmowie 01a10bae (Opus 5.5, bledy 13:14:53 i
// 13:15:47). Claude zwraca bloki wyszukiwania w swojej kolejnosci, a Codex
// przechowuje je jako osobne web_search_call w kolejnosci zakonczenia, wiec
// translator odtwarza inny uklad tej samej tury.

// A: dwa rownolegle wyszukiwania. Claude: stu,stu,wsr,wsr; translator: stu,wsr,stu,wsr.
const webSearchParallelContent = `[` +
	`{"type":"text","text":"Sprawdze."},` +
	`{"type":"server_tool_use","id":"srvtoolu_pa","name":"web_search","input":{"query":"a"}},` +
	`{"type":"server_tool_use","id":"srvtoolu_pb","name":"web_search","input":{"query":"b"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_pa","content":[{"type":"web_search_result","url":"https://a.example","title":"A","encrypted_content":"enc-pa"}]},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_pb","content":[{"type":"web_search_result","url":"https://b.example","title":"B","encrypted_content":"enc-pb"}]},` +
	`{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},` +
	`{"type":"text","text":"Dalej."},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]`

const webSearchParallelTranslated = `{"model":"claude-opus-5","messages":[{"role":"user","content":"hi"},{"role":"assistant","content":[` +
	`{"type":"text","text":"Sprawdze."},` +
	`{"type":"server_tool_use","id":"srvtoolu_pa","name":"web_search","input":{"query":"a"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_pa","content":[]},` +
	`{"type":"server_tool_use","id":"srvtoolu_pb","name":"web_search","input":{"query":"b"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_pb","content":[]},` +
	`{"type":"thinking","thinking":"summary","signature":"signed-thinking-one"},` +
	`{"type":"text","text":"Dalej."},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]},` +
	`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`

// B: wyszukiwanie i tool_use w jednej odpowiedzi, bez wyniku wyszukiwania.
// Claude: stu,tool_use; Codex finalizuje web_search_call po function_call, wiec
// translator daje tool_use,stu,wsr(pusty).
const webSearchWithToolContent = `[` +
	`{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},` +
	`{"type":"text","text":"Ponawiam."},` +
	`{"type":"server_tool_use","id":"srvtoolu_pc","name":"web_search","input":{"query":"c"}},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]`

const webSearchWithToolTranslated = `{"model":"claude-opus-5","messages":[{"role":"user","content":"hi"},{"role":"assistant","content":[` +
	`{"type":"thinking","thinking":"summary","signature":"signed-thinking-one"},` +
	`{"type":"text","text":"Ponawiam."},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}},` +
	`{"type":"server_tool_use","id":"srvtoolu_pc","name":"web_search","input":{"query":"c"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_pc","content":[]}]},` +
	`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`

func prepareAfterWarm(t *testing.T, cached, translated string) pluginapi.ReasoningReplayPrepareResponse {
	t.Helper()
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-search-order", cached)
	req := replayRequest("search-order", testAuth, true, false)
	req.TranslatedRequest = []byte(translated)
	return r.prepare(req)
}

func TestReplaySearchOrderParallelSearchesRestoreOriginalTurn(t *testing.T) {
	got := prepareAfterWarm(t, webSearchParallelContent, webSearchParallelTranslated)
	if got.Terminate {
		t.Fatalf("prepare terminated with %d: %s", got.StatusCode, got.ResponseBody)
	}
	assistant := gjson.GetBytes(got.Body, "messages.1.content")
	if !replayJSONEqual([]byte(assistant.Raw), []byte(webSearchParallelContent)) {
		t.Fatalf("original Claude turn not restored verbatim: %s", assistant.Raw)
	}
}

func TestReplaySearchOrderSearchWithToolUseRestoresOriginalTurn(t *testing.T) {
	got := prepareAfterWarm(t, webSearchWithToolContent, webSearchWithToolTranslated)
	if got.Terminate {
		t.Fatalf("prepare terminated with %d: %s", got.StatusCode, got.ResponseBody)
	}
	assistant := gjson.GetBytes(got.Body, "messages.1.content")
	if !replayJSONEqual([]byte(assistant.Raw), []byte(webSearchWithToolContent)) {
		t.Fatalf("original Claude turn not restored verbatim: %s", assistant.Raw)
	}
}

func TestReplaySearchOrderDifferentSearchSetDoesNotMatch(t *testing.T) {
	translated := strings.ReplaceAll(webSearchParallelTranslated, "srvtoolu_pb", "srvtoolu_other")
	got := prepareAfterWarm(t, webSearchParallelContent, translated)
	if !got.Terminate {
		t.Fatalf("turn with a different search set was restored: %s", got.Body)
	}
}

func TestReplaySearchOrderClientToolOrderStillMatters(t *testing.T) {
	cached := `[` +
		`{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},` +
		`{"type":"server_tool_use","id":"srvtoolu_pd","name":"web_search","input":{"query":"d"}},` +
		`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}},` +
		`{"type":"tool_use","id":"call_2","name":"lookup","input":{"q":2}}]`
	translated := `{"model":"claude-opus-5","messages":[{"role":"user","content":"hi"},{"role":"assistant","content":[` +
		`{"type":"thinking","thinking":"summary","signature":"signed-thinking-one"},` +
		`{"type":"tool_use","id":"call_2","name":"lookup","input":{"q":2}},` +
		`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}},` +
		`{"type":"server_tool_use","id":"srvtoolu_pd","name":"web_search","input":{"query":"d"}},` +
		`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_pd","content":[]}]},` +
		`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`
	got := prepareAfterWarm(t, cached, translated)
	if !got.Terminate {
		t.Fatalf("turn with reordered client tool calls was restored: %s", got.Body)
	}
}

// Zmierzone 2026-09-29 na zywym Opus 5.5: odpowiedz z cytowaniami przychodzi jako
// citations_delta, a akumulator porzucal cala ture (unknown-delta:citations_delta),
// gubiac takze podpisane thinking tej tury.
func TestStreamAccumulatorKeepsCitationsFromWebSearchTurn(t *testing.T) {
	accumulator := newStreamAccumulator()
	for _, event := range []string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"plan"}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"sig-ws"}}`,
		`data: {"type":"content_block_stop","index":0}`,
		`data: {"type":"content_block_start","index":1,"content_block":{"type":"server_tool_use","id":"srvtoolu_s1","name":"web_search","input":{}}}`,
		`data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\"query\":\"go\"}"}}`,
		`data: {"type":"content_block_stop","index":1}`,
		`data: {"type":"content_block_start","index":2,"content_block":{"type":"web_search_tool_result","tool_use_id":"srvtoolu_s1","caller":{"type":"direct"},"content":[{"type":"web_search_result","url":"https://go.dev","encrypted_content":"enc-go"}]}}`,
		`data: {"type":"content_block_stop","index":2}`,
		`data: {"type":"content_block_start","index":3,"content_block":{"type":"text","text":""}}`,
		`data: {"type":"content_block_delta","index":3,"delta":{"type":"text_delta","text":"Go 1.26"}}`,
		`data: {"type":"content_block_delta","index":3,"delta":{"type":"citations_delta","citation":{"type":"web_search_result_location","url":"https://go.dev","encrypted_index":"idx-go"}}}`,
		`data: {"type":"content_block_stop","index":3}`,
		`data: {"type":"content_block_start","index":4,"content_block":{"type":"tool_use","id":"call_s1","name":"save_note","input":{}}}`,
		`data: {"type":"content_block_delta","index":4,"delta":{"type":"input_json_delta","partial_json":"{\"note\":\"1.26\"}"}}`,
		`data: {"type":"content_block_stop","index":4}`,
		`data: {"type":"message_stop"}`,
	} {
		accumulator.observe([]byte(event))
	}
	content, complete := accumulator.content()
	if !complete {
		t.Fatalf("turn dropped: %s", accumulator.dropReason())
	}
	if got := gjson.GetBytes(content, "3.citations.0.encrypted_index").String(); got != "idx-go" {
		t.Fatalf("citations = %s", gjson.GetBytes(content, "3.citations").Raw)
	}
	if got := gjson.GetBytes(content, "3.text").String(); got != "Go 1.26" {
		t.Fatalf("text = %q", got)
	}
	if classifyReplayContent(content) != replayContentAppend {
		t.Fatalf("web search turn with signed thinking is not cached: %s", content)
	}
}
