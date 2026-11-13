"""Port TS1 (Claude stop reasons + parallel_tool_calls) onto a clean upstream checkout.

Usage: python3 port.py <upstream-repo> <local-core>
Applies the same textual edits as the local patch; every anchor must match once.
New test files and the rewritten web search history helpers are copied from the
local core.
"""
import shutil, sys

UP, LOCAL = sys.argv[1], sys.argv[2]


def edit(path, pairs):
    full = f"{UP}/{path}"
    text = open(full).read()
    for old, new in pairs:
        count = text.count(old)
        if count != 1:
            raise SystemExit(f"{path}: anchor matched {count}x:\n{old[:200]}")
        text = text.replace(old, new)
    open(full, "w").write(text)


def local_block(path, start, end):
    text = open(f"{LOCAL}/{path}").read()
    s = text.index(start)
    e = text.index(end, s)
    return text[s:e]


R = "internal/translator/claude/openai/responses/claude_openai-responses_response.go"
Q = "internal/translator/claude/openai/responses/claude_openai-responses_request.go"
W = "internal/translator/claude/openai/responses/claude_openai-responses_web_search.go"
C = "internal/translator/claude/openai/chat-completions/claude_openai_response.go"
X = "internal/runtime/executor/claude_executor_execute.go"
H = "sdk/api/handlers/openai/openai_handlers.go"

# --- response.go: stop reason helpers (copied from local) ---
up = open(f"{UP}/{R}").read()
old_helpers_start = up.index("func claudeResponsesIncompleteDetails(stopReason string)")
old_helpers_end = up.index("func claudeResponsesTerminalState(stopReason string)")
old_terminal_end = up.index("\n}\n", old_helpers_end) + 3
new_helpers = local_block(R, "func claudeResponsesIncompleteDetails(stopReason string)", "func claudeResponsesTerminalState(stopReason string)")
new_terminal = local_block(R, "func claudeResponsesTerminalState(stopReason string)", "\n}\n") + "\n}\n"
up = up[:old_helpers_start] + new_helpers + new_terminal + up[old_terminal_end:]
open(f"{UP}/{R}", "w").write(up)

