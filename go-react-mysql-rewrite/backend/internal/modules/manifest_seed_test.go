package modules

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

type seedModule struct {
	Key string `json:"key"`
}

func TestManifestMatchesDatabaseSeedModules(t *testing.T) {
	seedPath := filepath.Join("..", "..", "..", "database", "rewrite-modules.json")
	content, err := os.ReadFile(seedPath)
	if err != nil {
		t.Fatalf("read seed modules: %v", err)
	}

	var seedModules []seedModule
	if err := json.Unmarshal(content, &seedModules); err != nil {
		t.Fatalf("parse seed modules: %v", err)
	}

	manifestKeys := map[string]bool{}
	for _, module := range Manifest() {
		manifestKeys[module.Key] = true
	}

	seedKeys := map[string]bool{}
	for _, module := range seedModules {
		seedKeys[module.Key] = true
	}

	for key := range seedKeys {
		if !manifestKeys[key] {
			t.Fatalf("database seed has module %q missing from Go manifest", key)
		}
	}
	for key := range manifestKeys {
		if !seedKeys[key] {
			t.Fatalf("Go manifest has module %q missing from database seed", key)
		}
	}
}
