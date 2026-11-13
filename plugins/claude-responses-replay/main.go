package main

/*
#include <stdint.h>
#include <stdlib.h>
typedef struct { void* ptr; size_t len; } cliproxy_buffer;
typedef struct { uint32_t abi_version; void* host_ctx; void* call; void* free_buffer; } cliproxy_host_api;
typedef int (*cliproxy_plugin_call_fn)(char*, uint8_t*, size_t, cliproxy_buffer*);
typedef void (*cliproxy_plugin_free_fn)(void*, size_t);
typedef void (*cliproxy_plugin_shutdown_fn)(void);
typedef struct { uint32_t abi_version; cliproxy_plugin_call_fn call; cliproxy_plugin_free_fn free_buffer; cliproxy_plugin_shutdown_fn shutdown; } cliproxy_plugin_api;
extern int cliproxyPluginCall(char*, uint8_t*, size_t, cliproxy_buffer*);
extern void cliproxyPluginFree(void*, size_t);
extern void cliproxyPluginShutdown(void);
*/
import "C"

import (
	"encoding/json"
	"fmt"
	"strings"
	"time"
	"unsafe"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginabi"
	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginapi"
	"gopkg.in/yaml.v3"
)

const pluginVersion = "0.2.0"

var runtimeState = newReplayRuntime()

type pluginConfig struct {
	StateFile       string `yaml:"state_file"`
	LegacyStateFile string `yaml:"legacy_state_file"`
	TTL             string `yaml:"ttl"`
}
type lifecycleRequest struct {
	ConfigYAML    []byte `json:"config_yaml"`
	SchemaVersion uint32 `json:"schema_version"`
}
type registration struct {
	SchemaVersion uint32                   `json:"schema_version"`
	Metadata      pluginapi.Metadata       `json:"metadata"`
	Capabilities  registrationCapabilities `json:"capabilities"`
}
type registrationCapabilities struct {
	ReasoningReplayPlugin bool `json:"reasoning_replay_plugin"`
}
type envelope struct {
	OK     bool            `json:"ok"`
	Result json.RawMessage `json:"result,omitempty"`
	Error  *envelopeError  `json:"error,omitempty"`
}
type envelopeError struct {
	Code    string `json:"code"`
	Message string `json:"message"`
}

func main() {}

//export cliproxy_plugin_init
func cliproxy_plugin_init(_ *C.cliproxy_host_api, plugin *C.cliproxy_plugin_api) C.int {
	if plugin == nil {
		return 1
	}
	plugin.abi_version = C.uint32_t(pluginabi.ABIVersion)
	plugin.call = C.cliproxy_plugin_call_fn(C.cliproxyPluginCall)
	plugin.free_buffer = C.cliproxy_plugin_free_fn(C.cliproxyPluginFree)
	plugin.shutdown = C.cliproxy_plugin_shutdown_fn(C.cliproxyPluginShutdown)
	return 0
}

//export cliproxyPluginCall
func cliproxyPluginCall(method *C.char, request *C.uint8_t, requestLen C.size_t, response *C.cliproxy_buffer) C.int {
	if response != nil {
		response.ptr = nil
		response.len = 0
	}
	if method == nil {
		writeResponse(response, errorEnvelope("invalid_method", "method is required"))
		return 1
	}
	var requestBytes []byte
	if request != nil && requestLen > 0 {
		requestBytes = C.GoBytes(unsafe.Pointer(request), C.int(requestLen))
	}
	raw, err := handleMethod(C.GoString(method), requestBytes)
	if err != nil {
		writeResponse(response, errorEnvelope("plugin_error", err.Error()))
		return 1
	}
	writeResponse(response, raw)
	return 0
}

//export cliproxyPluginFree
func cliproxyPluginFree(ptr unsafe.Pointer, length C.size_t) {
	if ptr != nil {
		C.free(ptr)
	}
	_ = length
}

//export cliproxyPluginShutdown
func cliproxyPluginShutdown() { runtimeState.shutdown() }

