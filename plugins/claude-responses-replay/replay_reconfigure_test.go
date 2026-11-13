package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/router-for-me/CLIProxyAPI/v8/sdk/pluginapi"
)

// Kazdy zapis config.yaml wysyla do zaladowanego pluginu MethodPluginReconfigure,
// nawet gdy jego ustawienia sa takie same (pluginhost.callRegister). Tura Claude
// trwajaca w tym momencie musi dalej trafic do cache, inaczej nastepna tura dostaje
// "Claude thinking replay is unavailable" (odtworzone na produkcji 2026-10-12 20:11).
func TestReplayReconfigureWithSameSettingsKeepsInFlightTurn(t *testing.T) {
	r, stateFile := newTestRuntime(t)
	r.mu.Lock()
	cacheBefore := r.cache
	r.mu.Unlock()

	prepared := r.prepare(replayRequest("in-flight", testAuth, false, false))
	if !prepared.Handled || prepared.Terminate {
		t.Fatalf("prepare = %#v", prepared)
	}
	if err := r.configure(stateFile, "", time.Hour); err != nil {
		t.Fatalf("reconfigure: %v", err)
	}
	r.mu.Lock()
	cacheAfter := r.cache
	r.mu.Unlock()
	if cacheAfter != cacheBefore {
		t.Fatal("reconfigure with unchanged settings replaced the cache")
	}
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: "in-flight", Body: []byte(`{"content":` + string(signedContent()) + `}`)})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "in-flight", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}

	next := r.prepare(replayRequest("next-turn", testAuth, true, false))
	if next.Terminate {
		t.Fatalf("turn finished across a same-settings reconfigure was not cached: %#v", next)
	}
}

// Zmiana ustawien nadal przelacza cache. Tura rozpoczeta przed zmiana konczy sie
// zapisem do starego cache (jej snapshot dotyczy starego pliku), a nie znika z mapy.
func TestReplayReconfigureWithNewSettingsSwitchesCacheWithoutDroppingTurn(t *testing.T) {
	r, stateFile := newTestRuntime(t)
	prepared := r.prepare(replayRequest("in-flight", testAuth, false, false))
	if !prepared.Handled || prepared.Terminate {
		t.Fatalf("prepare = %#v", prepared)
	}
	r.mu.Lock()
	oldCache := r.cache
	r.mu.Unlock()

	newState := filepath.Join(t.TempDir(), "other", "replay.json")
	if err := r.configure(newState, "", 2*time.Hour); err != nil {
		t.Fatalf("reconfigure: %v", err)
	}
	r.mu.Lock()
	switched, pending := r.cache != oldCache, r.attempts["in-flight"] != nil
	r.mu.Unlock()
	if !switched {
		t.Fatal("changed settings did not switch the cache")
	}
	if !pending {
		t.Fatal("changed settings dropped the in-flight turn")
	}
	r.observe(pluginapi.ReasoningReplayObservation{RequestID: "in-flight", Body: []byte(`{"content":` + string(signedContent()) + `}`)})
	if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: "in-flight", Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
		t.Fatal(err)
	}
	old := newReplayRuntime()
	if err := old.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	if got := old.prepare(replayRequest("old-file", testAuth, true, false)); got.Terminate {
		t.Fatalf("in-flight turn was not written to the cache it started with: %#v", got)
	}
}

