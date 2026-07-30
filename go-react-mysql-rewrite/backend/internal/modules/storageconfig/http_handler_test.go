package storageconfig

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	saved     StorageConfig
	testState string
	testError string
}

func (s *fakeStore) List(context.Context) ([]StorageConfig, error) { return nil, nil }
func (s *fakeStore) Save(_ context.Context, v StorageConfig) (StorageConfig, error) {
	s.saved = v
	v.ID = 1
	return v, nil
}
func (s *fakeStore) SetDefault(context.Context, int64) error        { return nil }
func (s *fakeStore) SetStatus(context.Context, int64, string) error { return nil }
func (s *fakeStore) Delete(context.Context, int64) error            { return nil }
func (s *fakeStore) Get(context.Context, int64) (StorageConfig, error) {
	return s.saved, nil
}
func (s *fakeStore) RecordTest(_ context.Context, _ int64, status, message string) error {
	s.testState = status
	s.testError = message
	return nil
}

func TestCreateLocalStorageConfig(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/storage/add/", strings.NewReader("name=local&storage_type=local&local_path=media&is_default=true"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)
	var body map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &body)
	if rr.Code != http.StatusOK || store.saved.Name != "local" || !store.saved.Default || body["code"] != float64(0) {
		t.Fatalf("unexpected response: %d %#v %#v", rr.Code, store.saved, body)
	}
}

func TestFormConnectionTestAcceptsLocalStorage(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/storage/test/", strings.NewReader("storage_type=local"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)

	var body map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &body)
	if rr.Code != http.StatusOK || body["status"] != "success" || body["message"] != "本地存储无需测试连接" {
		t.Fatalf("unexpected response: %d %#v", rr.Code, body)
	}
}

func TestFormConnectionTestValidatesCloudCredentials(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/storage/test/", strings.NewReader("storage_type=aliyun&access_key=key"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)

	var body map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &body)
	if rr.Code != http.StatusBadRequest || body["status"] != "error" || body["message"] != "请填写完整的云存储配置信息" {
		t.Fatalf("unexpected response: %d %#v", rr.Code, body)
	}
}

func TestEditStorageConfigUsesLegacyIDRoute(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/storage/42/", strings.NewReader("name=archive&storage_type=local&local_path=archive"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)

	if rr.Code != http.StatusOK || store.saved.ID != 42 || store.saved.Name != "archive" {
		t.Fatalf("unexpected response: %d %#v", rr.Code, store.saved)
	}
}

func TestCreateCloudStoragePreservesProviderFields(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	form := "name=oss&storage_type=aliyun&access_key=ak&secret_key=sk&bucket_name=bucket&endpoint=oss.example.com&region=cn-test&domain=cdn.example.com&base_path=uploads"
	req := httptest.NewRequest(http.MethodPost, "/system/storage/add/", strings.NewReader(form))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)

	encoded, _ := json.Marshal(store.saved)
	var saved map[string]any
	_ = json.Unmarshal(encoded, &saved)
	if rr.Code != http.StatusOK || saved["access_key"] != "ak" || saved["secret_key"] != "sk" || saved["bucket_name"] != "bucket" || saved["base_path"] != "uploads" {
		t.Fatalf("provider fields not preserved: %d %#v", rr.Code, saved)
	}
}

func TestSavedStorageConnectionTestRecordsSuccess(t *testing.T) {
	store := &fakeStore{saved: StorageConfig{ID: 7, Name: "local", StorageType: "local"}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/storage/7/test/", nil)
	mux.ServeHTTP(rr, req)

	var body map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &body)
	if rr.Code != http.StatusOK || body["status"] != "success" || store.testState != "active" || store.testError != "" {
		t.Fatalf("unexpected response: %d %#v state=%q error=%q", rr.Code, body, store.testState, store.testError)
	}
}

func TestEditStorageRejectsInvalidID(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/storage/not-a-number/", strings.NewReader("name=bad&storage_type=local"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(rr, req)

	if rr.Code != http.StatusNotFound || store.saved.Name != "" {
		t.Fatalf("invalid id must not save: %d %#v", rr.Code, store.saved)
	}
}
