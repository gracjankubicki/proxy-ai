package main

import (
	"strings"
	"testing"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginapi"
	"github.com/tidwall/gjson"
)

// Odtworzenie zdarzenia z 2026-10-06 15:13 (rozmowa 01a08f9d): Claude wywolal
// web_search razem z exec_command, wiec Anthropic odlozyl wyszukiwanie, a jego
// wynik przyszedl jako pierwszy blok nastepnej odpowiedzi. Przed poprawka
// nastepna tura dawala lokalne 400 (signature-not-in-cache), a kolejna 400 od
// Anthropic "web_search tool use ... without a corresponding web_search_tool_result".

const deferredTurnN = `[` +
	`{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}},` +
	`{"type":"server_tool_use","id":"srvtoolu_d1","name":"web_search","input":{"query":"docs"}}]`

const deferredOrphanResult = `{"type":"web_search_tool_result","tool_use_id":"srvtoolu_d1","content":[` +
	`{"type":"web_search_result","url":"https://d.example","title":"D","encrypted_content":"enc-d"}]}`

const deferredTurnN1 = `[` + deferredOrphanResult + `,` +
	`{"type":"thinking","thinking":"second thought","signature":"signed-thinking-two"},` +
	`{"type":"tool_use","id":"call_2","name":"lookup","input":{"q":2}}]`

// translatedTurnN to uklad, jaki buduje translator z historii Codexa: Codex
// finalizuje web_search_call po function_call, a translator dokleja pusty wynik.
const translatedTurnN = `{"role":"assistant","content":[` +
	`{"type":"thinking","thinking":"summary one","signature":"signed-thinking-one"},` +
	`{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}},` +
	`{"type":"server_tool_use","id":"srvtoolu_d1","name":"web_search","input":{"query":"docs"}},` +
	`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_d1","content":[]}]}`

const deferredOriginalN = `{"type":"message","role":"user","content":"hi"},` +
	`{"type":"reasoning","encrypted_content":"signed-thinking-one","summary":[{"type":"summary_text","text":"summary one"}]},` +
	`{"type":"function_call","call_id":"call_1","name":"lookup","arguments":"{\"q\":1}"},` +
	`{"type":"web_search_call","id":"ws_srvtoolu_d1","status":"completed","action":{"type":"search","query":"docs"}},` +
	`{"type":"function_call_output","call_id":"call_1","output":"ok"}`

func observation(requestID, content string) pluginapi.ReasoningReplayObservation {
	return pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(`{"content":` + content + `}`)}
}

func completeOK(t *testing.T, r *replayRuntime, requestID string) {
	t.Helper()
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: requestID, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
}

func TestReplayDeferredWebSearchSurvivesFollowingTurns(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmWithContent(t, r, "warm-deferred-n", deferredTurnN)

	// Zadanie kontynuujace ture N: wyszukiwanie czeka na wykonanie, wiec tura
	// ma zostac dokladnie taka, jaka zwrocil Claude, bez dolozonego wyniku.
	continuation := replayRequest("deferred-continue", testAuth, false, false)
	continuation.OriginalRequest = []byte(`{"model":"claude-opus-5","input":[` + deferredOriginalN + `]}`)
	continuation.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"user","content":"hi"},` + translatedTurnN +
		`,{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`)
	got := r.prepare(continuation)
	if got.Terminate {
		t.Fatalf("continuation terminated with %d: %s", got.StatusCode, got.ResponseBody)
	}
	if assistant := gjson.GetBytes(got.Body, "messages.1.content"); !replayJSONEqual([]byte(assistant.Raw), []byte(deferredTurnN)) {
		t.Fatalf("pending turn not sent as returned by Claude: %s", assistant.Raw)
	}
	r.observe(observation("deferred-continue", deferredTurnN1))
	completeOK(t, r, "deferred-continue")

	// Nastepna tura: Codex nie zna spoznionego wyniku i ma tylko thinking i
	// tool_use. Oba podpisy musza sie odtworzyc, a wynik wrocic na poczatek N+1.
	next := replayRequest("deferred-next", testAuth, false, false)
	next.OriginalRequest = []byte(`{"model":"claude-opus-5","input":[` + deferredOriginalN + `,` +
		`{"type":"reasoning","encrypted_content":"signed-thinking-two","summary":[{"type":"summary_text","text":"summary two"}]},` +
		`{"type":"function_call","call_id":"call_2","name":"lookup","arguments":"{\"q\":2}"},` +
		`{"type":"function_call_output","call_id":"call_2","output":"ok"}]}`)
	next.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"user","content":"hi"},` + translatedTurnN +
		`,{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]},` +
		`{"role":"assistant","content":[{"type":"thinking","thinking":"summary two","signature":"signed-thinking-two"},` +
		`{"type":"tool_use","id":"call_2","name":"lookup","input":{"q":2}}]},` +
		`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_2","content":"ok"}]}]}`)
	got = r.prepare(next)
	if got.Terminate {
		t.Fatalf("turn after deferred search terminated with %d: %s", got.StatusCode, got.ResponseBody)
	}
	if assistant := gjson.GetBytes(got.Body, "messages.1.content"); !replayJSONEqual([]byte(assistant.Raw), []byte(deferredTurnN)) {
		t.Fatalf("turn N must keep the search without a result: %s", assistant.Raw)
	}
	if assistant := gjson.GetBytes(got.Body, "messages.3.content"); !replayJSONEqual([]byte(assistant.Raw), []byte(deferredTurnN1)) {
		t.Fatalf("turn N+1 must start with the deferred result: %s", assistant.Raw)
	}
}

