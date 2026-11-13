package main

import (
	"bytes"
	"log"
	"net/http"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginapi"
	"github.com/tidwall/gjson"
	"github.com/tidwall/sjson"
)

const replayUnavailableMessage = "Claude thinking replay is unavailable for this Responses turn; start a new session or restore the local replay cache"

// replayAppendAttempts ogranicza ponawianie zapisu po konflikcie CAS. Zapis
// przegrywa wyscig, gdy inne zadanie tej samej sesji zmieni generacje wpisu w
// trakcie trwania tury; bez ponowienia podpisy tej tury znikaly bez sladu.
const replayAppendAttempts = 4

var invalidClaudeToolIDCharacters = regexp.MustCompile(`[^a-zA-Z0-9_-]`)

type replayRuntime struct {
	mu       sync.Mutex
	cache    *replayCache
	attempts map[string]*replayAttempt
	clock    replayClock
	settings replaySettings
	// caches trzyma jeden obiekt cache na sciezke pliku przez caly czas zycia
	// pluginu: tury dokanczajace zapis po rekonfiguracji i nowe tury musza pisac
	// przez ten sam obiekt, bo persist zastepuje caly plik.
	caches map[string]*replayCache
}

// replaySettings to ustawienia, z ktorymi zbudowano biezacy cache.
type replaySettings struct {
	stateFile, legacyStateFile string
	ttl                        time.Duration
}
type replayAttempt struct {
	cache                 *replayCache
	key                   string
	snapshot              cacheSnapshot
	replayApplied, stream bool
	nonStreamBody         []byte
	streamState           *streamAccumulator
}
type replayRequirement struct{ toolCallID, signature string }
type replayContentAction uint8

const (
	replayContentClear replayContentAction = iota
	replayContentPreserve
	replayContentAppend
)

func newReplayRuntime(clocks ...replayClock) *replayRuntime {
	var clock replayClock
	if len(clocks) > 0 {
		clock = clocks[0]
	}
	return &replayRuntime{attempts: make(map[string]*replayAttempt), clock: resolveReplayClock(clock)}
}

// configure jest wolane przy rejestracji i przy kazdym MethodPluginReconfigure, a host
// wysyla je po kazdym zapisie config.yaml, takze bez zmiany ustawien pluginu. Tury
// w toku nie moga przez to znikac: z mapy attempts konczy je dopiero complete().
// Kazda sciezka pliku ma jeden obiekt cache: zmiana TTL lub legacy_state_file
// tylko aktualizuje TTL, a zmiana state_file przelacza na cache tej sciezki
// (istniejacy lub nowy). Tury w toku dokanczaja zapis do cache, z ktorym zaczely.
func (r *replayRuntime) configure(stateFile, legacyStateFile string, ttl time.Duration) error {
	settings := replaySettings{stateFile: canonicalReplayPath(stateFile), legacyStateFile: canonicalReplayPath(legacyStateFile), ttl: ttl}
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.cache != nil && r.settings == settings {
		return nil
	}
	cache := r.caches[settings.stateFile]
	if cache != nil {
		// Nowy TTL obowiazuje juz przy migracji legacy; przy bledzie cache wraca do
		// stanu sprzed wywolania, zgodnego z niezmienionymi r.settings.
		if err := cache.reconfigure(ttl, settings.legacyStateFile); err != nil {
			return err
		}
	} else {
		created, err := newReplayCache(settings.stateFile, settings.legacyStateFile, ttl, r.clock)
		if err != nil {
			return err
		}
		cache = created
		if r.caches == nil {
			r.caches = make(map[string]*replayCache)
		}
		r.caches[settings.stateFile] = cache
	}
	pending := 0
	if r.cache != nil && r.cache != cache {
		pending = len(r.attempts)
	}
	r.cache = cache
	r.settings = settings
	if r.attempts == nil {
		r.attempts = make(map[string]*replayAttempt)
	}
	if pending > 0 {
		log.Printf("claude-responses-replay: replay cache settings changed | pending_turns=%d finish_on_previous_cache=true", pending)
	}
	return nil
}

