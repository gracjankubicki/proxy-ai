package main

import (
	"bytes"
	"sort"
	"strconv"
	"strings"

	"github.com/tidwall/gjson"
	"github.com/tidwall/sjson"
)

type streamBlock struct {
	raw                                                                               []byte
	text, thinking, signature, input, compaction                                      strings.Builder
	textInitialized, thinkingInitialized, signatureInitialized, compactionInitialized bool
	hasInputDelta, finished                                                           bool
	// citations zbiera obiekty z citations_delta (odpowiedz po web search).
	// Anthropic wymaga odeslania ich bez zmian, razem z encrypted_index.
	citations            [][]byte
	citationsInitialized bool
}
type streamAccumulator struct {
	blocks                                       map[int]*streamBlock
	observed, complete, upstreamError, abandoned bool
	bytesUsed                                    int
	// abandonCause zapamietuje pierwsza przyczyne porzucenia tury. Bez niej
	// sciezki abandoned, brak message_stop i blad odtworzenia bloku sa z zewnatrz
	// nierozroznialne, a plugin gubi ture po cichu.
	abandonCause string
}

func newStreamAccumulator() *streamAccumulator {
	return &streamAccumulator{blocks: make(map[int]*streamBlock)}
}

func (a *streamAccumulator) observe(chunk []byte) {
	for _, line := range bytes.Split(chunk, []byte("\n")) {
		line = bytes.TrimSpace(line)
		if !bytes.HasPrefix(line, []byte("data:")) {
			continue
		}
		payload := bytes.TrimSpace(line[len("data:"):])
		if len(payload) == 0 || bytes.Equal(payload, []byte("[DONE]")) {
			continue
		}
		if !gjson.ValidBytes(payload) {
			a.abandon("invalid-json")
			continue
		}
		root := gjson.ParseBytes(payload)
		switch root.Get("type").String() {
		case "message_start":
			a.observed = true
		case "content_block_start":
			if !a.abandoned {
				a.observeBlockStart(root)
			}
		case "content_block_delta":
			if !a.abandoned {
				a.observeBlockDelta(root)
			}
		case "content_block_stop":
			if !a.abandoned {
				a.finishBlock(int(root.Get("index").Int()))
			}
		case "message_stop":
			a.complete = true
		case "error":
			a.upstreamError = true
			a.abandon("upstream-error-event")
		}
	}
}
func (a *streamAccumulator) observeBlockStart(root gjson.Result) {
	index, block := int(root.Get("index").Int()), root.Get("content_block")
	if !block.IsObject() {
		a.abandon("block-start-not-object")
		return
	}
	if len(a.blocks) >= cacheMaxBlocksPerTurn {
		a.abandon("too-many-blocks")
		return
	}
	if _, exists := a.blocks[index]; exists {
		a.abandon("duplicate-block-index")
		return
	}
	raw := []byte(block.Raw)
	if !a.reserveBytes(len(raw)) {
		return
	}
	a.blocks[index] = &streamBlock{raw: append([]byte(nil), raw...)}
}
func (a *streamAccumulator) observeBlockDelta(root gjson.Result) {
	block, ok := a.blocks[int(root.Get("index").Int())]
	if !ok {
		a.abandon("delta-for-unknown-block")
		return
	}
	delta := root.Get("delta")
	switch delta.Get("type").String() {
	case "text_delta":
		a.appendText(block, &block.text, &block.textInitialized, "text", delta.Get("text").String())
	case "thinking_delta":
		a.appendText(block, &block.thinking, &block.thinkingInitialized, "thinking", delta.Get("thinking").String())
	case "signature_delta":
		a.appendText(block, &block.signature, &block.signatureInitialized, "signature", delta.Get("signature").String())
	case "input_json_delta":
		suffix := delta.Get("partial_json").String()
		if a.reserveBytes(len(suffix)) {
			block.input.WriteString(suffix)
			block.hasInputDelta = true
		}
	case "compaction_delta":
		a.appendText(block, &block.compaction, &block.compactionInitialized, "content", delta.Get("content").String())
	case "citations_delta":
		a.appendCitation(block, delta.Get("citation"))
	default:
		a.abandon("unknown-delta:" + sanitizeStreamCause(delta.Get("type").String()))
	}
}
func (a *streamAccumulator) appendCitation(block *streamBlock, citation gjson.Result) {
	if !citation.IsObject() {
		a.abandon("citation-not-object")
		return
	}
	if !block.citationsInitialized {
		for _, initial := range gjson.GetBytes(block.raw, "citations").Array() {
			if !a.reserveBytes(len(initial.Raw)) {
				return
			}
			block.citations = append(block.citations, []byte(initial.Raw))
		}
		block.citationsInitialized = true
	}
	if a.reserveBytes(len(citation.Raw)) {
		block.citations = append(block.citations, []byte(citation.Raw))
	}
}
func (a *streamAccumulator) appendText(block *streamBlock, builder *strings.Builder, initialized *bool, path, suffix string) {
	if !*initialized {
		initial := gjson.GetBytes(block.raw, path).String()
		if !a.reserveBytes(len(initial)) {
			return
		}
		builder.WriteString(initial)
		*initialized = true
	}
	if a.reserveBytes(len(suffix)) {
		builder.WriteString(suffix)
	}
}
func (a *streamAccumulator) finishBlock(index int) {
	block, ok := a.blocks[index]
	if !ok {
		a.abandon("stop-for-unknown-block")
		return
	}
	// Anthropic streamuje tool_use bez argumentow jako input {} w content_block_start
	// plus input_json_delta z pustym partial_json. Pusty akumulat oznacza brak
	// argumentow, wiec zostaje input ze startu bloku; porzucenie tury gubiloby
	// podpisane thinking i nastepna tura konczylaby sie bledem replay.
	// Tylko dokladnie pusty akumulat: same biale znaki to niepoprawny JSON i dalej
	// porzucaja ture. Gdy start bloku nie niesie obiektu input, uzupelniamy {},
	// bo canonicalReplayPart odrzuca tool_use bez input i cache bylby bezuzyteczny.
	if block.hasInputDelta && block.input.Len() == 0 {
		if gjson.GetBytes(block.raw, "input").IsObject() {
			block.hasInputDelta = false
		} else {
			block.input.WriteString("{}")
		}
	}
	if block.hasInputDelta && !gjson.Valid(block.input.String()) {
		a.abandon("invalid-tool-input-json")
		return
	}
	block.finished = true
}
func (a *streamAccumulator) reserveBytes(count int) bool {
	if count < 0 || a.bytesUsed > cacheMaxBytesPerSession-count {
		a.abandon("byte-budget-exceeded")
		return false
	}
	a.bytesUsed += count
	return true
}
func (a *streamAccumulator) abandon(cause string) {
	if a.abandonCause == "" {
		a.abandonCause = cause
	}
	a.abandoned, a.blocks, a.bytesUsed = true, nil, 0
}