func TestNormalizeDeferredInjectsCachedResultIntoUnrestoredTurn(t *testing.T) {
	// N+1 bez tool_use nie ma tozsamosci do podmiany, ale jego spozniony wynik
	// jest w cache i musi wrocic na poczatek tej tury.
	cached := [][]byte{[]byte(`[` + deferredOrphanResult + `,{"type":"text","text":"Gotowe."}]`)}
	body := []byte(`{"messages":[{"role":"user","content":"hi"},` + translatedTurnN +
		`,{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]},` +
		`{"role":"assistant","content":"Gotowe."},{"role":"user","content":"dalej"}]}`)
	got, repair := normalizeDeferredServerTools(body, cached)
	if repair.injected != 1 {
		t.Fatalf("repair = %+v", repair)
	}
	if types := blockTypes(gjson.GetBytes(got, "messages.1.content")); types != "thinking,tool_use,server_tool_use" {
		t.Fatalf("turn N = %s", types)
	}
	if !replayJSONEqual([]byte(gjson.GetBytes(got, "messages.3.content.0").Raw), []byte(deferredOrphanResult)) {
		t.Fatalf("deferred result not injected: %s", got)
	}
	if gjson.GetBytes(got, "messages.3.content.1.text").String() != "Gotowe." {
		t.Fatalf("string content not preserved: %s", got)
	}
}

func TestNormalizeDeferredFallsBackWhenResultIsLost(t *testing.T) {
	body := []byte(`{"messages":[{"role":"user","content":"hi"},` + translatedTurnN +
		`,{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]},` +
		`{"role":"assistant","content":[{"type":"text","text":"Gotowe."}]},{"role":"user","content":"dalej"}]}`)
	got, repair := normalizeDeferredServerTools(body, nil)
	if repair.fallback != 1 {
		t.Fatalf("repair = %+v", repair)
	}
	if types := blockTypes(gjson.GetBytes(got, "messages.1.content")); types != "thinking,server_tool_use,web_search_tool_result,tool_use" {
		t.Fatalf("fallback layout = %s", types)
	}
	if gjson.GetBytes(got, "messages.1.content.0.signature").String() != "signed-thinking-one" {
		t.Fatalf("thinking changed: %s", got)
	}
}

func TestNormalizeDeferredDropsUnknownServerToolWithoutResult(t *testing.T) {
	body := []byte(`{"messages":[{"role":"assistant","content":[` +
		`{"type":"tool_use","id":"call_1","name":"lookup","input":{}},` +
		`{"type":"server_tool_use","id":"srvtoolu_f1","name":"web_fetch","input":{"url":"https://x.example"}}]},` +
		`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"},{"type":"text","text":"dalej"}]}]}`)
	got, repair := normalizeDeferredServerTools(body, nil)
	if repair.fallback != 1 || blockTypes(gjson.GetBytes(got, "messages.0.content")) != "tool_use" {
		t.Fatalf("repair=%+v body=%s", repair, got)
	}
}

func TestNormalizeDeferredLeavesCompletedSearchesUntouched(t *testing.T) {
	for _, body := range []string{
		`{"messages":[{"role":"assistant","content":[` +
			`{"type":"server_tool_use","id":"srvtoolu_c1","name":"web_search","input":{"query":"a"}},` +
			`{"type":"web_search_tool_result","tool_use_id":"srvtoolu_c1","content":[]},` +
			`{"type":"tool_use","id":"call_1","name":"lookup","input":{}}]},` +
			`{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`,
		`{"messages":[{"role":"user","content":"hi"}]}`,
	} {
		got, repair := normalizeDeferredServerTools([]byte(body), nil)
		if repair.changed() || string(got) != body {
			t.Fatalf("completed search changed: repair=%+v body=%s", repair, got)
		}
	}
}

func TestReplayableContentKeepsDeferredSearchResult(t *testing.T) {
	content := []byte(`[` + deferredOrphanResult + `,{"type":"text","text":"Gotowe."}]`)
	if classifyReplayContent(content) != replayContentAppend {
		t.Fatal("turn carrying a deferred search result must be cached")
	}
	if !strings.Contains(string(content), "enc-d") {
		t.Fatal("fixture lost encrypted content")
	}
}

// Review 2026-10-06 (P2): kompakcja bez tool_use musi czyscic cache takze wtedy,
// gdy odpowiedz zaczyna sie od wyniku odlozonego wyszukiwania.
func TestCompactionWithDeferredSearchResultStillClearsCache(t *testing.T) {
	content := `[` + deferredOrphanResult + `,{"type":"compaction","encrypted_content":"opaque","content":"compressed"}]`
	if got := classifyReplayContent([]byte(content)); got != replayContentClear {
		t.Fatalf("classifyReplayContent = %v, want clear", got)
	}

	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	if got := r.prepare(replayRequest("compact-deferred", testAuth, true, false)); got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	r.observe(observation("compact-deferred", content))
	completeOK(t, r, "compact-deferred")
	if got := r.prepare(replayRequest("after-compact-deferred", testAuth, true, false)); !got.Terminate {
		t.Fatalf("compaction with a deferred search result retained cache: %#v", got)
	}
}

func blockTypes(content gjson.Result) string {
	types := make([]string, 0, len(content.Array()))
	for _, part := range content.Array() {
		types = append(types, part.Get("type").String())
	}
	return strings.Join(types, ",")
}