// canonicalReplayPath sprowadza rownowazne zapisy jednej sciezki (np. /a/./b, /a//b)
// do jednej postaci, zeby jeden plik mial jeden obiekt cache.
func canonicalReplayPath(path string) string {
	path = strings.TrimSpace(path)
	if path == "" {
		return ""
	}
	if abs, err := filepath.Abs(path); err == nil {
		return abs
	}
	return filepath.Clean(path)
}

func (r *replayRuntime) shutdown() {
	r.mu.Lock()
	r.attempts = make(map[string]*replayAttempt)
	r.mu.Unlock()
}

func (r *replayRuntime) prepare(req pluginapi.ReasoningReplayPrepareRequest) pluginapi.ReasoningReplayPrepareResponse {
	if !handlesReplayRequest(req) {
		return pluginapi.ReasoningReplayPrepareResponse{}
	}
	response := pluginapi.ReasoningReplayPrepareResponse{Handled: true}
	requestID, key := strings.TrimSpace(req.RequestID), replayCacheKey(req.Model, req.SessionID)
	requirements := exactReplayRequirements(req.OriginalRequest)
	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	if requestID == "" || cache == nil || key == "" {
		if len(requirements) > 0 {
			logReplayMiss(key, "reason=runtime-not-ready required="+strconv.Itoa(len(requirements)))
			return replayMissResponse(response)
		}
		return response
	}
	contents, snapshot := cache.get(key, r.clock())
	updated, matchedKeys, restored := restoreReplayContents(req.TranslatedRequest, contents)
	if !hasTrustedExactReplay(req.OriginalRequest, updated, matchedKeys) {
		logReplayMiss(key, describeReplayMiss(req.OriginalRequest, updated, matchedKeys, snapshot, len(contents)))
		return replayMissResponse(response)
	}
	// Porzadkowanie odlozonych wyszukiwan nie zmienia thinking ani tool_use, wiec
	// idzie po kontroli podpisow. Nie oznacza tez replayApplied: odrzucenie takiego
	// zadania nie swiadczy o zlym wpisie cache i nie moze go kasowac.
	updated, _ = normalizeDeferredServerTools(updated, contents)
	// Restore bez kluczy podpisow (np. sama tura web search) tez podmienia tresc
	// zadania, wiec odrzucenie jej przez upstream musi usunac wpis jak przy thinking.
	attempt := &replayAttempt{cache: cache, key: key, snapshot: snapshot, replayApplied: len(matchedKeys) > 0 || restored, stream: req.Stream}
	if req.Stream {
		attempt.streamState = newStreamAccumulator()
	}
	r.mu.Lock()
	r.attempts[requestID] = attempt
	r.mu.Unlock()
	response.Body = updated
	return response
}

func (r *replayRuntime) observe(req pluginapi.ReasoningReplayObservation) {
	r.mu.Lock()
	defer r.mu.Unlock()
	attempt := r.attempts[strings.TrimSpace(req.RequestID)]
	if attempt == nil {
		return
	}
	if attempt.stream {
		attempt.streamState.observe(req.Body)
	} else if len(req.Body) > 0 {
		attempt.nonStreamBody = append(attempt.nonStreamBody[:0], req.Body...)
	}
}

func (r *replayRuntime) complete(req pluginapi.ReasoningReplayCompletion) error {
	r.mu.Lock()
	attempt := r.attempts[strings.TrimSpace(req.RequestID)]
	delete(r.attempts, strings.TrimSpace(req.RequestID))
	r.mu.Unlock()
	if attempt == nil || attempt.cache == nil {
		return nil
	}
	now := r.clock()
	if req.Outcome != pluginapi.ReasoningReplayOutcomeSucceeded {
		if attempt.replayApplied && (req.StatusCode == http.StatusBadRequest || req.StatusCode == http.StatusUnprocessableEntity) {
			_, err := attempt.cache.deleteIfUnchanged(attempt.key, attempt.snapshot, now)
			return err
		}
		logReplayDrop(attempt.key, "outcome-"+sanitizeStreamCause(string(req.Outcome)))
		return nil
	}
	var content []byte
	complete := false
	if attempt.stream {
		content, complete = attempt.streamState.content()
	} else if result := gjson.GetBytes(attempt.nonStreamBody, "content"); result.IsArray() {
		content, complete = []byte(result.Raw), true
	}
	if !complete {
		if attempt.stream {
			logReplayDrop(attempt.key, attempt.streamState.dropReason())
		} else {
			logReplayDrop(attempt.key, "non-stream-body-without-content")
		}
		return nil
	}
	switch classifyReplayContent(content) {
	case replayContentAppend:
		return storeReplayContent(attempt, content, now)
	case replayContentClear:
		_, err := attempt.cache.deleteIfUnchanged(attempt.key, attempt.snapshot, now)
		return err
	default:
		return nil
	}
}

