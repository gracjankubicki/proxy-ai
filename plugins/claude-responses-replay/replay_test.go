package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginapi"
	"github.com/tidwall/gjson"
)

const (
	testModel     = "claude-opus-5"
	testAuth      = "claude-auth-one"
	testSession   = "session-one"
	testSignature = "signed-thinking-one"
)

func TestReplayRuntimeNonStreamLifecycle(t *testing.T) {
	r, stateFile := newTestRuntime(t)
	warmReplay(t, r, false)

	restored := r.prepare(replayRequest("replay", testAuth, true, false))
	if !restored.Handled || restored.Terminate {
		t.Fatalf("prepare = %#v, want handled replay", restored)
	}
	if got := gjson.GetBytes(restored.Body, "messages.0.content.0.signature").String(); got != testSignature {
		t.Fatalf("restored signature = %q", got)
	}
	if got := gjson.GetBytes(restored.Body, "messages.0.content.0.thinking").String(); got != "private thought" {
		t.Fatalf("restored thinking = %q", got)
	}

	info, errStat := os.Stat(stateFile)
	if errStat != nil {
		t.Fatal(errStat)
	}
	if runtime.GOOS != "windows" && info.Mode().Perm() != 0o600 {
		t.Fatalf("state mode = %o", info.Mode().Perm())
	}
	if runtime.GOOS != "windows" {
		dirInfo, errDir := os.Stat(filepath.Dir(stateFile))
		if errDir != nil || dirInfo.Mode().Perm() != 0o700 {
			t.Fatalf("state dir mode = %v, err = %v", dirInfo.Mode().Perm(), errDir)
		}
	}
}

// TestReplayRuntimeMissAndAuthPortability pilnuje intencjonalnej zmiany kontraktu:
// wczesniej przepiecie konta w obrebie jednej sesji konczylo sie lokalnym 400, bo
// authID wchodzil do klucza cache. Zmierzono, ze Anthropic przyjmuje podpis bloku
// thinking wygenerowany przez inne konto, wiec taki podzial gubil podpisy bez zadnej
// korzysci. Pusty cache nadal musi konczyc sie fail-closed 400.
func TestReplayRuntimeMissAndAuthPortability(t *testing.T) {
	r, _ := newTestRuntime(t)
	miss := r.prepare(replayRequest("miss", testAuth, true, false))
	if !miss.Handled || !miss.Terminate || miss.StatusCode != 400 || string(miss.ResponseBody) != replayUnavailableMessage {
		t.Fatalf("miss = %#v", miss)
	}
	warmReplay(t, r, false)
	switched := r.prepare(replayRequest("switched", "claude-auth-two", true, false))
	if !switched.Handled || switched.Terminate {
		t.Fatalf("prepare after account switch = %#v, want handled replay", switched)
	}
	if got := gjson.GetBytes(switched.Body, "messages.0.content.0.signature").String(); got != testSignature {
		t.Fatalf("signature after account switch = %q, want %q", got, testSignature)
	}
}

// TestReplayCacheKeyScope utrwala granice izolacji po usunieciu authID z klucza:
// konto nie rozdziela wpisow, natomiast sesja i model nadal rozdzielaja.
func TestReplayCacheKeyScope(t *testing.T) {
	base := replayCacheKey(testModel, testSession)
	if base == "" {
		t.Fatal("base key is empty")
	}
	if strings.Contains(base, testAuth) {
		t.Fatalf("key %q still carries the auth identifier", base)
	}
	if got := replayCacheKey(testModel, "session-two"); got == base {
		t.Fatalf("different sessions share key %q", got)
	}
	if got := replayCacheKey("claude-sonnet-5", testSession); got == base {
		t.Fatalf("different models share key %q", got)
	}
	if parts := strings.Split(base, "\x00"); len(parts) != 3 {
		t.Fatalf("key %q has %d segments, want 3 for describeReplayKey", base, len(parts))
	}
	if got := describeReplayKey(base); got != "family=claude:"+testModel+" session="+testSession {
		t.Fatalf("describeReplayKey = %q", got)
	}
}

