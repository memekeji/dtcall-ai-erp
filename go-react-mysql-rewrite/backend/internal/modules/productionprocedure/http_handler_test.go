package productionprocedure

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type testStore struct{ created Input }

func (s *testStore) List(context.Context) ([]Procedure, error) {
	return []Procedure{{ID: 1, Name: "焊接", Code: "PROC-WELD", Status: 1}}, nil
}
func (s *testStore) Create(_ context.Context, value Input) (int64, error) {
	s.created = value
	return 2, nil
}
func (s *testStore) Update(context.Context, int64, Input) error { return nil }
func (s *testStore) Delete(context.Context, int64) error        { return nil }

func TestHandlerListsAndCreatesProcedure(t *testing.T) {
	store := &testStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/production/api/procedure/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "PROC-WELD") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
	recorder = httptest.NewRecorder()
	body := `{"name":"喷涂","code":"PROC-PAINT","standard_time":1.5,"cost_per_hour":30,"status":1}`
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/procedure/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.created.Name != "喷涂" || store.created.StandardTime != 1.5 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}
}
