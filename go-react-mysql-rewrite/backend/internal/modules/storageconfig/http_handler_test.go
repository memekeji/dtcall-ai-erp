package storageconfig

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{ saved StorageConfig }

func (s *fakeStore) List(context.Context) ([]StorageConfig, error) { return nil, nil }
func (s *fakeStore) Save(_ context.Context, v StorageConfig) (StorageConfig, error) {
	s.saved = v
	v.ID = 1
	return v, nil
}
func (s *fakeStore) SetDefault(context.Context, int64) error        { return nil }
func (s *fakeStore) SetStatus(context.Context, int64, string) error { return nil }
func (s *fakeStore) Delete(context.Context, int64) error            { return nil }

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