// TestReplayRuntimeLegacyAccountScopedKeyIsIgnored pilnuje przejscia na nowy format
// klucza. Wpisy zapisane w starym formacie, z hashem konta w czlonie family, zostaja
// na dysku do czasu wygasniecia TTL. Musza byc wczytane bez bledu i nigdy trafione,
// czyli zachowac sie jak zwykly brak cache, a nie wywrocic load() ani podstawic tresci.
func TestReplayRuntimeLegacyAccountScopedKeyIsIgnored(t *testing.T) {
	statePath := filepath.Join(t.TempDir(), "private", "plugin.json")
	legacyKey := strings.Join([]string{"claude-thinking-replay", "claude:748b6298a564f3e9:" + testModel, testSession}, "\x00")
	if legacyKey == replayCacheKey(testModel, testSession) {
		t.Fatal("legacy fixture key matches the current key format")
	}
	state := replayCacheDiskFile{Entries: []replayCacheDiskEntry{{
		Key:        legacyKey,
		Timestamp:  time.Now(),
		Generation: "legacy-generation",
		Contents:   []json.RawMessage{json.RawMessage(signedContent())},
	}}}
	raw, errMarshal := json.Marshal(state)
	if errMarshal != nil {
		t.Fatal(errMarshal)
	}
	if err := os.MkdirAll(filepath.Dir(statePath), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(statePath, raw, 0o600); err != nil {
		t.Fatal(err)
	}

	r := newReplayRuntime()
	if err := r.configure(statePath, "", time.Hour); err != nil {
		t.Fatalf("configure with legacy entry failed: %v", err)
	}
	got := r.prepare(replayRequest("legacy-key", testAuth, true, false))
	if !got.Terminate || got.StatusCode != 400 {
		t.Fatalf("legacy-format entry was served: %#v", got)
	}
}

// TestReplayRestoreWithoutRequirementsIsBoundToToolUseIdentity utrwala zachowanie
// wskazane w review: gdy zadanie nie niesie zadnego reasoning item, lista wymagan jest
// pusta, wiec restoreReplayContents moze podstawic zapamietane thinking na podstawie
// samego dopasowania czesci nie-thinking. Test pilnuje granicy tego podstawienia.
// Warunkiem jest identyczny tool_use (id, nazwa, argumenty), a identyfikatory tool_use
// pochodza od Anthropic i sa unikalne, wiec dopasowanie oznacza te sama ture tej samej
// rozmowy, tylko obsluzona przez inne konto. Rozbieznosc identyfikatora musi zablokowac
// podstawienie; gdyby ten warunek kiedys oslabl, wspoldzielony wpis moglby wstrzyknac
// tresc z innego przebiegu i ten test ma to wychwycic.
func TestReplayRestoreWithoutRequirementsIsBoundToToolUseIdentity(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)

	sameTurn := replayRequest("no-requirements-same-tool", "claude-auth-two", false, false)
	restored := r.prepare(sameTurn)
	if restored.Terminate {
		t.Fatalf("prepare = %#v, want no termination without requirements", restored)
	}
	if got := gjson.GetBytes(restored.Body, "messages.0.content.0.type").String(); got != "thinking" {
		t.Fatalf("matching tool_use did not restore thinking, first part = %q", got)
	}

	foreign := replayRequest("no-requirements-other-tool", "claude-auth-two", false, false)
	foreign.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"assistant","content":[{"type":"tool_use","id":"call_9","name":"lookup","input":{"q":1}}]},{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_9","content":"ok"}]}]}`)
	other := r.prepare(foreign)
	if other.Terminate {
		t.Fatalf("prepare = %#v, want no termination without requirements", other)
	}
	if got := gjson.GetBytes(other.Body, "messages.0.content.0.type").String(); got != "tool_use" {
		t.Fatalf("different tool_use id was overwritten with cached content, first part = %q", got)
	}
	if gjson.GetBytes(other.Body, "messages.0.content.0.signature").Exists() {
		t.Fatal("cached signature leaked into a request with a different tool_use id")
	}
}

func TestReplayCacheKeyMatchesLegacyThinkingSuffixScope(t *testing.T) {
	withSuffix := replayCacheKey(testModel+"(high)", testSession)
	withoutSuffix := replayCacheKey(testModel, testSession)
	if withSuffix != withoutSuffix {
		t.Fatalf("suffix key = %q, base key = %q", withSuffix, withoutSuffix)
	}
}

func TestReplayRuntimeStreamLifecycleAndTerminalTextPreservesCache(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, true)
	if got := r.prepare(replayRequest("stream-hit", testAuth, true, true)); got.Terminate || !strings.Contains(string(got.Body), testSignature) {
		t.Fatalf("stream replay = %#v", got)
	}

	terminal := r.prepare(replayRequest("terminal", testAuth, true, false))
	if terminal.Terminate {
		t.Fatalf("terminal prepare = %#v", terminal)
	}
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: "terminal", Body: []byte(`{"content":[{"type":"text","text":"done"}]}`)})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "terminal", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
	if got := r.prepare(replayRequest("after-terminal", testAuth, true, false)); got.Terminate {
		t.Fatalf("cache dropped after terminal text response: %#v", got)
	}
}

