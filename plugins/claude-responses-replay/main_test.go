package main

import (
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginabi"
)

func TestConfigurePluginRequiresReasoningReplaySchema(t *testing.T) {
	configYAML := []byte("state_file: " + filepath.Join(t.TempDir(), "replay.json") + "\nttl: 1h\n")
	request, errMarshal := json.Marshal(lifecycleRequest{
		ConfigYAML:    configYAML,
		SchemaVersion: pluginabi.SchemaVersionWebSocketResponseObserver,
	})
	if errMarshal != nil {
		t.Fatalf("marshal lifecycle request: %v", errMarshal)
	}

	errConfigure := configurePlugin(request)
	if errConfigure == nil || !strings.Contains(errConfigure.Error(), "schema version 5") {
		t.Fatalf("configurePlugin() error = %v, want schema version 5 requirement", errConfigure)
	}
}
