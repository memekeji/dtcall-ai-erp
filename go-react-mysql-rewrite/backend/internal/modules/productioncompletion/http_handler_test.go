package productioncompletion

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fake struct {
	created                                        Input
	approved                                       int64
	redFlush                                       RedFlushInput
	redFlushed, redFlushApproved, redFlushExecuted int64
}

func (s *fake) List(context.Context) ([]Report, error) {
	return []Report{{ID: 1, Code: "WC-001", Status: 1}}, nil
}
func (s *fake) Create(_ context.Context, v Input) (int64, error) { s.created = v; return 1, nil }
func (s *fake) Approve(_ context.Context, id int64) error        { s.approved = id; return nil }
func (s *fake) ListRedFlush(context.Context) ([]RedFlush, error) {
	return []RedFlush{{ID: 3, Code: "WR-001", Status: 1}}, nil
}
func (s *fake) CreateRedFlush(_ context.Context, v RedFlushInput) (int64, error) {
	s.redFlush = v
	return 3, nil
}
func (s *fake) ApproveRedFlush(_ context.Context, id int64) error {
	s.redFlushApproved = id
	return nil
}
func (s *fake) ExecuteRedFlush(_ context.Context, id int64) error {
	s.redFlushExecuted = id
	return nil
}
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
	r = httptest.NewRecorder()
	m.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/production/api/completion-red-flush/", strings.NewReader(`{"completion_report_id":1,"red_flush_date":"2026-07-30","red_flush_reason":"录入错误","red_flush_quantity":5}`)))
	if r.Code != 200 || s.redFlush.CompletionReportID != 1 {
		t.Fatal(r.Code, r.Body.String(), s.redFlush)
	}
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/production/api/completion-red-flush/3/approve/", nil))
	m.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest(http.MethodPost, "/production/api/completion-red-flush/3/execute/", nil))
	if s.redFlushApproved != 3 || s.redFlushExecuted != 3 {
		t.Fatal(s.redFlushApproved, s.redFlushExecuted)
	}
}