func TestReplayRuntimeCompletedStreamPersistsExactReplayAcrossReload(t *testing.T) {
	r, stateFile := newTestRuntime(t)
	const requestID = "completed-stream"
	prepared := r.prepare(replayRequest(requestID, testAuth, false, true))
	if !prepared.Handled || prepared.Terminate {
		t.Fatalf("prepare = %#v, want handled stream", prepared)
	}

	stream := strings.Join([]string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"private thought"}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"signed-thinking-one"}}`,
		`data: {"type":"content_block_stop","index":0}`,
		`data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}}`,
		`data: {"type":"content_block_stop","index":1}`,
		`data: {"type":"message_stop"}`,
	}, "\n\n")
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(stream)})

	r.mu.Lock()
	content, complete := r.attempts[requestID].streamState.content()
	r.mu.Unlock()
	if !complete {
		t.Fatalf("stream accumulator incomplete: %s", content)
	}
	expected := []byte(`[{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]`)
	if !replayJSONEqual(content, expected) {
		t.Fatalf("accumulated replay = %s, want %s", content, expected)
	}

	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: requestID, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
	reloaded := newReplayRuntime()
	if err := reloaded.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	restored := reloaded.prepare(replayRequest("after-reload", testAuth, true, false))
	if restored.Terminate {
		t.Fatalf("persisted replay unavailable after reload: %#v", restored)
	}
	got := []byte(gjson.GetBytes(restored.Body, "messages.0.content").Raw)
	if !replayJSONEqual(got, expected) {
		t.Fatalf("restored replay = %s, want %s", got, expected)
	}
}

func TestReplayRuntimeToolUseWithoutThinkingPreservesCache(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	prepared := r.prepare(replayRequest("preserve", testAuth, true, false))
	if prepared.Terminate {
		t.Fatalf("prepare = %#v", prepared)
	}
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: "preserve", Body: []byte(`{"content":[{"type":"tool_use","id":"call_2","name":"next","input":{}}]}`)})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "preserve", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
	if got := r.prepare(replayRequest("preserved", testAuth, true, false)); got.Terminate {
		t.Fatalf("preserved replay = %#v", got)
	}
}

// Anthropic streamuje tool_use bez argumentow jako input {} w content_block_start
// plus input_json_delta z pustym partial_json. Odtworzone 2026-09-25 na zywym
// Opus 5.5: pusty akumulat porzucal ture (invalid-tool-input-json), podpisane
// thinking nie trafialo do cache, a kolejna tura konczyla sie bledem replay.
func TestReplayRuntimeParameterlessToolStreamPersistsExactReplay(t *testing.T) {
	r, _ := newTestRuntime(t)
	const requestID = "parameterless-stream"
	if prepared := r.prepare(replayRequest(requestID, testAuth, false, true)); !prepared.Handled || prepared.Terminate {
		t.Fatalf("prepare = %#v, want handled stream", prepared)
	}
	stream := strings.Join([]string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"private thought"}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"signed-thinking-one"}}`,
		`data: {"type":"content_block_stop","index":0}`,
		`data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"call_1","name":"list_items","input":{}}}`,
		`data: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":""}}`,
		`data: {"type":"content_block_stop","index":1}`,
		`data: {"type":"message_stop"}`,
	}, "\n\n")
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(stream)})

	r.mu.Lock()
	content, complete := r.attempts[requestID].streamState.content()
	reason := r.attempts[requestID].streamState.dropReason()
	r.mu.Unlock()
	if !complete {
		t.Fatalf("parameterless tool turn dropped: reason=%q content=%s", reason, content)
	}
	expected := []byte(`[{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},{"type":"tool_use","id":"call_1","name":"list_items","input":{}}]`)
	if !replayJSONEqual(content, expected) {
		t.Fatalf("accumulated replay = %s, want %s", content, expected)
	}
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: requestID, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}

	next := replayRequest("parameterless-next", testAuth, true, false)
	next.OriginalRequest = []byte(`{"model":"claude-opus-5","input":[{"type":"message","role":"user","content":"hi"},{"type":"reasoning","encrypted_content":"signed-thinking-one","summary":[{"type":"summary_text","text":"summary"}]},{"type":"function_call","call_id":"call.1","name":"list_items","arguments":"{}"}]}`)
	next.TranslatedRequest = []byte(`{"model":"claude-opus-5","messages":[{"role":"assistant","content":[{"type":"tool_use","id":"call_1","name":"list_items","input":{}}]},{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`)
	restored := r.prepare(next)
	if restored.Terminate {
		t.Fatalf("replay unavailable after parameterless tool turn: %#v", restored)
	}
	if got := []byte(gjson.GetBytes(restored.Body, "messages.0.content").Raw); !replayJSONEqual(got, expected) {
		t.Fatalf("restored replay = %s, want %s", got, expected)
	}
}

// Rozluznienie dotyczy wylacznie pustego akumulatu. Niepusty, niepoprawny JSON
// argumentow nadal porzuca ture, bo takiego bloku nie da sie wiernie odtworzyc.
func TestStreamAccumulatorRejectsNonEmptyInvalidToolInput(t *testing.T) {
	for name, partial := range map[string]string{
		"truncated json":  `{\"q\":`,
		"whitespace only": ` `,
	} {
		t.Run(name, func(t *testing.T) {
			accumulator := newStreamAccumulator()
			for _, event := range []string{
				`data: {"type":"message_start"}`,
				`data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"call_1","name":"lookup","input":{}}}`,
				`data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"` + partial + `"}}`,
				`data: {"type":"content_block_stop","index":0}`,
				`data: {"type":"message_stop"}`,
			} {
				accumulator.observe([]byte(event))
			}
			if _, complete := accumulator.content(); complete {
				t.Fatalf("invalid tool input %q must not produce a complete turn", partial)
			}
			if got := accumulator.dropReason(); got != "invalid-tool-input-json" {
				t.Fatalf("dropReason = %q, want invalid-tool-input-json", got)
			}
		})
	}
}

// Gdy content_block_start nie niesie obiektu input, pusta delta daje input {},
// zeby zapisany blok przeszedl canonicalReplayPart przy odtworzeniu.
func TestStreamAccumulatorParameterlessToolWithoutStartInputGetsEmptyObject(t *testing.T) {
	accumulator := newStreamAccumulator()
	for _, event := range []string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"call_1","name":"list_items"}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":""}}`,
		`data: {"type":"content_block_stop","index":0}`,
		`data: {"type":"message_stop"}`,
	} {
		accumulator.observe([]byte(event))
	}
	content, complete := accumulator.content()
	if !complete {
		t.Fatalf("turn dropped: reason=%q", accumulator.dropReason())
	}
	if got := gjson.GetBytes(content, "0.input"); !got.IsObject() || got.Raw != "{}" {
		t.Fatalf("tool_use input = %s, want {}", got.Raw)
	}
}