func handleMethod(method string, request []byte) ([]byte, error) {
	switch method {
	case pluginabi.MethodPluginRegister, pluginabi.MethodPluginReconfigure:
		if err := configurePlugin(request); err != nil {
			return nil, err
		}
		return okEnvelope(pluginRegistration())
	case pluginabi.MethodReasoningReplayPrepare:
		var req pluginapi.ReasoningReplayPrepareRequest
		if err := json.Unmarshal(request, &req); err != nil {
			return nil, err
		}
		return okEnvelope(runtimeState.prepare(req))
	case pluginabi.MethodReasoningReplayObserve:
		var req pluginapi.ReasoningReplayObservation
		if err := json.Unmarshal(request, &req); err != nil {
			return nil, err
		}
		runtimeState.observe(req)
		return okEnvelope(struct{}{})
	case pluginabi.MethodReasoningReplayComplete:
		var req pluginapi.ReasoningReplayCompletion
		if err := json.Unmarshal(request, &req); err != nil {
			return nil, err
		}
		if err := runtimeState.complete(req); err != nil {
			return nil, err
		}
		return okEnvelope(struct{}{})
	default:
		return errorEnvelope("unknown_method", "unknown method: "+method), nil
	}
}

func configurePlugin(raw []byte) error {
	var req lifecycleRequest
	if len(raw) > 0 {
		if err := json.Unmarshal(raw, &req); err != nil {
			return err
		}
	}
	if req.SchemaVersion < pluginabi.SchemaVersionReasoningReplay {
		return fmt.Errorf("claude responses replay requires host schema version %d or newer", pluginabi.SchemaVersionReasoningReplay)
	}
	cfg := pluginConfig{StateFile: "/root/.cli-proxy-api/.cliproxy-state/claude-responses-replay-plugin.json", LegacyStateFile: "/root/.cli-proxy-api/.cliproxy-state/claude-thinking-replay.json", TTL: "1h"}
	if len(req.ConfigYAML) > 0 {
		if err := yaml.Unmarshal(req.ConfigYAML, &cfg); err != nil {
			return err
		}
	}
	cfg.StateFile, cfg.LegacyStateFile = strings.TrimSpace(cfg.StateFile), strings.TrimSpace(cfg.LegacyStateFile)
	if cfg.StateFile == "" {
		return fmt.Errorf("state_file is required")
	}
	ttl, err := time.ParseDuration(strings.TrimSpace(cfg.TTL))
	if err != nil || ttl <= 0 {
		return fmt.Errorf("ttl must be a positive duration")
	}
	return runtimeState.configure(cfg.StateFile, cfg.LegacyStateFile, ttl)
}

func pluginRegistration() registration {
	return registration{SchemaVersion: pluginabi.SchemaVersion, Metadata: pluginapi.Metadata{Name: "claude-responses-replay", Version: pluginVersion, Author: "local", GitHubRepository: "https://github.com/router-for-me/CLIProxyAPI", Logo: "https://raw.githubusercontent.com/router-for-me/CLIProxyAPI/main/docs/logo.png", ConfigFields: []pluginapi.ConfigField{
		{Name: "state_file", Type: pluginapi.ConfigFieldTypeString, Description: "Private persistent replay cache file."},
		{Name: "legacy_state_file", Type: pluginapi.ConfigFieldTypeString, Description: "Optional previous core cache imported once."},
		{Name: "ttl", Type: pluginapi.ConfigFieldTypeString, Description: "Replay retention duration."},
	}}, Capabilities: registrationCapabilities{ReasoningReplayPlugin: true}}
}
func okEnvelope(value any) ([]byte, error) {
	raw, err := json.Marshal(value)
	if err != nil {
		return nil, err
	}
	return json.Marshal(envelope{OK: true, Result: raw})
}
func errorEnvelope(code, message string) []byte {
	raw, err := json.Marshal(envelope{OK: false, Error: &envelopeError{Code: code, Message: message}})
	if err != nil {
		return []byte(`{"ok":false,"error":{"code":"plugin_error","message":"encode error"}}`)
	}
	return raw
}
func writeResponse(response *C.cliproxy_buffer, raw []byte) {
	if response == nil || len(raw) == 0 {
		return
	}
	ptr := C.CBytes(raw)
	if ptr == nil {
		return
	}
	response.ptr = ptr
	response.len = C.size_t(len(raw))
}
