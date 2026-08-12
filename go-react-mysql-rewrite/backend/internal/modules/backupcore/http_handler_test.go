package backupcore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	backups  []Backup
	policies []Policy
	saved    Policy
	updated  Backup
}

func (s *fakeStore) List(context.Context) ([]Backup, error) { return s.backups, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Backup, error) {
	for _, item := range s.backups {
		if item.ID == id {
			return item, nil
		}
	}
	return Backup{}, errNotFound
}
func (s *fakeStore) Create(context.Context, Backup) (Backup, error)   { return Backup{ID: 7}, nil }
func (s *fakeStore) UpdateCheck(_ context.Context, item Backup) error { s.updated = item; return nil }
func (s *fakeStore) Delete(context.Context, int64) error              { return nil }
func (s *fakeStore) ListPolicies(context.Context) ([]Policy, error)   { return s.policies, nil }
func (s *fakeStore) SavePolicy(_ context.Context, policy Policy) (Policy, error) {
	s.saved = policy
	return policy, nil
}
func (s *fakeStore) DeletePolicy(context.Context, int64) error { return nil }
func (s *fakeStore) TogglePolicy(_ context.Context, id int64, active bool) (Policy, error) {
	s.saved = Policy{ID: id, Active: active}
	return s.saved, nil
}

func TestBackupCreateUsesSafeDumper(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	h := NewHandler(store, WithBackupDir(t.TempDir()), WithDumper(func(path string) error { return osWrite(path, "dump") }))
	h.Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/backup/add/", strings.NewReader("name=%E6%AF%8F%E6%97%A5%E5%A4%87%E4%BB%BD&backup_type=full"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)
	if rr.Code != http.StatusOK {
		t.Fatalf("unexpected response: %d %s", rr.Code, rr.Body.String())
	}
}

func TestBackupVerifyRejectsChangedFile(t *testing.T) {
	dir := t.TempDir()
	path := writeTestFile(t, dir, "changed.sql", "tampered")
	store := &fakeStore{backups: []Backup{{ID: 3, Name: "完整备份", FilePath: path, Checksum: "not-a-match", Status: "completed"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithBackupDir(dir)).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodPost, "/system/backup/3/verify/", nil))
	if rr.Code != http.StatusBadRequest || store.updated.VerificationStatus != "failed" {
		t.Fatalf("unexpected result: %d %#v", rr.Code, store.updated)
	}
}

func TestBackupPolicyToggleUsesLegacyRoute(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodPost, "/system/backup/policy/9/toggle/", nil))
	if rr.Code != http.StatusOK || !store.saved.Active {
		t.Fatalf("unexpected response: %d %#v", rr.Code, store.saved)
	}
}