// storeReplayContent dopisuje ture do cache, ponawiajac zapis po przegranym
// CAS. Ponowienie jest bezpieczne, bo appendReplayContent deduplikuje cale
// tablice, wiec powtorzony zapis tej samej tresci niczego nie dubluje.
func storeReplayContent(attempt *replayAttempt, content []byte, now time.Time) error {
	snapshot := attempt.snapshot
	for range replayAppendAttempts {
		stored, err := attempt.cache.appendIfUnchanged(attempt.key, snapshot, content, now)
		if err != nil || stored {
			return err
		}
		_, refreshed := attempt.cache.get(attempt.key, now)
		// Wpis zniknal w trakcie tury: kompakcja, TTL albo odrzucenie replayu
		// przez upstream. Ponowny zapis wskrzesilby go wbrew tej decyzji.
		if snapshot.found && !refreshed.found {
			logReplayDrop(attempt.key, "cas-entry-removed")
			return nil
		}
		snapshot = refreshed
	}
	logReplayDrop(attempt.key, "cas-retry-exhausted")
	return nil
}

// logReplayDrop raportuje ture, ktorej podpisane bloki nie trafily do cache.
// Kazdy taki przypadek grozi bledem replayu w nastepnym zadaniu tej sesji.
func logReplayDrop(key, reason string) {
	log.Printf("claude-responses-replay: signed thinking blocks not cached | reason=%s %s", reason, describeReplayKey(key))
}

// describeReplayKey rozklada klucz cache na czesci nadajace sie do logu.
func describeReplayKey(key string) string {
	parts := strings.Split(key, "\x00")
	if len(parts) != 3 {
		return "key=malformed"
	}
	session := parts[2]
	if len(session) > 24 {
		session = session[:24] + "..."
	}
	return "family=" + parts[1] + " session=" + session
}

func handlesReplayRequest(req pluginapi.ReasoningReplayPrepareRequest) bool {
	return strings.EqualFold(strings.TrimSpace(req.SourceFormat), "openai-response") && strings.EqualFold(strings.TrimSpace(req.ToFormat), "claude") && strings.EqualFold(strings.TrimSpace(req.AuthProvider), "claude") && strings.EqualFold(strings.TrimSpace(req.AuthKind), "oauth")
}
func replayMissResponse(response pluginapi.ReasoningReplayPrepareResponse) pluginapi.ReasoningReplayPrepareResponse {
	response.Terminate, response.StatusCode = true, http.StatusBadRequest
	response.ResponseHeaders = http.Header{"Content-Type": []string{"text/plain; charset=utf-8"}}
	response.ResponseBody = []byte(replayUnavailableMessage)
	return response
}