edit(R, [
    ("""			if item := st.WebSearchByToolID[cb.Get("tool_use_id").String()]; item != nil {
				item.Results = claudeWebSearchResultsToResponses(cb.Get("content"))
			} else {""",
     local_block(R, """			toolUseID := cb.Get("tool_use_id").String()
			if item := st.WebSearchByToolID[toolUseID]; item != nil {""", """			} else {
				log.Debugf("claude->responses: web_search_tool_result without matching server_tool_use at block %d", idx)""") + "\t\t\t} else {"),
    ("""				out = append(out, st.finalizeWebSearchWithStatus(item, toolStatus, nextSeq)...)""",
     """				out = append(out, st.finalizeWebSearchWithStatus(item, claudeResponsesWebSearchStatus(st.StopReason, toolStatus, len(item.Results) > 0), nextSeq)...)"""),
    ("""		completed, _ = sjson.SetBytes(completed, "response.status", responseStatus)
		if len(incompleteDetails) > 0 {
			completed, _ = sjson.SetRawBytes(completed, "response.incomplete_details", incompleteDetails)
		}
""", """		completed, _ = sjson.SetBytes(completed, "response.status", responseStatus)
		if len(incompleteDetails) > 0 {
			completed, _ = sjson.SetRawBytes(completed, "response.incomplete_details", incompleteDetails)
		}
		if claudeStopReasonContextWindowExceeded(st.StopReason) {
			completed, _ = sjson.SetRawBytes(completed, "response.error", claudeResponsesContextWindowError())
		}
		if claudeStopReasonPauseTurn(st.StopReason) {
			completed, _ = sjson.SetBytes(completed, "response.end_turn", false)
		}
"""),
    ("""				if item := webSearchByToolID[cb.Get("tool_use_id").String()]; item != nil {
					item.results = claudeWebSearchResultsToResponses(cb.Get("content"))
				} else {""",
     local_block(R, """				toolUseID := cb.Get("tool_use_id").String()
				if item := webSearchByToolID[toolUseID]; item != nil {""", """				} else {
					log.Debugf""") + "\t\t\t\t} else {"),
    ("""	out, _ = sjson.SetBytes(out, "status", responseStatus)
	if len(incompleteDetails) > 0 {
		out, _ = sjson.SetRawBytes(out, "incomplete_details", incompleteDetails)
	}
""", """	out, _ = sjson.SetBytes(out, "status", responseStatus)
	if len(incompleteDetails) > 0 {
		out, _ = sjson.SetRawBytes(out, "incomplete_details", incompleteDetails)
	}
	if claudeStopReasonContextWindowExceeded(stopReason) {
		out, _ = sjson.SetRawBytes(out, "error", claudeResponsesContextWindowError())
	}
	if claudeStopReasonPauseTurn(stopReason) {
		out, _ = sjson.SetBytes(out, "end_turn", false)
	}
"""),
    ("""		if responseStatus == "incomplete" && i == len(outputItems)-1 {""",
     """		if (responseStatus == "incomplete" || responseStatus == "failed") && i == len(outputItems)-1 {"""),
    ("""			item = buildResponsesWebSearchCallItem(outputItem.callID, claudeWebSearchQuery(outputItem.args.String()), outputItem.results)
			item, _ = sjson.SetBytes(item, "status", itemStatus)""",
     """			item = buildResponsesWebSearchCallItem(outputItem.callID, claudeWebSearchQuery(outputItem.args.String()), outputItem.results)
			item, _ = sjson.SetBytes(item, "status", claudeResponsesWebSearchStatus(stopReason, itemStatus, len(outputItem.results) > 0))"""),
])

# --- web_search.go: replace converter + add history helpers (from local) ---
up = open(f"{UP}/{W}").read()
s = up.index("// convertResponsesWebSearchCallToClaudeBlocks is the inverse")
e = up.index("// responsesWebSearchCallQuery reads")
up = up[:s] + local_block(W, "// convertResponsesWebSearchCallToClaudeBlocks is the inverse", "// responsesWebSearchCallQuery reads") + up[e:]
open(f"{UP}/{W}", "w").write(up)

# --- request.go ---
edit(Q, [
    ("""	unmappedItemTypes := map[string]int{}

	for _, item := range inputItems {""", """	unmappedItemTypes := map[string]int{}
	webSearchHistory := scanResponsesWebSearchHistory(inputItems)

	for itemIndex, item := range inputItems {"""),
    ("""			if blocks := convertResponsesWebSearchCallToClaudeBlocks(item); len(blocks) > 0 {""",
     """			if blocks := webSearchHistory.claudeBlocks(itemIndex, item); len(blocks) > 0 {"""),
    ("""	if toolChoice := root.Get("tool_choice"); toolChoice.Exists() {
		switch toolChoice.Type {
		case gjson.String:
			switch toolChoice.String() {
			case "auto":
				out, _ = sjson.SetRawBytes(out, "tool_choice", []byte(`{"type":"auto"}`))
			case "none":
				// Leave unset; implies no tools
""", """	toolChoiceNone := false
	if toolChoice := root.Get("tool_choice"); toolChoice.Exists() {
		switch toolChoice.Type {
		case gjson.String:
			switch toolChoice.String() {
			case "auto":
				out, _ = sjson.SetRawBytes(out, "tool_choice", []byte(`{"type":"auto"}`))
			case "none":
				// Leave unset; implies no tools
				toolChoiceNone = true
"""),
])
up = open(f"{UP}/{Q}").read()
anchor = '\treturn thinking.ApplyTranslatedSummaryToClaude(out, rawJSON, "openai-response", modelName), drops.Err()\n}\n'
if up.count(anchor) != 1:
    raise SystemExit("request.go: return anchor")
