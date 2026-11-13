package main

import (
	"testing"

	"github.com/tidwall/gjson"
)

// subagentContinuationOriginal odtwarza ksztalt historii z incydentu 2026-10-14
// (podagent Sartre): pierwsze zadanie konczy sie odpowiedzia z thinking i
// tekstem, bez tool_use, ktorej podpis nie trafia do cache. Kolejne polecenie
// od glownego agenta przychodzi jako item type=agent_message, a nowa tura
// zaczyna sie od thinking i wywolania narzedzia.
const subagentContinuationOriginal = `{"model":"claude-opus-5","input":[` +
	`{"type":"message","role":"user","content":"first task"},` +
	`{"type":"reasoning","encrypted_content":"final-answer-thinking","summary":[{"type":"summary_text","text":"wrap up"}]},` +
	`{"type":"message","role":"assistant","content":[{"type":"output_text","text":"report"}]},` +
	`{"type":"agent_message","content":[{"type":"input_text","text":"second task"}]},` +
	`{"type":"reasoning","encrypted_content":"signed-thinking-one","summary":[{"type":"summary_text","text":"summary"}]},` +
	`{"type":"function_call","call_id":"call.1","name":"lookup","arguments":"{\"q\":1}"}]}`

// Translator zamienia agent_message na wiadomosc uzytkownika, wiec thinking
// finalnej odpowiedzi poprzedniego zadania nalezy do zamknietej tury Claude i
// nie moze byc parowany z wywolaniem narzedzia z nowego zadania.
func TestExactReplayRequirementsTreatsAgentMessageAsTurnBoundary(t *testing.T) {
	requirements := exactReplayRequirements([]byte(subagentContinuationOriginal))
	if len(requirements) != 1 {
		t.Fatalf("requirements = %+v, want only the new turn's pair", requirements)
	}
	if got := requirements[0]; got.toolCallID != "call_1" || got.signature != "signed-thinking-one" {
		t.Fatalf("requirement = %+v, want call_1 with signed-thinking-one", got)
	}
}

// Wiadomosc asystenta nadal nie jest granica: thinking i tool_use tej samej
// petli narzedzi pozostaja wymagane jak dotad.
func TestExactReplayRequirementsAssistantMessageIsNotBoundary(t *testing.T) {
	original := []byte(`{"model":"claude-opus-5","input":[` +
		`{"type":"message","role":"user","content":"task"},` +
		`{"type":"reasoning","encrypted_content":"sig-a","summary":[{"type":"summary_text","text":"a"}]},` +
		`{"type":"message","role":"assistant","content":[{"type":"output_text","text":"progress"}]},` +
		`{"type":"function_call","call_id":"call_a","name":"lookup","arguments":"{}"}]}`)
	requirements := exactReplayRequirements(original)
	if len(requirements) != 1 || requirements[0].signature != "sig-a" || requirements[0].toolCallID != "call_a" {
		t.Fatalf("requirements = %+v, want sig-a bound to call_a", requirements)
	}
}

// Koniec do konca: kontynuacja podagenta z cache zawierajacym tylko pare nowej
// tury musi dostac replay, a nie fail-closed 400.
func TestReplayRuntimeSubagentContinuationAfterAgentMessage(t *testing.T) {
	r, _ := newTestRuntime(t)
	warmReplay(t, r, false)

	req := replayRequest("continuation", testAuth, true, false)
	req.OriginalRequest = []byte(subagentContinuationOriginal)
	got := r.prepare(req)
	if !got.Handled || got.Terminate {
		t.Fatalf("prepare = %#v, want handled replay without termination", got)
	}
	if sig := gjson.GetBytes(got.Body, "messages.0.content.0.signature").String(); sig != testSignature {
		t.Fatalf("restored signature = %q, want %q", sig, testSignature)
	}
}