// replayCacheKey celowo NIE zawiera authID. Zmierzono na zywym API Anthropic, ze
// podpis bloku thinking jest przenosny miedzy kontami: blok podpisany przez jedno
// konto zostal przyjety (HTTP 200) w zadaniu uwierzytelnionym innym kontem, podczas
// gdy ten sam podpis z podmienionymi dwoma znakami dal HTTP 400 "Invalid signature
// in thinking block". Podpis dowodzi wiec pochodzenia od Claude, nie od credentiala.
// Wiazanie klucza z kontem powodowalo, ze przepiecie konta po 429 albo bledzie sieci
// gubilo caly dorobek podpisow sesji i konczylo sie fail-closed 400 po naszej stronie.
//
// Zakres izolacji po tej zmianie, opisany dokladnie, bez obiecywania wiecej niz daje kod:
// sessionID przychodzi z rdzenia juz opakowany prefiksem "caller:<hash klucza API>"
// (xaiReasoningReplayIsolateSessionKey), wiec dwoch roznych wywolujacych nie moze
// dzielic wpisow, a sesja bez klucza API jest wylaczana zamiast wpadac do wspolnej puli.
// Rozdzial POJEDYNCZYCH ROZMow tego samego wywolujacego opiera sie natomiast na
// identyfikatorze dostarczonym przez klienta (prompt_cache_key, window-id, turn-metadata);
// dla sciezki Claude rdzen nie ma tu zadnego fallbacku i przy braku identyfikatora zwraca
// pusty sessionID. Pusty klucz konczy sie wtedy bledem 400 tylko wtedy, gdy zadanie niesie
// wymagania exact replayu; bez nich prepare() przepuszcza zadanie niezmienione. Dwie rozmowy,
// ktore podaja ten sam prompt_cache_key, wspoldziela wpis - tak samo jak przed ta zmiana, gdy
// trafily na to samo konto. authID nie byl tu zabezpieczeniem, tylko rozdzielaczem zaleznym od
// tego, ktore konto akurat obsluzylo zadanie.
//
// Co ogranicza skutek wspoldzielenia wpisu, opisane scisle, bo dzialaja tu DWIE sciezki:
// exact replay przez hasTrustedExactReplay dopasowuje pary (tool_use id, signature) wziete
// z ZADANIA klienta, wiec tu odtwarzamy tresc wylacznie do podpisu, ktory klient juz posiada.
// Natomiast restoreReplayContents dziala takze przy PUSTEJ liscie wymagan i podstawia
// zapamietana ture po dopasowaniu czesci nie-thinking. Warunkiem jest kanonicznie identyczny
// tool_use: id, nazwa i argumenty - i tylko tyle kod sprawdza. Nie porownuje calej historii
// ani nie weryfikuje pochodzenia id, bo wszystkie te pola przychodza z zadania klienta.
// W normalnym przeplywie id pochodzi od Anthropic i jest unikalne, wiec dopasowanie oznacza
// te sama ture tej samej rozmowy obsluzona przez inne konto, czyli przypadek, ktory ta zmiana
// ma naprawiac. Klient, ktory swiadomie powtorzy prompt_cache_key razem z id, nazwa i
// argumentami, swiadomie wchodzi w ta sama sesje replayu. Granice pilnuje
// TestReplayRestoreWithoutRequirementsIsBoundToToolUseIdentity: inny tool_use id nie
// podstawia niczego i nie przenosi podpisu.
// Model zostaje w kluczu i nadal rozdziela modele.
func replayCacheKey(model, sessionID string) string {
	model, sessionID = strings.TrimSpace(model), strings.TrimSpace(sessionID)
	if model == "" || sessionID == "" {
		return ""
	}
	if suffixStart := strings.LastIndex(model, "("); suffixStart >= 0 && strings.HasSuffix(model, ")") {
		model = strings.TrimSpace(model[:suffixStart])
	}
	family := "claude:" + model
	return strings.Join([]string{"claude-thinking-replay", family, sessionID}, "\x00")
}