// Zmiana samego TTL (lub legacy_state_file) przy tym samym state_file: tura sesji A
// zaczeta przed zmiana i tura sesji B zaczeta po niej musza obie trafic do pliku,
// w kazdej kolejnosci zakonczenia. Dwa obiekty cache na jednym pliku nadpisywalyby
// sobie wpisy, bo persist zastepuje caly plik.
func TestReplayReconfigureSameFileKeepsEntriesOfBothSessions(t *testing.T) {
	for _, order := range []string{"old-first", "new-first"} {
		t.Run(order, func(t *testing.T) {
			r, stateFile := newTestRuntime(t)
			startTurn := func(id, session string) {
				req := replayRequest(id, testAuth, false, false)
				req.SessionID = session
				if got := r.prepare(req); !got.Handled || got.Terminate {
					t.Fatalf("prepare %s = %#v", id, got)
				}
			}
			finishTurn := func(id, toolID string) {
				r.observe(pluginapi.ReasoningReplayObservation{RequestID: id, Body: []byte(`{"content":` + string(signedContentVariant("sig-"+id, toolID)) + `}`)})
				if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: id, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
					t.Fatal(err)
				}
			}

			startTurn("turn-a", "session-a")
			for _, change := range []struct {
				legacy string
				ttl    time.Duration
			}{{"", 2 * time.Hour}, {filepath.Join(t.TempDir(), "legacy.json"), 2 * time.Hour}} {
				if err := r.configure(stateFile, change.legacy, change.ttl); err != nil {
					t.Fatalf("reconfigure: %v", err)
				}
			}
			startTurn("turn-b", "session-b")
			if order == "old-first" {
				finishTurn("turn-a", "call_a")
				finishTurn("turn-b", "call_b")
			} else {
				finishTurn("turn-b", "call_b")
				finishTurn("turn-a", "call_a")
			}

			reloaded, err := newReplayCache(stateFile, "", time.Hour, nil)
			if err != nil {
				t.Fatal(err)
			}
			for _, session := range []string{"session-a", "session-b"} {
				contents, snapshot := reloaded.get(replayCacheKey(testModel, session), time.Now())
				if !snapshot.found || len(contents) == 0 {
					t.Fatalf("%s: %s lost from the state file", order, session)
				}
			}
			r.mu.Lock()
			caches := len(r.caches)
			r.mu.Unlock()
			if caches != 1 {
				t.Fatal(fmt.Sprintf("%d cache objects for one state file", caches))
			}
		})
	}
}

// Rownowazne zapisy tej samej sciezki (np. dir/./replay.json) to ten sam plik, wiec
// musza trafic do tego samego obiektu cache w kazdej kolejnosci konczenia tur.
func TestReplayReconfigureEquivalentPathSharesCache(t *testing.T) {
	for _, order := range []string{"old-first", "new-first"} {
		t.Run(order, func(t *testing.T) {
			r, stateFile := newTestRuntime(t)
			start := func(id, session string) {
				req := replayRequest(id, testAuth, false, false)
				req.SessionID = session
				if got := r.prepare(req); !got.Handled || got.Terminate {
					t.Fatalf("prepare %s = %#v", id, got)
				}
			}
			finish := func(id, toolID string) {
				r.observe(pluginapi.ReasoningReplayObservation{RequestID: id, Body: []byte(`{"content":` + string(signedContentVariant("sig-"+id, toolID)) + `}`)})
				if err := r.complete(pluginapi.ReasoningReplayCompletion{RequestID: id, Outcome: pluginapi.ReasoningReplayOutcomeSucceeded}); err != nil {
					t.Fatal(err)
				}
			}
			start("turn-a", "session-a")
			// Ten sam plik zapisany z "//./" i spacja na poczatku.
			if err := r.configure(" "+filepath.Dir(stateFile)+"//./"+filepath.Base(stateFile), "", 2*time.Hour); err != nil {
				t.Fatal(err)
			}
			start("turn-b", "session-b")
			if order == "old-first" {
				finish("turn-a", "call_a")
				finish("turn-b", "call_b")
			} else {
				finish("turn-b", "call_b")
				finish("turn-a", "call_a")
			}
			reloaded, err := newReplayCache(stateFile, "", time.Hour, nil)
			if err != nil {
				t.Fatal(err)
			}
			for _, session := range []string{"session-a", "session-b"} {
				if _, snapshot := reloaded.get(replayCacheKey(testModel, session), time.Now()); !snapshot.found {
					t.Fatalf("%s: %s lost from the state file", order, session)
				}
			}
			r.mu.Lock()
			caches := len(r.caches)
			r.mu.Unlock()
			if caches != 1 {
				t.Fatalf("%d cache objects for one state file", caches)
			}
		})
	}
}

// Pusty cache bez pliku na dysku, potem rekonfiguracja wskazujaca istniejacy plik
// legacy: migracja musi sie wykonac jak przy pierwszej konfiguracji, a nastepna tura
// odtworzyc podpisy z legacy.
func TestReplayReconfigureLegacyChangeStillMigrates(t *testing.T) {
	dir := t.TempDir()
	legacyPath := filepath.Join(dir, "legacy.json")
	seed, legacyStatePath := newTestRuntime(t)
	warmReplay(t, seed, false)
	raw, err := os.ReadFile(legacyStatePath)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(legacyPath, raw, 0o600); err != nil {
		t.Fatal(err)
	}

	stateFile := filepath.Join(dir, "state", "replay.json")
	r := newReplayRuntime()
	if err := r.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(stateFile); !os.IsNotExist(err) {
		t.Fatalf("precondition: state file should not exist yet, stat err = %v", err)
	}
	if got := r.prepare(replayRequest("before", testAuth, true, false)); !got.Terminate {
		t.Fatalf("precondition: empty cache served replay: %#v", got)
	}
	if err := r.configure(stateFile, legacyPath, time.Hour); err != nil {
		t.Fatal(err)
	}
	if got := r.prepare(replayRequest("after", testAuth, true, false)); got.Terminate {
		t.Fatalf("legacy entries not migrated after reconfigure: %#v", got)
	}
	if _, err := os.Stat(stateFile); err != nil {
		t.Fatalf("migration did not persist the state file: %v", err)
	}
}