// Agentowa tura Codexa zawiera po ostatniej wiadomosci user wiele par
// reasoning+function_call. Gdy model konczy fragment zwyklym tekstem, podpisane
// bloki nadal sa potrzebne dla wczesniejszych tool calls tej samej tury.
func TestReplayRuntimeTextOnlyResponseKeepsSignedBlocksForPendingToolCalls(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	key := replayCacheKey(testModel, testSession)

	if got := r.prepare(replayRequest("text-only", testAuth, true, false)); got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	r.observe(pluginapi.ReasoningReplayObservation{
		RequestID: "text-only",
		Body:      []byte(`{"content":[{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},{"type":"text","text":"done"}]}`),
	})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "text-only", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}

	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	if contents, _ := cache.get(key, time.Now()); len(contents) != 1 {
		t.Fatalf("signed blocks dropped after text-only response: entries=%d", len(contents))
	}
	if got := r.prepare(replayRequest("after-text-only", testAuth, true, false)); got.Terminate {
		t.Fatalf("replay unavailable after text-only response: %#v", got)
	}
}

func TestClassifyReplayContentBoundaries(t *testing.T) {
	for _, testCase := range []struct {
		name    string
		content string
		want    replayContentAction
	}{
		{"signed thinking with tool use appends", `[{"type":"thinking","thinking":"t","signature":"s"},{"type":"tool_use","id":"call_1"}]`, replayContentAppend},
		{"web search with encrypted results appends", `[{"type":"server_tool_use","id":"srvtoolu_1","name":"web_search","input":{"query":"q"}},{"type":"web_search_tool_result","tool_use_id":"srvtoolu_1","content":[{"type":"web_search_result","url":"https://a","encrypted_content":"enc"}]},{"type":"text","text":"done"}]`, replayContentAppend},
		{"web search without encrypted results preserves", `[{"type":"server_tool_use","id":"srvtoolu_1","name":"web_search","input":{"query":"q"}},{"type":"web_search_tool_result","tool_use_id":"srvtoolu_1","content":[]},{"type":"text","text":"done"}]`, replayContentPreserve},
		{"completed compaction clears", `[{"type":"compaction","encrypted_content":"opaque","content":"compressed"}]`, replayContentClear},
		{"compaction alongside tool use preserves", `[{"type":"compaction","encrypted_content":"opaque"},{"type":"tool_use","id":"call_1"}]`, replayContentPreserve},
		{"plain text preserves", `[{"type":"text","text":"done"}]`, replayContentPreserve},
		{"unsigned thinking with text preserves", `[{"type":"thinking","thinking":"t"},{"type":"text","text":"done"}]`, replayContentPreserve},
		{"tool use without id preserves", `[{"type":"tool_use"},{"type":"text","text":"done"}]`, replayContentPreserve},
		{"empty array preserves", `[]`, replayContentPreserve},
		{"object is not an array and preserves", `{"type":"text"}`, replayContentPreserve},
		{"invalid json preserves", `not-json`, replayContentPreserve},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			if got := classifyReplayContent([]byte(testCase.content)); got != testCase.want {
				t.Fatalf("classifyReplayContent(%s) = %v, want %v", testCase.content, got, testCase.want)
			}
		})
	}
}