func exactReplayRequirements(payload []byte) []replayRequirement {
	if !gjson.ValidBytes(payload) {
		return nil
	}
	input := gjson.GetBytes(payload, "input")
	if !input.IsArray() {
		return nil
	}
	items, start := input.Array(), 0
	for index, item := range items {
		typ := strings.TrimSpace(item.Get("type").String())
		if typ == "" && item.Get("role").String() != "" {
			typ = "message"
		}
		if typ == "message" && strings.EqualFold(strings.TrimSpace(item.Get("role").String()), "user") {
			start = index + 1
		}
		// Codex multi-agent v2 wysyla kolejne polecenie dla podagenta jako
		// agent_message; translator zamienia je na wiadomosc uzytkownika, wiec po
		// stronie Claude zamyka ono poprzednia ture tak samo jak wiadomosc user.
		if typ == "agent_message" {
			start = index + 1
		}
	}
	pending, requirements := make([]string, 0, 1), make([]replayRequirement, 0, 1)
	for _, item := range items[start:] {
		switch strings.TrimSpace(item.Get("type").String()) {
		case "reasoning":
			encrypted := strings.TrimSpace(item.Get("encrypted_content").String())
			if strings.HasPrefix(encrypted, "claude-redacted-thinking:") {
				continue
			}
			if reasoningPartsHaveText(item.Get("summary")) || reasoningPartsHaveText(item.Get("content")) {
				pending = append(pending, encrypted)
			}
		case "function_call", "custom_tool_call", "tool_search_call":
			// Translator zamienia wylacznie klientowe tool_search_call na tool_use,
			// wiec tylko one wiaza podpis; hostowane nie maja bloku po stronie Claude.
			if typ := strings.TrimSpace(item.Get("type").String()); typ == "tool_search_call" &&
				strings.TrimSpace(item.Get("execution").String()) != "client" {
				continue
			}
			if len(pending) == 0 {
				continue
			}
			callID := sanitizeClaudeToolID(strings.TrimSpace(item.Get("call_id").String()))
			for _, signature := range pending {
				requirements = append(requirements, replayRequirement{callID, signature})
			}
			pending = nil
		}
	}
	return requirements
}
func reasoningPartsHaveText(parts gjson.Result) bool {
	if !parts.IsArray() {
		return false
	}
	for _, part := range parts.Array() {
		if strings.TrimSpace(part.Get("text").String()) != "" {
			return true
		}
	}
	return false
}

func restoreReplayContents(body []byte, contents [][]byte) ([]byte, map[string]struct{}, bool) {
	updated, keys, restored := append([]byte(nil), body...), make(map[string]struct{}), false
	for _, content := range contents {
		var matched, changed bool
		updated, matched, changed = restoreReplayContent(updated, content)
		restored = restored || changed
		if matched {
			for key := range replayContentKeys(content) {
				keys[key] = struct{}{}
			}
		}
	}
	return updated, keys, restored
}
func restoreReplayContent(body, cached []byte) ([]byte, bool, bool) {
	cachedTurn, ok := nonThinkingContentParts(gjson.ParseBytes(cached))
	if !ok {
		return body, false, false
	}
	messages := gjson.GetBytes(body, "messages")
	if !messages.IsArray() {
		return body, false, false
	}
	items := messages.Array()
	for index := len(items) - 1; index >= 0; index-- {
		message := items[index]
		if !strings.EqualFold(strings.TrimSpace(message.Get("role").String()), "assistant") {
			continue
		}
		content := message.Get("content")
		if replayJSONEqual([]byte(content.Raw), cached) {
			return body, true, false
		}
		currentTurn, currentOK := nonThinkingContentParts(content)
		if !currentOK || !currentTurn.matches(cachedTurn) {
			continue
		}
		updated, err := sjson.SetRawBytes(body, "messages."+strconv.Itoa(index)+".content", cached)
		if err != nil {
			return body, false, false
		}
		return updated, true, true
	}
	return body, false, false
}

// replayTurnShape to tresc tury bez thinking, w postaci porownywalnej z tym, co
// translator odtwarza z historii Responses.
//
// Bloki wyszukiwania sa trzymane osobno od reszty, bo ich pozycja nie jest
// stabilna: Claude zwraca je w swojej kolejnosci (np. stu,stu,wsr,wsr albo
// stu przed tool_use), a Codex zapisuje kazde wyszukiwanie jako jeden
// web_search_call w chwili jego zakonczenia, wiec translator odtwarza pary
// stu,wsr w innym ukladzie (zmierzone 2026-10-05, rozmowa 01a10bae). Tozsamosc
// wyszukiwania niesie id nadane przez Anthropic, wiec porownujemy zbior tych id.
// Tekst i tool_use klienta zostaja porownywane scisle w kolejnosci.
type replayTurnShape struct {
	parts         [][]byte
	searchUses    map[string]string
	searchResults map[string]struct{}
}