parallel = local_block(Q, "\t// parallel_tool_calls=false maps to Anthropic's disable_parallel_tool_use,", anchor)
forces = local_block(Q, "// responsesToolChoiceForcesTool reports", "\treturn false\n}\n") + "\treturn false\n}\n"
up = up.replace(anchor, parallel + anchor + "\n" + forces)
open(f"{UP}/{Q}", "w").write(up)

# --- chat-completions response ---
edit(C, [
    ("""	TrailingUsageSent bool
	// Tool calls accumulator for streaming""",
     """	TrailingUsageSent bool
	// ContextWindowExceeded is set once Claude stopped with
	// model_context_window_exceeded; the stream then ends with an error event
	// instead of a successful finish chunk.
	ContextWindowExceeded bool
	// Tool calls accumulator for streaming"""),
    ("""			if stopReason := delta.Get("stop_reason"); stopReason.Exists() {
				(*param).(*ConvertAnthropicResponseToOpenAIParams).FinishReason""",
     """			if stopReason := delta.Get("stop_reason"); stopReason.Exists() {
				if isClaudeContextWindowExceeded(stopReason.String()) {
					(*param).(*ConvertAnthropicResponseToOpenAIParams).ContextWindowExceeded = true
					return [][]byte{claudeContextWindowExceededChatError()}
				}
				(*param).(*ConvertAnthropicResponseToOpenAIParams).FinishReason"""),
    ("""		p := (*param).(*ConvertAnthropicResponseToOpenAIParams)
		if p.Usage.HasUsage && !p.TrailingUsageSent {""",
     """		p := (*param).(*ConvertAnthropicResponseToOpenAIParams)
		if p.ContextWindowExceeded {
			return [][]byte{}
		}
		if p.Usage.HasUsage && !p.TrailingUsageSent {"""),
    ("""	if usageTokens.HasUsage {
		promptTokens, completionTokens, totalTokens, cachedTokens, cachedCreationTokens := usageTokens.OpenAIUsage()
		out, _ = sjson.SetBytes(out, "usage.prompt_tokens", promptTokens)""",
     """	// The executor turns this body into an HTTP 400 for Chat Completions.
	if isClaudeContextWindowExceeded(stopReason) {
		return claudeContextWindowExceededChatError()
	}

	if usageTokens.HasUsage {
		promptTokens, completionTokens, totalTokens, cachedTokens, cachedCreationTokens := usageTokens.OpenAIUsage()
		out, _ = sjson.SetBytes(out, "usage.prompt_tokens", promptTokens)"""),
])
up = open(f"{UP}/{C}").read()
helper = local_block(C, "// claudeContextWindowExceededChatError is the OpenAI error object", "type claudeUsageTokens struct")
anchor = "type claudeUsageTokens struct"
if up.count(anchor) != 1:
    raise SystemExit("chat: usage anchor")
up = up.replace(anchor, helper + anchor)
open(f"{UP}/{C}", "w").write(up)

# --- executor ---
edit(X, [
    ("""	if responseFormat == sdktranslator.FormatOpenAIResponse {
		out = helps.EnsureResponsesUsageDetails(out)
	}
	resp = cliproxyexecutor.Response{Payload: out, Headers: httpResp.Header.Clone()}""",
     """	if responseFormat == sdktranslator.FormatOpenAIResponse {
		out = helps.EnsureResponsesUsageDetails(out)
	}
	// Chat Completions has no failed-response object: Claude's
	// model_context_window_exceeded becomes an HTTP 400 context_length_exceeded
	// error, a request fault that is not retried on another credential.
	if responseFormat == sdktranslator.FormatOpenAI && gjson.GetBytes(out, "error.code").String() == "context_length_exceeded" {
		return cliproxyexecutor.Response{}, statusErr{code: http.StatusBadRequest, msg: string(out)}
	}
	resp = cliproxyexecutor.Response{Payload: out, Headers: httpResp.Header.Clone()}"""),
])