func TestReplayRuntimeCompletedTextStreamKeepsSignedBlocks(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	key := replayCacheKey(testModel, testSession)

	const requestID = "text-stream"
	if got := r.prepare(replayRequest(requestID, testAuth, true, true)); got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	for _, event := range []string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"done"}}`,
		`data: {"type":"content_block_stop","index":0}`,
		`data: {"type":"message_stop"}`,
	} {
		r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(event)})
	}
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: requestID, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}

	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	if contents, _ := cache.get(key, time.Now()); len(contents) != 1 {
		t.Fatalf("signed blocks dropped after completed text stream: entries=%d", len(contents))
	}
}

// Dluga tura agentowa nie moze tracic podpisanych blokow, dopoki miesci sie w
// limicie bajtowym sesji. Limit turowy chroni wylacznie koszt deduplikacji.
func TestAppendReplayContentKeepsLongAgenticTurnWithinByteBudget(t *testing.T) {
	const turns = 300
	var contents [][]byte
	for turn := 0; turn < turns; turn++ {
		content := []byte(fmt.Sprintf(
			`[{"type":"thinking","thinking":"step %d","signature":"signed-%d"},{"type":"tool_use","id":"call_%d","name":"lookup","input":{"q":%d}}]`,
			turn, turn, turn, turn))
		if !validReplayContent(content) {
			t.Fatalf("turn %d produced invalid replay content", turn)
		}
		contents = appendReplayContent(contents, content)
	}
	if len(contents) != turns {
		t.Fatalf("retained contents = %d, want %d", len(contents), turns)
	}
	if got := contentsBytes(contents); got > cacheMaxBytesPerSession {
		t.Fatalf("byte budget exceeded: %d > %d", got, cacheMaxBytesPerSession)
	}
	if !strings.Contains(string(contents[0]), `"signature":"signed-0"`) {
		t.Fatalf("oldest signed block was evicted: %s", contents[0])
	}
}

func TestReplayRuntimeCanceledIncompleteStreamDoesNotMutateCache(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	key := replayCacheKey(testModel, testSession)

	prepared := r.prepare(replayRequest("canceled-incomplete", testAuth, true, true))
	if prepared.Terminate {
		t.Fatalf("prepare = %#v", prepared)
	}
	r.observe(pluginapi.ReasoningReplayObservation{
		RequestID: "canceled-incomplete",
		Body:      []byte(`data: {"type":"message_start"}`),
	})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{
		RequestID: "canceled-incomplete",
		Outcome:   pluginapi.ReasoningReplayOutcomeCanceled,
	}); err != nil {
		t.Fatal(err)
	}

	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	contents, _ := cache.get(key, time.Now())
	if len(contents) != 1 || !replayJSONEqual(contents[0], signedContent()) {
		t.Fatalf("cache changed after incomplete cancellation: entries=%d", len(contents))
	}
}

func TestReplayRuntimeReloadLegacyMigrationAndCorruptFile(t *testing.T) {
	r, stateFile := newTestRuntime(t)
	warmReplay(t, r, false)
	reloaded := newReplayRuntime()
	if err := reloaded.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	if got := reloaded.prepare(replayRequest("reload", testAuth, true, false)); got.Terminate {
		t.Fatalf("reload replay = %#v", got)
	}

	dir := t.TempDir()
	legacyPath := filepath.Join(dir, "legacy.json")
	newPath := filepath.Join(dir, "private", "plugin.json")
	key := replayCacheKey(testModel, testSession)
	legacy := replayCacheDiskFile{Entries: []replayCacheDiskEntry{{Key: key, Timestamp: time.Now(), Generation: "legacy-generation", Contents: []json.RawMessage{json.RawMessage(signedContent())}}}}
	raw, _ := json.Marshal(legacy)
	if err := os.WriteFile(legacyPath, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	migrated := newReplayRuntime()
	if err := migrated.configure(newPath, legacyPath, time.Hour); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(newPath); err != nil {
		t.Fatalf("migrated file: %v", err)
	}
	if got := migrated.prepare(replayRequest("legacy", testAuth, true, false)); got.Terminate {
		t.Fatalf("legacy replay = %#v", got)
	}

	corruptPath := filepath.Join(t.TempDir(), "corrupt.json")
	if err := os.WriteFile(corruptPath, []byte("not-json"), 0o600); err != nil {
		t.Fatal(err)
	}
	corrupt := newReplayRuntime()
	if err := corrupt.configure(corruptPath, "", time.Hour); err != nil {
		t.Fatalf("corrupt configure failed: %v", err)
	}
	if got := corrupt.prepare(replayRequest("corrupt", testAuth, true, false)); !got.Terminate {
		t.Fatalf("corrupt cache unexpectedly replayed: %#v", got)
	}
}

func TestReplayCacheReloadMigrationIsDeterministicWithInjectedClock(t *testing.T) {
	now := time.Date(2026, 9, 9, 16, 0, 0, 0, time.UTC)
	clock := replayClock(func() time.Time { return now })
	ttl := time.Hour
	key := replayCacheKey(testModel, testSession)
	fixture := replayCacheDiskFile{Entries: []replayCacheDiskEntry{
		{
			Key:        key,
			Timestamp:  now.Add(-30 * time.Minute),
			Generation: "fixture-generation",
			Contents:   []json.RawMessage{json.RawMessage(`[{"type":"text","text":"opaque replay"}]`)},
		},
		{
			Key:        "expired-entry",
			Timestamp:  now.Add(-2 * ttl),
			Generation: "expired-generation",
			Contents:   []json.RawMessage{json.RawMessage(`[{"type":"text","text":"expired"}]`)},
		},
	}}

	writeFixture := func(t *testing.T, path string) {
		t.Helper()
		if errMkdir := os.MkdirAll(filepath.Dir(path), 0o700); errMkdir != nil {
			t.Fatal(errMkdir)
		}
		raw, errMarshal := json.Marshal(fixture)
		if errMarshal != nil {
			t.Fatal(errMarshal)
		}
		if errWrite := os.WriteFile(path, raw, 0o600); errWrite != nil {
			t.Fatal(errWrite)
		}
	}
	normalizedFile := func(t *testing.T, path string) ([]byte, string) {
		t.Helper()
		raw, errRead := os.ReadFile(path)
		if errRead != nil {
			t.Fatal(errRead)
		}
		normalized, ok := canonicalJSON(raw)
		if !ok {
			t.Fatalf("cache file is not canonical JSON: %s", path)
		}
		hash := sha256.Sum256(normalized)
		return normalized, hex.EncodeToString(hash[:])
	}
	persistRuntime := func(t *testing.T, runtime *replayRuntime) {
		t.Helper()
		runtime.mu.Lock()
		cache := runtime.cache
		runtime.mu.Unlock()
		cache.mu.Lock()
		errPersist := cache.persistLocked()
		cache.mu.Unlock()
		if errPersist != nil {
			t.Fatal(errPersist)
		}
	}

	currentDir := t.TempDir()
	currentPath := filepath.Join(currentDir, "current", "plugin.json")
	writeFixture(t, currentPath)
	currentRuntime := newReplayRuntime(clock)
	if err := currentRuntime.configure(currentPath, "", ttl); err != nil {
		t.Fatal(err)
	}
	persistRuntime(t, currentRuntime)
	currentJSON, currentHash := normalizedFile(t, currentPath)

	for iteration := 0; iteration < 2; iteration++ {
		dir := t.TempDir()
		legacyPath := filepath.Join(dir, "legacy.json")
		migratedPath := filepath.Join(dir, "private", "plugin.json")
		writeFixture(t, legacyPath)
		migratedRuntime := newReplayRuntime(clock)
		if err := migratedRuntime.configure(migratedPath, legacyPath, ttl); err != nil {
			t.Fatal(err)
		}
		migratedJSON, migratedHash := normalizedFile(t, migratedPath)
		if string(migratedJSON) != string(currentJSON) || migratedHash != currentHash {
			t.Fatalf("migration iteration %d differs from current fixture: hash=%s want=%s", iteration, migratedHash, currentHash)
		}
		contents, snapshot := migratedRuntime.cache.get(key, now)
		if !snapshot.found || len(contents) != 1 {
			t.Fatalf("migrated identity lookup = found=%v contents=%d", snapshot.found, len(contents))
		}
		if _, expired := migratedRuntime.cache.get("expired-entry", now); expired.found {
			t.Fatal("expired fixture entry survived injected-clock TTL migration")
		}
	}
}

func TestReplayRuntimeClearsAppliedEntryAfterUpstreamValidationError(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	if got := r.prepare(replayRequest("bad-upstream", testAuth, true, false)); got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "bad-upstream", Outcome: pluginapi.ReasoningReplayOutcomeFailed, StatusCode: 422}); err != nil {
		t.Fatal(err)
	}
	if got := r.prepare(replayRequest("after-bad", testAuth, true, false)); !got.Terminate {
		t.Fatalf("suspect replay survived: %#v", got)
	}
}

func TestStreamCompactionClearsReplayOnlyAfterMessageStop(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)
	if got := r.prepare(replayRequest("compact", testAuth, true, true)); got.Terminate {
		t.Fatalf("prepare = %#v", got)
	}
	for _, event := range []string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"compaction","encrypted_content":"opaque"}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"compaction_delta","content":"compressed"}}`,
		`data: {"type":"content_block_stop","index":0}`,
	} {
		r.observe(pluginapi.ReasoningReplayObservation{RequestID: "compact", Body: []byte(event)})
	}
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "compact", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
	if got := r.prepare(replayRequest("before-stop", testAuth, true, false)); got.Terminate {
		t.Fatalf("incomplete compaction changed cache: %#v", got)
	}

	if got := r.prepare(replayRequest("compact-complete", testAuth, true, true)); got.Terminate {
		t.Fatalf("prepare complete = %#v", got)
	}
	for _, event := range []string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"compaction","encrypted_content":"opaque"}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"compaction_delta","content":"compressed"}}`,
		`data: {"type":"content_block_stop","index":0}`,
		`data: {"type":"message_stop"}`,
	} {
		r.observe(pluginapi.ReasoningReplayObservation{RequestID: "compact-complete", Body: []byte(event)})
	}
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "compact-complete", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
	if got := r.prepare(replayRequest("after-compact", testAuth, true, false)); !got.Terminate {
		t.Fatalf("completed compaction retained cache: %#v", got)
	}
}

// Trzy tryby porazki odczytu z zewnatrz wygladaja identycznie: jedno 400 bez
// sladu. Te testy pilnuja, zeby diagnostyka je rozroznila.
func TestDescribeReplayMissNamesCacheMiss(t *testing.T) {
	original := replayRequest("miss", testAuth, true, false).OriginalRequest
	translated := replayRequest("miss", testAuth, true, false).TranslatedRequest

	got := describeReplayMiss(original, translated, map[string]struct{}{}, cacheSnapshot{}, 0)
	if !strings.Contains(got, "reason=no-cache-entry") {
		t.Fatalf("describe = %q, want no-cache-entry", got)
	}
	if !strings.Contains(got, "entry_found=false") || !strings.Contains(got, "cached_turns=0") {
		t.Fatalf("describe lost the counters: %q", got)
	}
	if !strings.Contains(got, "required=1") {
		t.Fatalf("describe should count the requirement: %q", got)
	}
}

func TestDescribeReplayMissNamesUnmatchedCachedTurn(t *testing.T) {
	original := replayRequest("miss", testAuth, true, false).OriginalRequest
	translated := replayRequest("miss", testAuth, true, false).TranslatedRequest

	// Wpis w cache istnieje i ma tury, ale zadna nie dopasowala sie do zadania,
	// wiec restoreReplayContents nie zwrocilo zadnego klucza.
	got := describeReplayMiss(original, translated, map[string]struct{}{}, cacheSnapshot{found: true}, 7)
	if !strings.Contains(got, "reason=no-cached-turn-matched") {
		t.Fatalf("describe = %q, want no-cached-turn-matched", got)
	}
	if !strings.Contains(got, "cached_turns=7") || !strings.Contains(got, "missing_key=1") {
		t.Fatalf("describe lost the counters: %q", got)
	}
}

func TestDescribeReplayMissNamesTranslatedShapeMismatch(t *testing.T) {
	original := replayRequest("miss", testAuth, true, false).OriginalRequest
	requirements := exactReplayRequirements(original)
	if len(requirements) != 1 {
		t.Fatalf("requirements = %d, want 1", len(requirements))
	}
	keys := map[string]struct{}{
		exactReplayKey(requirements[0].toolCallID, requirements[0].signature): {},
	}

	// Klucz sie zgadza, ale tresc po podmianie nie ma podpisanego thinking przy
	// tool_use, wiec translatedHasExactReplay odrzuca ture.
	translatedWithoutThinking := []byte(`{"model":"claude-opus-5","messages":[{"role":"assistant","content":[{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]}]}`)
	got := describeReplayMiss(original, translatedWithoutThinking, keys, cacheSnapshot{found: true}, 3)
	if !strings.Contains(got, "reason=translated-shape-mismatch") {
		t.Fatalf("describe = %q, want translated-shape-mismatch", got)
	}
	if !strings.Contains(got, "shape_mismatch=1") || !strings.Contains(got, "missing_key=0") {
		t.Fatalf("describe lost the counters: %q", got)
	}
}

func TestDescribeReplayMissNamesEmptyEntry(t *testing.T) {
	original := replayRequest("miss", testAuth, true, false).OriginalRequest
	translated := replayRequest("miss", testAuth, true, false).TranslatedRequest

	got := describeReplayMiss(original, translated, map[string]struct{}{}, cacheSnapshot{found: true}, 0)
	if !strings.Contains(got, "reason=empty-cache-entry") {
		t.Fatalf("describe = %q, want empty-cache-entry", got)
	}
}

// Realna sciezka: wygasniecie po TTL daje 400 z powodem no-cache-entry.
func TestPrepareAfterTTLExpiryReportsCacheMiss(t *testing.T) {
	current := time.Now()
	clock := func() time.Time { return current }
	stateFile := filepath.Join(t.TempDir(), "private", "replay.json")
	r := newReplayRuntime(clock)
	if err := r.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	warmReplay(t, r, false)

	// Przed uplywem TTL replay dziala.
	if got := r.prepare(replayRequest("before-ttl", testAuth, true, false)); got.Terminate {
		t.Fatalf("prepare before TTL = %#v, want replay", got)
	}

	current = current.Add(2 * time.Hour)
	after := r.prepare(replayRequest("after-ttl", testAuth, true, false))
	if !after.Terminate || after.StatusCode != 400 {
		t.Fatalf("prepare after TTL = %#v, want fail-closed 400", after)
	}

	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	contents, snapshot := cache.get(replayCacheKey(testModel, testSession), current)
	if snapshot.found || len(contents) != 0 {
		t.Fatalf("entry survived TTL: found=%v contents=%d", snapshot.found, len(contents))
	}
}

// Konflikt CAS powstaje, gdy inne zadanie tej samej sesji dopisze do wpisu w
// trakcie trwania tury. Wczesniej appendIfUnchanged zwracal false, complete()
// ignorowal ten wynik i podpisy tury znikaly bez sladu.
func TestStoreReplayContentRetriesAfterConcurrentGenerationChange(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, true)
	key := replayCacheKey(testModel, testSession)

	prepared := r.prepare(replayRequest("second-turn", testAuth, true, true))
	if prepared.Terminate {
		t.Fatalf("prepare = %#v", prepared)
	}

	// Rownolegle zadanie tej samej sesji przesuwa generacje wpisu.
	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	_, concurrent := cache.get(key, time.Now())
	stored, err := cache.appendIfUnchanged(key, concurrent, signedContentVariant("signed-concurrent", "call_c"), time.Now())
	if err != nil || !stored {
		t.Fatalf("concurrent append stored = %v, err = %v", stored, err)
	}

	observeSignedStream(r, "second-turn", "signed-thinking-two", "call_2")
	if err = r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "second-turn", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}

	contents, _ := cache.get(key, time.Now())
	if len(contents) != 3 {
		t.Fatalf("contents = %d, want 3 after CAS retry", len(contents))
	}
	if !strings.Contains(string(contents[2]), "signed-thinking-two") {
		t.Fatalf("retried turn missing from cache: %s", contents[2])
	}
}

// Gdy wpis zniknie w trakcie tury (kompakcja, TTL, odrzucenie replayu przez
// upstream), ponowienie nie moze go wskrzesic.
func TestStoreReplayContentDoesNotResurrectRemovedEntry(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, true)
	key := replayCacheKey(testModel, testSession)

	prepared := r.prepare(replayRequest("orphan-turn", testAuth, true, true))
	if prepared.Terminate {
		t.Fatalf("prepare = %#v", prepared)
	}

	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	_, current := cache.get(key, time.Now())
	removed, err := cache.deleteIfUnchanged(key, current, time.Now())
	if err != nil || !removed {
		t.Fatalf("delete removed = %v, err = %v", removed, err)
	}

	observeSignedStream(r, "orphan-turn", "signed-thinking-three", "call_3")
	if err = r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "orphan-turn", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}

	if contents, snapshot := cache.get(key, time.Now()); snapshot.found || len(contents) != 0 {
		t.Fatalf("removed entry resurrected: entries=%d found=%v", len(contents), snapshot.found)
	}
}

func TestStreamAccumulatorDropReasonNamesCause(t *testing.T) {
	for _, testCase := range []struct {
		name, want string
		events     []string
	}{
		{name: "unknown delta", want: "unknown-delta:future_delta", events: []string{
			`data: {"type":"message_start"}`,
			`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
			`data: {"type":"content_block_delta","index":0,"delta":{"type":"future_delta","value":{}}}`,
			`data: {"type":"message_stop"}`,
		}},
		{name: "missing message stop", want: "no-message-stop", events: []string{
			`data: {"type":"message_start"}`,
			`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
		}},
		{name: "no message start", want: "no-message-start", events: []string{}},
		{name: "upstream error", want: "upstream-error-event", events: []string{
			`data: {"type":"message_start"}`,
			`data: {"type":"error","error":{"type":"overloaded_error"}}`,
		}},
		{name: "unfinished block", want: "unfinished-block", events: []string{
			`data: {"type":"message_start"}`,
			`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":"t","signature":"s"}}`,
			`data: {"type":"message_stop"}`,
		}},
	} {
		t.Run(testCase.name, func(t *testing.T) {
			accumulator := newStreamAccumulator()
			for _, event := range testCase.events {
				accumulator.observe([]byte(event))
			}
			if _, complete := accumulator.content(); complete {
				t.Fatalf("content unexpectedly complete")
			}
			if got := accumulator.dropReason(); got != testCase.want {
				t.Fatalf("dropReason = %q, want %q", got, testCase.want)
			}
		})
	}
}

