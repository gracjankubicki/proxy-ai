package main

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"

	"github.com/tidwall/gjson"
)

const (
	cacheMaxEntries         = 10240
	cacheMaxBytesPerSession = 8 << 20
	// Anthropic nie definiuje limitu liczby tur; realnym zabezpieczeniem jest
	// cacheMaxBytesPerSession. Ten licznik chroni tylko koszt deduplikacji w
	// appendReplayContent, ktora jest liniowa. Musi z zapasem przekraczac
	// najdluzsza realna ture agentowa, bo wypchniecie najstarszej tresci w
	// trakcie trwajacej tury odbiera blok nadal wymagany przez
	// exactReplayRequirements i konczy ture lokalnym 400.
	cacheMaxTurnsPerSession = 1024
	cacheMaxBlocksPerTurn   = 512
	cacheMaxTotalBytes      = 256 << 20
)

// replayClock is injected at the runtime boundary so cache expiry and replay
// lifecycle transitions can be tested without waiting on wall-clock time.
type replayClock func() time.Time

func systemReplayClock() time.Time { return time.Now() }

func resolveReplayClock(clock replayClock) replayClock {
	if clock != nil {
		return clock
	}
	return systemReplayClock
}

type cacheSnapshot struct {
	generation string
	found      bool
}
type replayCacheEntry struct {
	Contents   [][]byte
	Timestamp  time.Time
	Generation string
}
type replayCacheDiskEntry struct {
	Key        string            `json:"key"`
	Timestamp  time.Time         `json:"timestamp"`
	Generation string            `json:"generation"`
	Contents   []json.RawMessage `json:"contents,omitempty"`
}
type replayCacheDiskFile struct {
	Entries []replayCacheDiskEntry `json:"entries"`
}
type replayCache struct {
	mu         sync.Mutex
	path       string
	ttl        time.Duration
	clock      replayClock
	entries    map[string]replayCacheEntry
	totalBytes int
}

// persistMigratedReplayCache zapisuje cache po migracji legacy; zmienna tylko po to,
// by test mogl zasymulowac blad zapisu (root w kontenerze ignoruje prawa katalogow).
var persistMigratedReplayCache = (*replayCache).persistLocked

// reconfigure ustawia nowy TTL i powtarza migracje z newReplayCache dla cache uzytego
// ponownie po rekonfiguracji: gdy plik docelowy jeszcze nie istnieje, a legacy
// istnieje, wpisy legacy (filtrowane nowym TTL, jak w newReplayCache) trafiaja do tego
// samego obiektu i na dysk. Istniejacy plik docelowy wygrywa. Blad zapisu przywraca
// TTL i wpisy sprzed wywolania, wiec nieudana rekonfiguracja nie zmienia stanu cache.
func (c *replayCache) reconfigure(ttl time.Duration, legacyPath string) error {
	legacyPath = strings.TrimSpace(legacyPath)
	c.mu.Lock()
	defer c.mu.Unlock()
	previousTTL := c.ttl
	c.ttl = ttl
	if legacyPath == "" {
		return nil
	}
	if _, err := os.Stat(c.path); !errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if _, err := os.Stat(legacyPath); err != nil {
		return nil
	}
	previous, previousBytes := make(map[string]replayCacheEntry, len(c.entries)), c.totalBytes
	for key, entry := range c.entries {
		previous[key] = entry
	}
	if err := c.load(legacyPath, c.clock()); err != nil || len(c.entries) == 0 {
		c.entries, c.totalBytes = previous, previousBytes
		return nil
	}
	if err := persistMigratedReplayCache(c); err != nil {
		c.entries, c.totalBytes, c.ttl = previous, previousBytes, previousTTL
		return fmt.Errorf("migrate legacy replay cache: %w", err)
	}
	return nil
}