// matches porownuje ture z historii klienta (current) z tura z cache.
// Translator dodaje pusty web_search_tool_result do kazdego server_tool_use,
// takze gdy Claude nie zwrocil wyniku, wiec wyniki musza jedynie nalezec do
// wyszukiwan tej samej tury.
// Wyjatkiem jest tura z cache, ktora zaczyna sie od wyniku wyszukiwania
// odlozonego w poprzedniej turze (deferred.go). Codex tego wyniku nie zna, wiec
// po stronie klienta go nie ma; jego tozsamosc niesie tool_use_id.
func (current replayTurnShape) matches(cached replayTurnShape) bool {
	if !canonicalPartsEqual(current.parts, cached.parts) || len(current.searchUses) != len(cached.searchUses) {
		return false
	}
	for id, name := range cached.searchUses {
		if currentName, ok := current.searchUses[id]; !ok || currentName != name {
			return false
		}
	}
	for id := range current.searchResults {
		if _, ok := current.searchUses[id]; !ok {
			return false
		}
	}
	return true
}

// nonThinkingContentParts zwraca ksztalt tury. Drugi wynik mowi, czy tura ma
// tozsamosc nadana przez Claude (tool_use albo server_tool_use id); bez niej
// podmiana na podstawie samego tekstu bylaby zgadywaniem.
func nonThinkingContentParts(content gjson.Result) (replayTurnShape, bool) {
	shape := replayTurnShape{searchUses: make(map[string]string), searchResults: make(map[string]struct{})}
	if !content.IsArray() {
		return shape, false
	}
	parts, hasTool := make([][]byte, 0, len(content.Array())), false
	var text strings.Builder
	pendingText := false
	flushText := func() bool {
		if !pendingText {
			return true
		}
		canonical, ok := canonicalReplayTextPart(text.String())
		text.Reset()
		pendingText = false
		if !ok {
			return false
		}
		parts = append(parts, canonical)
		return true
	}
	for _, part := range content.Array() {
		switch strings.TrimSpace(part.Get("type").String()) {
		case "thinking", "redacted_thinking":
			continue
		case "text":
			// Claude dzieli odpowiedz z cytowaniami na wiele blokow text, a
			// translator skleja je w jedna wiadomosc Responses. Porownujemy wiec
			// sklejona tresc kolejnych blokow, nie ich podzial.
			text.WriteString(part.Get("text").String())
			pendingText = true
			continue
		case "server_tool_use":
			// Id nadaje Anthropic i jest unikalne. input pomijamy, bo translator
			// odtwarza tylko query, a klient moze je przeksztalcic (queries, open_page).
			id := strings.TrimSpace(part.Get("id").String())
			if id == "" {
				return shape, false
			}
			if _, duplicate := shape.searchUses[id]; duplicate {
				return shape, false
			}
			shape.searchUses[id] = part.Get("name").String()
			hasTool = true
			continue
		case "web_search_tool_result":
			// Codex nie przechowuje wynikow (WebSearchCall ma tylko id/status/action),
			// wiec translator odtwarza blok z pustym content i bez caller. Oryginal,
			// ktory Anthropic kaze odeslac bez zmian, jest tylko w cache; dopasowanie
			// po tool_use_id pozwala go podstawic.
			id := strings.TrimSpace(part.Get("tool_use_id").String())
			if id == "" {
				return shape, false
			}
			shape.searchResults[id] = struct{}{}
			continue
		case "tool_use":
			if strings.TrimSpace(part.Get("id").String()) == "" {
				return shape, false
			}
			hasTool = true
		}
		if !flushText() {
			return shape, false
		}
		canonical, ok := canonicalReplayPart(part)
		if !ok {
			return shape, false
		}
		parts = append(parts, canonical)
	}
	if !flushText() {
		return shape, false
	}
	shape.parts = parts
	return shape, hasTool
}
func canonicalReplayTextPart(text string) ([]byte, bool) {
	canonical := []byte(`{"type":"text","text":""}`)
	canonical, _ = sjson.SetBytes(canonical, "text", text)
	return canonicalJSON(canonical)
}
func canonicalReplayPart(part gjson.Result) ([]byte, bool) {
	switch strings.TrimSpace(part.Get("type").String()) {
	case "text":
		return canonicalReplayTextPart(part.Get("text").String())
	case "tool_use":
		id, input := strings.TrimSpace(part.Get("id").String()), part.Get("input")
		if id == "" || !input.Exists() || !input.IsObject() {
			return nil, false
		}
		canonical := []byte(`{"type":"tool_use","id":"","name":"","input":{}}`)
		canonical, _ = sjson.SetBytes(canonical, "id", id)
		canonical, _ = sjson.SetBytes(canonical, "name", part.Get("name").String())
		canonical, _ = sjson.SetRawBytes(canonical, "input", []byte(input.Raw))
		return canonicalJSON(canonical)
	default:
		return canonicalJSON([]byte(part.Raw))
	}
}
func canonicalPartsEqual(left, right [][]byte) bool {
	if len(left) != len(right) {
		return false
	}
	for i := range left {
		if !bytes.Equal(left[i], right[i]) {
			return false
		}
	}
	return true
}