// sanitizeStreamCause chroni log przed tekstem sterowanym przez dostawce.
func TestSanitizeStreamCauseBoundsProviderText(t *testing.T) {
	if got := sanitizeStreamCause("a b\nc"); got != "a?b?c" {
		t.Fatalf("sanitized = %q", got)
	}
	if got := sanitizeStreamCause(strings.Repeat("x", 80)); len(got) != 40 {
		t.Fatalf("length = %d, want 40", len(got))
	}
	if got := sanitizeStreamCause("   "); got != "empty" {
		t.Fatalf("blank = %q", got)
	}
}

func observeSignedStream(r *replayRuntime, requestID, signature, toolID string) {
	for _, event := range []string{
		`data: {"type":"message_start"}`,
		`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
		`data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"private thought"}}`,
		fmt.Sprintf(`data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":%q}}`, signature),
		`data: {"type":"content_block_stop","index":0}`,
		fmt.Sprintf(`data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":%q,"name":"lookup","input":{"q":1}}}`, toolID),
		`data: {"type":"content_block_stop","index":1}`,
		`data: {"type":"message_stop"}`,
	} {
		r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(event)})
	}
}

func signedContentVariant(signature, toolID string) []byte {
	return []byte(fmt.Sprintf(`[{"type":"thinking","thinking":"private thought","signature":%q},{"type":"tool_use","id":%q,"name":"lookup","input":{"q":1}}]`, signature, toolID))
}