// Nieudana migracja przy rekonfiguracji nie zmienia aktywnego cache: TTL i wpisy
// zostaja jak przed proba, settings tez, a ponowne zastosowanie poprzedniej
// konfiguracji jest no-opem zgodnym ze stanem cache.
func TestReplayReconfigureFailedMigrationKeepsActiveCache(t *testing.T) {
	dir := t.TempDir()
	legacyPath := filepath.Join(dir, "legacy.json")
	seed, seedState := newTestRuntime(t)
	warmReplay(t, seed, false)
	raw, err := os.ReadFile(seedState)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(legacyPath, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	stateFile := filepath.Join(dir, "state", "replay.json")
	r := newReplayRuntime()
	if err := r.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}

	original := persistMigratedReplayCache
	persistMigratedReplayCache = func(*replayCache) error { return errors.New("disk full") }
	errMigrate := r.configure(stateFile, legacyPath, time.Minute)
	persistMigratedReplayCache = original
	if errMigrate == nil {
		t.Fatal("failed migration did not return an error")
	}

	r.mu.Lock()
	cache, settings := r.cache, r.settings
	r.mu.Unlock()
	cache.mu.Lock()
	ttl, entries := cache.ttl, len(cache.entries)
	cache.mu.Unlock()
	if ttl != time.Hour || entries != 0 || settings.ttl != time.Hour || settings.legacyStateFile != "" {
		t.Fatalf("failed reconfigure changed active state: ttl=%s entries=%d settings=%+v", ttl, entries, settings)
	}
	if err := r.configure(stateFile, "", time.Hour); err != nil {
		t.Fatal(err)
	}
	cache.mu.Lock()
	ttl = cache.ttl
	cache.mu.Unlock()
	if ttl != time.Hour {
		t.Fatalf("re-applied configuration left ttl=%s", ttl)
	}
	if err := r.configure(stateFile, legacyPath, time.Hour); err != nil {
		t.Fatalf("retry after the failure: %v", err)
	}
	if got := r.prepare(replayRequest("after-retry", testAuth, true, false)); got.Terminate {
		t.Fatalf("retry did not migrate legacy entries: %#v", got)
	}
}

// Migracja przy rekonfiguracji filtruje legacy nowym TTL, jak newReplayCache: wpis
// starszy od starego TTL (1m), ale mieszczacy sie w nowym (1h), musi przetrwac.
func TestReplayReconfigureMigrationUsesRequestedTTL(t *testing.T) {
	now := time.Date(2026, 10, 12, 20, 0, 0, 0, time.UTC)
	clock := replayClock(func() time.Time { return now })
	dir := t.TempDir()
	legacyPath := filepath.Join(dir, "legacy.json")
	key := replayCacheKey(testModel, "session-ttl")
	fixture := replayCacheDiskFile{Entries: []replayCacheDiskEntry{{
		Key: key, Timestamp: now.Add(-10 * time.Minute), Generation: "g1",
		Contents: []json.RawMessage{json.RawMessage(signedContent())},
	}}}
	raw, err := json.Marshal(fixture)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(legacyPath, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	stateFile := filepath.Join(dir, "state", "replay.json")
	r := newReplayRuntime(clock)
	if err := r.configure(stateFile, "", time.Minute); err != nil {
		t.Fatal(err)
	}
	if err := r.configure(stateFile, legacyPath, time.Hour); err != nil {
		t.Fatal(err)
	}
	r.mu.Lock()
	cache := r.cache
	r.mu.Unlock()
	if _, snapshot := cache.get(key, now); !snapshot.found {
		t.Fatal("legacy entry within the new TTL was dropped by the old TTL during migration")
	}
	if _, err := os.Stat(stateFile); err != nil {
		t.Fatalf("migration did not persist the state file: %v", err)
	}
}