func replayContentKeys(content []byte) map[string]struct{} {
	keys, root := make(map[string]struct{}), gjson.ParseBytes(content)
	if !root.IsArray() {
		return keys
	}
	var signatures, ids []string
	for _, part := range root.Array() {
		switch strings.TrimSpace(part.Get("type").String()) {
		case "thinking":
			if value := strings.TrimSpace(part.Get("signature").String()); value != "" {
				signatures = append(signatures, value)
			}
		case "tool_use":
			if value := strings.TrimSpace(part.Get("id").String()); value != "" {
				ids = append(ids, value)
			}
		}
	}
	for _, signature := range signatures {
		for _, id := range ids {
			keys[exactReplayKey(id, signature)] = struct{}{}
		}
	}
	return keys
}
func hasTrustedExactReplay(original, translated []byte, keys map[string]struct{}) bool {
	for _, requirement := range exactReplayRequirements(original) {
		if _, ok := keys[exactReplayKey(requirement.toolCallID, requirement.signature)]; !ok || !translatedHasExactReplay(translated, requirement) {
			return false
		}
	}
	return true
}

// describeReplayMiss nazywa powod odrzucenia tury po stronie odczytu. Wolane
// wylacznie po stwierdzonej porazce, wiec powtorzenie petli z
// hasTrustedExactReplay nie obciaza normalnej sciezki.
//
// Bez tego trzy rozne przyczyny wygladaly z zewnatrz identycznie: pojedyncze
// 400 bez sladu w logu. Rozroznienie jest tu wazniejsze niz zwiezlosc, bo
// decyduje, czy szukac bledu w cache, w dopasowaniu, czy w ksztalcie zadania.
func describeReplayMiss(original, translated []byte, keys map[string]struct{}, snapshot cacheSnapshot, cachedTurns int) string {
	requirements := exactReplayRequirements(original)
	matched, missingKey, shapeMismatch := 0, 0, 0
	for _, requirement := range requirements {
		if _, ok := keys[exactReplayKey(requirement.toolCallID, requirement.signature)]; !ok {
			missingKey++
			continue
		}
		if !translatedHasExactReplay(translated, requirement) {
			shapeMismatch++
			continue
		}
		matched++
	}

	reason := "unknown"
	switch {
	case !snapshot.found:
		// Wpisu nie bylo wcale: nowa sesja albo wygasniecie po TTL.
		reason = "no-cache-entry"
	case cachedTurns == 0:
		reason = "empty-cache-entry"
	case missingKey > 0 && matched == 0 && shapeMismatch == 0:
		// Cache zyje, ale zadna zapisana tura nie odpowiada wiadomosci z zadania.
		reason = "no-cached-turn-matched"
	case missingKey > 0:
		reason = "signature-not-in-cache"
	case shapeMismatch > 0:
		// Podmiana sie udala, ale wynik nie ma podpisanego thinking przy tool_use.
		reason = "translated-shape-mismatch"
	}

	return "reason=" + reason +
		" required=" + strconv.Itoa(len(requirements)) +
		" matched=" + strconv.Itoa(matched) +
		" missing_key=" + strconv.Itoa(missingKey) +
		" shape_mismatch=" + strconv.Itoa(shapeMismatch) +
		" cached_turns=" + strconv.Itoa(cachedTurns) +
		" restored_keys=" + strconv.Itoa(len(keys)) +
		" entry_found=" + strconv.FormatBool(snapshot.found)
}