# --- handler ---
edit(H, [
    ("""		chunk = bytes.TrimSpace(chunk[5:])
	}
	for _, choice := range gjson.GetBytes(chunk, "choices").Array() {""",
     """		chunk = bytes.TrimSpace(chunk[5:])
	}
	// A translated terminal error (for example Claude's
	// model_context_window_exceeded mapped to context_length_exceeded) already
	// ends the stream; it must not be followed by a second synthetic error.
	if !gjson.GetBytes(chunk, "choices").Exists() && gjson.GetBytes(chunk, "error").IsObject() {
		return true
	}
	for _, choice := range gjson.GetBytes(chunk, "choices").Array() {"""),
])

# --- tests: new files copied, changed upstream tests edited in place ---
for path in [
    "internal/translator/claude/openai/responses/claude_openai-responses_stop_reasons_test.go",
    "internal/translator/claude/openai/chat-completions/claude_openai_stop_reasons_test.go",
    "internal/runtime/executor/claude_executor_stop_reasons_test.go",
]:
    shutil.copy(f"{LOCAL}/{path}", f"{UP}/{path}")
for path in [
    "internal/translator/claude/openai/responses/claude_openai-responses_pause_test.go",
]:
    shutil.copy(f"{LOCAL}/{path}", f"{UP}/{path}")

ST = "internal/translator/claude/openai/responses/claude_openai-responses_server_tool_test.go"
up = open(f"{UP}/{ST}").read()
s = up.index("func TestWebSearchResultWithoutMatchingUseIsIgnored")
e = up.index("\n}\n", s) + 3
new_test = local_block(ST, "// A result block whose server_tool_use arrived in an earlier response", "\n}\n") + "\n}\n"
up = up[:s] + new_test.lstrip() + up[e:]
if '"bytes"' not in up.split(")")[0]:
    up = up.replace('import (\n\t"context"\n', 'import (\n\t"bytes"\n\t"context"\n', 1)
open(f"{UP}/{ST}", "w").write(up)

TT = "sdk/api/handlers/openai/openai_handlers_stream_truncation_test.go"
up = open(f"{UP}/{TT}").read()
block = local_block(TT, "// A translated terminal error chunk (Claude model_context_window_exceeded ->", "// Issue #6371: A stream with explicit null or empty finish_reason")
anchor = "// Issue #6371: A stream with explicit null or empty finish_reason"
if up.count(anchor) != 1:
    raise SystemExit("truncation test anchor")
up = up.replace(anchor, block + anchor)
open(f"{UP}/{TT}", "w").write(up)

# --- request.go: keep a trailing assistant with protocol blocks (pause_turn) ---
edit(Q, [
    ("""// dropUnsupportedClaudeAssistantPrefill removes a trailing assistant message for
// Claude model families that reject assistant message prefill (e.g., Fable,
// Opus 5, Sonnet 4.6, Haiku 5.5).
""", """// dropUnsupportedClaudeAssistantPrefill removes a trailing text-only assistant
// message for Claude model families that reject assistant message prefill (e.g.,
// Fable, Opus 5, Sonnet 4.6, Haiku 5.5). A trailing assistant message carrying
// protocol blocks, such as the server_tool_use of a pause_turn response, is
// conversation state the continuation must send back, not prefill.
"""),
    ("""	if !strings.EqualFold(strings.TrimSpace(last.Get("role").String()), "assistant") {
		return messages
	}
	return messages[:len(messages)-1]
}
""", """	if !strings.EqualFold(strings.TrimSpace(last.Get("role").String()), "assistant") {
		return messages
	}
	content := last.Get("content")
	if content.IsArray() {
		for _, part := range content.Array() {
			if !strings.EqualFold(strings.TrimSpace(part.Get("type").String()), "text") {
				return messages
			}
		}
	} else if content.Type != gjson.String {
		return messages
	}
	return messages[:len(messages)-1]
}
"""),
])
print("PORT_OK")