func newReplayCache(path, legacyPath string, ttl time.Duration, clock replayClock) (*replayCache, error) {
	c := &replayCache{path: strings.TrimSpace(path), ttl: ttl, clock: resolveReplayClock(clock), entries: make(map[string]replayCacheEntry)}
	if c.path == "" || ttl <= 0 {
		return nil, fmt.Errorf("invalid replay cache configuration")
	}
	loadPath := c.path
	if _, err := os.Stat(c.path); errors.Is(err, os.ErrNotExist) && strings.TrimSpace(legacyPath) != "" {
		if _, legacyErr := os.Stat(legacyPath); legacyErr == nil {
			loadPath = legacyPath
		}
	}
	if err := c.load(loadPath, c.clock()); err != nil {
		c.entries = make(map[string]replayCacheEntry)
		c.totalBytes = 0
	}
	if loadPath != c.path && len(c.entries) > 0 {
		if err := c.persistLocked(); err != nil {
			return nil, fmt.Errorf("migrate legacy replay cache: %w", err)
		}
	}
	return c, nil
}

func (c *replayCache) get(key string, now time.Time) ([][]byte, cacheSnapshot) {
	if c == nil || strings.TrimSpace(key) == "" {
		return nil, cacheSnapshot{}
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	c.purgeExpiredLocked(now)
	entry, found := c.entries[key]
	if !found {
		return nil, cacheSnapshot{}
	}
	entry.Timestamp = now
	c.entries[key] = entry
	return cloneContents(entry.Contents), cacheSnapshot{generation: entry.Generation, found: true}
}

func (c *replayCache) appendIfUnchanged(key string, snapshot cacheSnapshot, content []byte, now time.Time) (bool, error) {
	if c == nil || strings.TrimSpace(key) == "" || !validReplayContent(content) {
		return false, nil
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	c.purgeExpiredLocked(now)
	entry, found := c.entries[key]
	if found != snapshot.found || (found && entry.Generation != snapshot.generation) {
		return false, nil
	}
	contents := appendReplayContent(entry.Contents, content)
	c.totalBytes -= contentsBytes(entry.Contents)
	c.totalBytes += contentsBytes(contents)
	c.entries[key] = replayCacheEntry{Contents: contents, Timestamp: now, Generation: newGeneration(c.clock)}
	c.enforceLimitsLocked()
	return true, c.persistLocked()
}

func (c *replayCache) deleteIfUnchanged(key string, snapshot cacheSnapshot, now time.Time) (bool, error) {
	if c == nil || strings.TrimSpace(key) == "" {
		return false, nil
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	c.purgeExpiredLocked(now)
	entry, found := c.entries[key]
	if found != snapshot.found || (found && entry.Generation != snapshot.generation) {
		return false, nil
	}
	if found {
		c.totalBytes -= contentsBytes(entry.Contents)
		delete(c.entries, key)
	}
	return true, c.persistLocked()
}

func (c *replayCache) load(path string, now time.Time) error {
	raw, err := os.ReadFile(strings.TrimSpace(path))
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	var disk replayCacheDiskFile
	if err := json.Unmarshal(raw, &disk); err != nil {
		return err
	}
	for _, item := range disk.Entries {
		key, generation := strings.TrimSpace(item.Key), strings.TrimSpace(item.Generation)
		if key == "" || generation == "" || len(item.Contents) == 0 || len(item.Contents) > cacheMaxTurnsPerSession || item.Timestamp.IsZero() || now.Sub(item.Timestamp) > c.ttl {
			continue
		}
		contents, valid := make([][]byte, 0, len(item.Contents)), true
		for _, content := range item.Contents {
			if !validReplayContent(content) {
				valid = false
				break
			}
			contents = append(contents, append([]byte(nil), content...))
		}
		if !valid || contentsBytes(contents) > cacheMaxBytesPerSession {
			continue
		}
		if previous, ok := c.entries[key]; ok {
			c.totalBytes -= contentsBytes(previous.Contents)
		}
		c.entries[key] = replayCacheEntry{Contents: contents, Timestamp: item.Timestamp, Generation: generation}
		c.totalBytes += contentsBytes(contents)
	}
	c.enforceLimitsLocked()
	return nil
}

func (c *replayCache) purgeExpiredLocked(now time.Time) {
	for key, entry := range c.entries {
		if now.Sub(entry.Timestamp) > c.ttl {
			c.totalBytes -= contentsBytes(entry.Contents)
			delete(c.entries, key)
		}
	}
}

func (c *replayCache) enforceLimitsLocked() {
	for len(c.entries) > cacheMaxEntries || c.totalBytes > cacheMaxTotalBytes {
		type candidate struct {
			key       string
			timestamp time.Time
		}
		items := make([]candidate, 0, len(c.entries))
		for key, entry := range c.entries {
			items = append(items, candidate{key, entry.Timestamp})
		}
		sort.Slice(items, func(i, j int) bool { return items[i].timestamp.Before(items[j].timestamp) })
		count := 128
		if count > len(items) {
			count = len(items)
		}
		for i := 0; i < count; i++ {
			entry := c.entries[items[i].key]
			c.totalBytes -= contentsBytes(entry.Contents)
			delete(c.entries, items[i].key)
		}
	}
}

func (c *replayCache) persistLocked() error {
	disk := replayCacheDiskFile{Entries: make([]replayCacheDiskEntry, 0, len(c.entries))}
	for key, entry := range c.entries {
		contents := make([]json.RawMessage, 0, len(entry.Contents))
		for _, content := range entry.Contents {
			if validReplayContent(content) {
				contents = append(contents, json.RawMessage(append([]byte(nil), content...)))
			}
		}
		if len(contents) > 0 {
			disk.Entries = append(disk.Entries, replayCacheDiskEntry{key, entry.Timestamp, entry.Generation, contents})
		}
	}
	sort.Slice(disk.Entries, func(i, j int) bool { return disk.Entries[i].Key < disk.Entries[j].Key })
	raw, err := json.Marshal(disk)
	if err != nil {
		return err
	}
	dir := filepath.Dir(c.path)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return err
	}
	if err := os.Chmod(dir, 0o700); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".claude-responses-replay-*.tmp")
	if err != nil {
		return err
	}
	tmpPath, remove := tmp.Name(), true
	defer func() {
		if remove {
			_ = os.Remove(tmpPath)
		}
	}()
	if err := tmp.Chmod(0o600); err != nil {
		_ = tmp.Close()
		return err
	}
	if _, err := tmp.Write(raw); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpPath, c.path); err != nil {
		return err
	}
	remove = false
	return os.Chmod(c.path, 0o600)
}