// logReplayMiss raportuje ture odrzucona przy odczycie. Nie loguje podpisow ani
// tresci rozmowy: same liczby i zdiagnozowany powod.
func logReplayMiss(key, details string) {
	log.Printf("claude-responses-replay: exact replay unavailable | %s %s", details, describeReplayKey(key))
}
func translatedHasExactReplay(body []byte, requirement replayRequirement) bool {
	messages := gjson.GetBytes(body, "messages")
	if !messages.IsArray() {
		return false
	}
	for _, message := range messages.Array() {
		if strings.TrimSpace(message.Get("role").String()) != "assistant" {
			continue
		}
		content := message.Get("content")
		if !content.IsArray() || !contentHasToolCall(content, requirement.toolCallID) {
			continue
		}
		for _, part := range content.Array() {
			if strings.TrimSpace(part.Get("type").String()) == "thinking" && part.Get("thinking").String() != "" && strings.TrimSpace(part.Get("signature").String()) == requirement.signature {
				return true
			}
		}
	}
	return false
}
func contentHasToolCall(content gjson.Result, id string) bool {
	for _, part := range content.Array() {
		if strings.TrimSpace(part.Get("type").String()) == "tool_use" && strings.TrimSpace(part.Get("id").String()) == id {
			return true
		}
	}
	return false
}
func exactReplayKey(id, signature string) string {
	return strings.TrimSpace(id) + "\x00" + strings.TrimSpace(signature)
}
func sanitizeClaudeToolID(id string) string {
	return invalidClaudeToolIDCharacters.ReplaceAllString(id, "_")
}

func classifyReplayContent(content []byte) replayContentAction {
	if replayableContent(content) {
		return replayContentAppend
	}
	root := gjson.ParseBytes(content)
	if !root.IsArray() {
		return replayContentPreserve
	}
	// Kompakcja przepisuje historie rozmowy, wiec zgromadzone podpisy przestaja
	// odpowiadac tresci wysylanej w kolejnych zadaniach i wpis trzeba usunac.
	// Kazda inna odpowiedz bez tool_use, w tym zwykly tekst, zostawia cache
	// nietkniety: Anthropic sam filtruje nadmiarowe bloki thinking i rozlicza
	// tylko te faktycznie uzyte, a tool calls tej samej tury nadal ich wymagaja.
	compaction, toolUse := false, false
	for _, part := range root.Array() {
		switch strings.TrimSpace(part.Get("type").String()) {
		case "compaction":
			compaction = true
		case "tool_use":
			toolUse = toolUse || strings.TrimSpace(part.Get("id").String()) != ""
		}
	}
	if compaction && !toolUse {
		return replayContentClear
	}
	return replayContentPreserve
}
func replayableContent(content []byte) bool {
	root := gjson.ParseBytes(content)
	if !root.IsArray() {
		return false
	}
	thinking, tool, searchUse, searchResults, compaction := false, false, false, false, false
	for _, part := range root.Array() {
		switch strings.TrimSpace(part.Get("type").String()) {
		case "thinking":
			thinking = thinking || strings.TrimSpace(part.Get("signature").String()) != ""
		case "tool_use":
			tool = tool || strings.TrimSpace(part.Get("id").String()) != ""
		case "server_tool_use":
			searchUse = searchUse || strings.TrimSpace(part.Get("id").String()) != ""
		case "web_search_tool_result":
			searchResults = searchResults || webSearchResultHasEncryptedContent(part.Get("content"))
		case "compaction":
			compaction = true
		}
	}
	// Tura z prawdziwymi wynikami wyszukiwania tez trafia do cache: bez tego
	// kazda kolejna tura pokazuje Claude te wyszukiwania jako puste.
	// Tura z wynikiem wyszukiwania odlozonego w poprzedniej turze tez: to jedyne
	// miejsce, w ktorym ten wynik istnieje, a bez niego Anthropic odrzuca historie.
	// Kompakcja przepisuje historie, wiec wtedy wynik nie ma do czego wrocic i
	// classifyReplayContent musi dalej czyscic wpis.
	deferredResult := !compaction && len(orphanServerToolResults(root)) > 0
	return (thinking && tool) || (searchUse && searchResults) || deferredResult
}
func webSearchResultHasEncryptedContent(content gjson.Result) bool {
	if !content.IsArray() {
		return false
	}
	for _, entry := range content.Array() {
		if strings.TrimSpace(entry.Get("encrypted_content").String()) != "" {
			return true
		}
	}
	return false
}
