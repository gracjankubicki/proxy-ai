package main

import (
	"log"
	"strconv"
	"strings"

	"github.com/tidwall/gjson"
	"github.com/tidwall/sjson"
)

// Anthropic odklada server tool (np. web_search), gdy Claude wywola go w tej
// samej grupie rownoleglych wywolan co narzedzie klienta: odpowiedz konczy sie
// server_tool_use bez wyniku i stop_reason tool_use, a wynik przychodzi jako
// pierwszy blok NASTEPNEJ odpowiedzi. Translator nie zna tej zaleznosci i dokleja
// pusty wynik zaraz za server_tool_use, a Codex gubi spozniony wynik, wiec
// historia przestaje odpowiadac temu, co zwrocil Claude.
//
// Zmierzone 2026-10-06 na Opus 5.5 z thinking
// (runtime/upstream-contrib/live-checks-2026-10-06/deferred-web-search.log):
//   - historia dokladnie jak zwrocil Claude (wynik na poczatku nastepnej tury): 200,
//   - wynik doklejony za tool_use klienta, takze pusty albo prawdziwy: 400,
//   - brak wyniku po zakonczeniu tury: 400 "...without a corresponding web_search_tool_result",
//   - server_tool_use z pustym wynikiem przeniesiony przed tool_use: 200,
//   - server_tool_use usuniety z tury: 200.
// Tura oczekujaca na wynik (ostatnia, po niej same tool_result) zostaje bez
// wyniku, bo wtedy API wykonuje wyszukiwanie w biezacym zadaniu.

const deferredWebSearchToolName = "web_search"

// serverToolResultID zwraca tool_use_id bloku wyniku server tool
// (web_search_tool_result, web_fetch_tool_result, ...). tool_result klienta
// nie jest wynikiem server tool.
func serverToolResultID(part gjson.Result) (string, bool) {
	typ := strings.TrimSpace(part.Get("type").String())
	if typ == "tool_result" || !strings.HasSuffix(typ, "_tool_result") {
		return "", false
	}
	id := strings.TrimSpace(part.Get("tool_use_id").String())
	return id, id != ""
}

// orphanServerToolResults zwraca wyniki server tool, ktorych server_tool_use nie
// ma w tej samej tresci, czyli wyniki wyszukiwan odlozonych w poprzedniej turze.
func orphanServerToolResults(content gjson.Result) map[string][]byte {
	if !content.IsArray() {
		return nil
	}
	uses := make(map[string]struct{})
	for _, part := range content.Array() {
		if strings.TrimSpace(part.Get("type").String()) == "server_tool_use" {
			uses[strings.TrimSpace(part.Get("id").String())] = struct{}{}
		}
	}
	var orphans map[string][]byte
	for _, part := range content.Array() {
		id, ok := serverToolResultID(part)
		if !ok {
			continue
		}
		if _, paired := uses[id]; paired {
			continue
		}
		if orphans == nil {
			orphans = make(map[string][]byte)
		}
		orphans[id] = []byte(part.Raw)
	}
	return orphans
}

func cachedOrphanServerToolResults(contents [][]byte) map[string][]byte {
	orphans := make(map[string][]byte)
	for _, content := range contents {
		for id, raw := range orphanServerToolResults(gjson.ParseBytes(content)) {
			orphans[id] = raw
		}
	}
	return orphans
}

type deferredRepair struct {
	kept, injected, fallback int
}

func (r deferredRepair) changed() bool { return r.kept+r.injected+r.fallback > 0 }

// normalizeDeferredServerTools uklada odlozone server tool tak, jak przyjmuje je
// Anthropic. Dziala na zadaniu juz po podmianie tur z cache.
func normalizeDeferredServerTools(body []byte, cached [][]byte) ([]byte, deferredRepair) {
	var repair deferredRepair
	messages := gjson.GetBytes(body, "messages")
	if !messages.IsArray() {
		return body, repair
	}
	items := messages.Array()
	roles := make([]string, len(items))
	parts := make([][]gjson.Result, len(items))
	resultsAt := make(map[string][]int)
	hasDeferred := false
	for i, item := range items {
		roles[i] = strings.ToLower(strings.TrimSpace(item.Get("role").String()))
		content := item.Get("content")
		if !content.IsArray() {
			continue
		}
		parts[i] = content.Array()
		for _, part := range parts[i] {
			if id, ok := serverToolResultID(part); ok {
				resultsAt[id] = append(resultsAt[id], i)
			}
			if roles[i] == "assistant" && strings.TrimSpace(part.Get("type").String()) == "server_tool_use" {
				hasDeferred = true
			}
		}
	}
	if !hasDeferred {
		return body, repair
	}
	var orphans map[string][]byte
	edits := make(map[int][][]byte)
	prepend := make(map[int][][]byte)
	for i := range items {
		if roles[i] != "assistant" || parts[i] == nil {
			continue
		}
		current := rawParts(parts[i])
		modified := false
		for _, use := range parts[i] {
			if strings.TrimSpace(use.Get("type").String()) != "server_tool_use" {
				continue
			}
			id := strings.TrimSpace(use.Get("id").String())
			if id == "" {
				continue
			}
			position, clientBefore, sameResult := deferredUseState(current, id)
			if position < 0 || (sameResult && !clientBefore) {
				continue
			}
			later := false
			for _, at := range resultsAt[id] {
				later = later || at > i
			}
			next := nextAssistantIndex(roles, i)
			if orphans == nil && !later {
				orphans = cachedOrphanServerToolResults(cached)
			}
			switch {
			case later:
				current = withoutServerToolResults(current, id)
				repair.kept++
			case next < 0 && awaitingToolResults(items, roles, i):
				current = withoutServerToolResults(current, id)
				repair.kept++
			case next >= 0 && orphans[id] != nil:
				current = withoutServerToolResults(current, id)
				prepend[next] = append(prepend[next], orphans[id])
				repair.injected++
			default:
				current = moveServerToolUseBeforeClientTools(current, id, strings.TrimSpace(use.Get("name").String()))
				repair.fallback++
			}
			modified = true
		}
		if modified {
			edits[i] = current
		}
	}
	if !repair.changed() {
		return body, repair
	}
	updated := body
	for i := range items {
		newParts, edited := edits[i]
		extra := prepend[i]
		if !edited && len(extra) == 0 {
			continue
		}
		if !edited {
			newParts = rawParts(parts[i])
			if parts[i] == nil {
				if text := items[i].Get("content"); text.Type == gjson.String && text.String() != "" {
					block, _ := sjson.SetBytes([]byte(`{"type":"text","text":""}`), "text", text.String())
					newParts = [][]byte{block}
				}
			}
		}
		joined := joinRawParts(append(append([][]byte(nil), extra...), newParts...))
		next, err := sjson.SetRawBytes(updated, "messages."+strconv.Itoa(i)+".content", joined)
		if err != nil {
			return body, deferredRepair{}
		}
		updated = next
	}
	if repair.injected > 0 || repair.fallback > 0 {
		log.Printf("claude-responses-replay: deferred server tool repaired | kept=%d injected=%d fallback=%d", repair.kept, repair.injected, repair.fallback)
	}
	return updated, repair
}