func appendReplayContent(contents [][]byte, content []byte) [][]byte {
	cloned := cloneContents(contents)
	for _, existing := range cloned {
		if replayJSONEqual(existing, content) {
			return cloned
		}
	}
	cloned = append(cloned, append([]byte(nil), content...))
	for len(cloned) > cacheMaxTurnsPerSession || contentsBytes(cloned) > cacheMaxBytesPerSession {
		cloned = cloned[1:]
	}
	return cloned
}
func validReplayContent(content []byte) bool {
	if len(content) == 0 || len(content) > cacheMaxBytesPerSession || !gjson.ValidBytes(content) {
		return false
	}
	root := gjson.ParseBytes(content)
	return root.IsArray() && len(root.Array()) > 0 && len(root.Array()) <= cacheMaxBlocksPerTurn
}
func cloneContents(contents [][]byte) [][]byte {
	out := make([][]byte, 0, len(contents))
	for _, content := range contents {
		out = append(out, append([]byte(nil), content...))
	}
	return out
}
func contentsBytes(contents [][]byte) int {
	total := 0
	for _, content := range contents {
		total += len(content)
	}
	return total
}
func replayJSONEqual(left, right []byte) bool {
	l, lok := canonicalJSON(left)
	r, rok := canonicalJSON(right)
	return lok && rok && bytes.Equal(l, r)
}
func canonicalJSON(raw []byte) ([]byte, bool) {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	var value any
	if decoder.Decode(&value) != nil {
		return nil, false
	}
	out, err := json.Marshal(value)
	return out, err == nil
}
func newGeneration(clock replayClock) string {
	raw := make([]byte, 16)
	if _, err := rand.Read(raw); err == nil {
		return hex.EncodeToString(raw)
	}
	return fmt.Sprintf("%d", clock().UnixNano())
}