func newTestRuntime(t *testing.T) (*replayRuntime, string) {
	t.Helper()
	stateFile := filepath.Join(t.TempDir(), "private", "replay.json")
	r := newReplayRuntime()
	if err := r.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	return r, stateFile
}

func warmReplay(t *testing.T, r *replayRuntime, stream bool) {
	t.Helper()
	requestID := "warm"
	prepared := r.prepare(replayRequest(requestID, testAuth, false, stream))
	if !prepared.Handled || prepared.Terminate {
		t.Fatalf("warm prepare = %#v", prepared)
	}
	if stream {
		for _, event := range []string{
			`data: {"type":"message_start"}`,
			`data: {"type":"content_block_start","index":0,"content_block":{"type":"thinking","thinking":""}}`,
			`data: {"type":"content_block_delta","index":0,"delta":{"type":"thinking_delta","thinking":"private thought"}}`,
			`data: {"type":"content_block_delta","index":0,"delta":{"type":"signature_delta","signature":"signed-thinking-one"}}`,
			`data: {"type":"content_block_stop","index":0}`,
			`data: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}}`,
			`data: {"type":"content_block_stop","index":1}`,
			`data: {"type":"message_stop"}`,
		} {
			r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(event)})
		}
		r.mu.Lock()
		streamContent, streamComplete := r.attempts[requestID].streamState.content()
		r.mu.Unlock()
		if !streamComplete || classifyReplayContent(streamContent) != replayContentAppend {
			t.Fatalf("stream accumulation complete=%v action=%v content=%s", streamComplete, classifyReplayContent(streamContent), streamContent)
		}
	} else {
		r.observe(pluginapi.ReasoningReplayObservation{RequestID: requestID, Body: []byte(`{"content":` + string(signedContent()) + `}`)})
	}
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: requestID, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
}