// sanitizeStreamCause ogranicza tekst pochodzacy z odpowiedzi dostawcy, zanim
// trafi do logu.
func sanitizeStreamCause(value string) string {
	value = strings.TrimSpace(value)
	if value == "" {
		return "empty"
	}
	if len(value) > 40 {
		value = value[:40]
	}
	var builder strings.Builder
	for _, r := range value {
		switch {
		case r >= 'a' && r <= 'z', r >= 'A' && r <= 'Z', r >= '0' && r <= '9', r == '_', r == '-', r == '.':
			builder.WriteRune(r)
		default:
			builder.WriteRune('?')
		}
	}
	return builder.String()
}

// dropReason nazywa powod, dla ktorego tura nie trafi do cache.
func (a *streamAccumulator) dropReason() string {
	switch {
	case a == nil:
		return "no-stream-state"
	case a.abandonCause != "":
		return a.abandonCause
	case !a.observed:
		return "no-message-start"
	case !a.complete:
		return "no-message-stop"
	default:
		return "unknown"
	}
}
func (a *streamAccumulator) content() ([]byte, bool) {
	if !a.observed || !a.complete || a.upstreamError || a.abandoned {
		return nil, false
	}
	indexes := make([]int, 0, len(a.blocks))
	for index := range a.blocks {
		indexes = append(indexes, index)
	}
	sort.Ints(indexes)
	wrapper := []byte(`{"items":[]}`)
	for _, index := range indexes {
		block := a.blocks[index]
		if !block.finished {
			a.abandonCause = "unfinished-block"
			return nil, false
		}
		raw := append([]byte(nil), block.raw...)
		var err error
		if block.textInitialized {
			raw, err = sjson.SetBytes(raw, "text", block.text.String())
		}
		if err == nil && block.thinkingInitialized {
			raw, err = sjson.SetBytes(raw, "thinking", block.thinking.String())
		}
		if err == nil && block.signatureInitialized {
			raw, err = sjson.SetBytes(raw, "signature", block.signature.String())
		}
		if err == nil && block.hasInputDelta {
			raw, err = sjson.SetRawBytes(raw, "input", []byte(block.input.String()))
		}
		if err == nil && block.compactionInitialized {
			raw, err = sjson.SetBytes(raw, "content", block.compaction.String())
		}
		if err == nil && block.citationsInitialized {
			raw, err = sjson.SetRawBytes(raw, "citations", append(append([]byte("["), bytes.Join(block.citations, []byte(","))...), ']'))
		}
		if err != nil || !gjson.ValidBytes(raw) {
			a.abandonCause = "block-rebuild-failed"
			return nil, false
		}
		wrapper, err = sjson.SetRawBytes(wrapper, "items."+strconv.Itoa(index), raw)
		if err != nil {
			a.abandonCause = "block-merge-failed"
			return nil, false
		}
	}
	content := []byte(gjson.GetBytes(wrapper, "items").Raw)
	if !validReplayContent(content) {
		a.abandonCause = "invalid-replay-content"
		return content, false
	}
	return content, true
}
