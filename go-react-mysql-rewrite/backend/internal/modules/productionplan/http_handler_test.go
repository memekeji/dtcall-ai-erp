package productionplan

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created      Input
	transitioned string
}

func (s *fakeStore) List(context.Context, Filter) ([]Plan, error) {
	return []Plan{{ID: 8, Code: "PP-001", Name: "铝板生产", Status: 1}}, nil
}
func (s *fakeStore) Create(_ context.Context, v Input) (int64, error) { s.created = v; return 8, nil }
func (s *fakeStore) Transition(_ context.Context, _ int64, a string) error {
	s.transitioned = a
	return nil
}
func TestHandlerSupportsProductionPlanLifecycle(t *testing.T) {
	s := &fakeStore{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/production/api/plan/", nil))
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), "PP-001") {
		t.Fatal(r.Code, r.Body.String())
	}
	body := `{"name":"铝板生产","quantity":100,"unit":"张","plan_start_date":"2026-08-01","plan_end_date":"2026-08-10"}`
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/production/api/plan/", strings.NewReader(body)))
	if r.Code != http.StatusOK || s.created.Quantity != 100 {
		t.Fatal(r.Code, r.Body.String(), s.created)
	}
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/production/api/plan/8/review/", nil))
	if s.transitioned != "review" {
		t.Fatal(s.transitioned)
	}
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/production/api/plan/8/cancel/", nil))
	if s.transitioned != "cancel" {
		t.Fatal(s.transitioned)
	}
}