func replayRequest(requestID, authID string, needsReplay, stream bool) pluginapi.ReasoningReplayPrepareRequest {
	original := []byte(`{"model":"claude-opus-5","input":[{"type":"message","role":"user","content":"hi"}]}`)
	if needsReplay {
		original = []byte(`{"model":"claude-opus-5","input":[{"type":"message","role":"user","content":"hi"},{"type":"reasoning","encrypted_content":"signed-thinking-one","summary":[{"type":"summary_text","text":"summary"}]},{"type":"function_call","call_id":"call.1","name":"lookup","arguments":"{\"q\":1}"}]}`)
	}
	return pluginapi.ReasoningReplayPrepareRequest{
		RequestID: requestID, AuthID: authID, AuthProvider: "claude", AuthKind: "oauth", SessionID: testSession,
		SourceFormat: "openai-response", ToFormat: "claude", Model: testModel, Stream: stream,
		OriginalRequest:   original,
		TranslatedRequest: []byte(`{"model":"claude-opus-5","messages":[{"role":"assistant","content":[{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1}}]},{"role":"user","content":[{"type":"tool_result","tool_use_id":"call_1","content":"ok"}]}]}`),
	}
}

func signedContent() []byte {
	return []byte(`[{"type":"thinking","thinking":"private thought","signature":"signed-thinking-one"},{"type":"tool_use","id":"call_1","name":"lookup","input":{"q":1},"caller":{"type":"direct"},"cache_control":{"type":"ephemeral"}}]`)
}