// deferredUseState opisuje server_tool_use o danym id w tresci tury: pozycje,
// czy przed nim jest tool_use klienta i czy tura zawiera jego wynik.
func deferredUseState(parts [][]byte, id string) (int, bool, bool) {
	position, clientBefore, sameResult := -1, false, false
	for index, raw := range parts {
		part := gjson.ParseBytes(raw)
		switch strings.TrimSpace(part.Get("type").String()) {
		case "tool_use":
			if position < 0 {
				clientBefore = true
			}
		case "server_tool_use":
			if position < 0 && strings.TrimSpace(part.Get("id").String()) == id {
				position = index
			}
		}
		if resultID, ok := serverToolResultID(part); ok && resultID == id {
			sameResult = true
		}
	}
	return position, clientBefore, sameResult
}

func nextAssistantIndex(roles []string, from int) int {
	for index := from + 1; index < len(roles); index++ {
		if roles[index] == "assistant" {
			return index
		}
	}
	return -1
}

// awaitingToolResults mowi, czy po turze from sa wylacznie wyniki narzedzi
// klienta. Wtedy zadanie kontynuuje odlozona ture i API samo wykona wyszukiwanie.
// Tekst w tej wiadomosci zamyka ture i wymaga wyniku.
func awaitingToolResults(items []gjson.Result, roles []string, from int) bool {
	if from+1 >= len(items) {
		return false
	}
	for index := from + 1; index < len(items); index++ {
		content := items[index].Get("content")
		if roles[index] != "user" || !content.IsArray() || len(content.Array()) == 0 {
			return false
		}
		for _, part := range content.Array() {
			if strings.TrimSpace(part.Get("type").String()) != "tool_result" {
				return false
			}
		}
	}
	return true
}

func withoutServerToolResults(parts [][]byte, id string) [][]byte {
	out := make([][]byte, 0, len(parts))
	for _, raw := range parts {
		if resultID, ok := serverToolResultID(gjson.ParseBytes(raw)); ok && resultID == id {
			continue
		}
		out = append(out, raw)
	}
	return out
}

// moveServerToolUseBeforeClientTools to awaryjny uklad, gdy wynik odlozonego
// wyszukiwania zginal: wyszukiwanie z pustym wynikiem przed narzedziami klienta.
// Dla innych server tool nie umiemy zbudowac pustego wyniku, wiec wywolanie
// znika z historii.
func moveServerToolUseBeforeClientTools(parts [][]byte, id, name string) [][]byte {
	var use []byte
	rest := make([][]byte, 0, len(parts))
	firstClient := -1
	for _, raw := range parts {
		part := gjson.ParseBytes(raw)
		typ := strings.TrimSpace(part.Get("type").String())
		if typ == "server_tool_use" && strings.TrimSpace(part.Get("id").String()) == id {
			if use == nil {
				use = raw
			}
			continue
		}
		if resultID, ok := serverToolResultID(part); ok && resultID == id {
			continue
		}
		if typ == "tool_use" && firstClient < 0 {
			firstClient = len(rest)
		}
		rest = append(rest, raw)
	}
	if use == nil || name != deferredWebSearchToolName {
		return rest
	}
	empty, _ := sjson.SetBytes([]byte(`{"type":"web_search_tool_result","tool_use_id":"","content":[]}`), "tool_use_id", id)
	if firstClient < 0 {
		firstClient = len(rest)
	}
	out := make([][]byte, 0, len(rest)+2)
	out = append(out, rest[:firstClient]...)
	out = append(out, use, empty)
	return append(out, rest[firstClient:]...)
}

func rawParts(parts []gjson.Result) [][]byte {
	out := make([][]byte, len(parts))
	for index, part := range parts {
		out[index] = []byte(part.Raw)
	}
	return out
}

func joinRawParts(parts [][]byte) []byte {
	size := 2
	for _, part := range parts {
		size += len(part) + 1
	}
	out := make([]byte, 0, size)
	out = append(out, '[')
	for index, part := range parts {
		if index > 0 {
			out = append(out, ',')
		}
		out = append(out, part...)
	}
	return append(out, ']')
}
