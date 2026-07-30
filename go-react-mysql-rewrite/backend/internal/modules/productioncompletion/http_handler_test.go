package productioncompletion

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fake struct {
	created  Input
	approved int64
}

func (s *fake) List(context.Context) ([]Report, error) {
	return []Report{{ID: 1, Code: "WC-001", Status: 1}}, nil
}
func (s *fake) Create(_ context.Context, v Input) (int64, error) { s.created = v; return 1, nil }
func (s *fake) Approve(_ context.Context, id int64) error        { s.approved = id; return nil }
func TestCompletionLifecycle(t *testing.T) {
	s := &fake{}
	m := http.NewServeMux()
	NewHandler(s).Register(m)
	r := httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/production/api/completion/", nil))
	if r.Code != 200 || !strings.Contains(r.Body.String(), "WC-001") {
		t.Fatal(r.Code, r.Body.String())
	}
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/production/api/completion/", strings.NewReader(`{"production_task_id":2,"report_date":"2026-07-30","reported_quantity":10,"qualified_quantity":9,"defective_quantity":1}`)))
	if r.Code != 200 || s.created.ProductionTaskID != 2 {
		t.Fatal(r.Code, r.Body.String(), s.created)
	}
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/production/api/completion/1/approve/", nil))
	if s.approved != 1 {
		t.Fatal(s.approved)
	}
}
