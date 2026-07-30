package productionequipment

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type testStore struct{ created Input }

func (s *testStore) List(context.Context) ([]Equipment, error) {
	return []Equipment{{ID: 1, Name: "一号焊接机", Code: "EQ-WELD-01", Status: 1}}, nil
}
func (s *testStore) Create(_ context.Context, value Input) (int64, error) {
	s.created = value
	return 2, nil
}
func (s *testStore) Update(context.Context, int64, Input) error { return nil }
func (s *testStore) Delete(context.Context, int64) error        { return nil }
func TestHandlerListsAndCreatesEquipment(t *testing.T) {
	store := &testStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/equipment/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "EQ-WELD-01") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/equipment/", strings.NewReader(`{"name":"喷涂线","code":"EQ-PAINT-01","maintenance_cycle":30,"status":1}`)))
	if recorder.Code != http.StatusOK || store.created.Name != "喷涂线" {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}
}
