package workreport

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items    []Report
	created  Input
	detailID int64
}

func (s *fakeStore) List(context.Context, int64, Filter) ([]Report, int, error) {
	return s.items, len(s.items), nil
}
func (s *fakeStore) Detail(_ context.Context, _ int64, id int64) (Report, error) {
	s.detailID = id
	return s.items[0], nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Report, error) {
	s.created = input
	return Report{ID: 3, Title: input.Title}, nil
}
func (s *fakeStore) Update(context.Context, int64, int64, Input) error { return nil }
func (s *fakeStore) Delete(context.Context, int64, int64) error        { return nil }

func TestLegacyWorkReportListCreateAndDetail(t *testing.T) {
	store := &fakeStore{items: []Report{{ID: 3, Title: "项目周报", ReportType: "weekly", ReportDate: "2026-07-28", Submitted: true, RecipientCount: 2}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/personal/report/?report_type=weekly", nil))
	if listed.Code != 200 || !strings.Contains(listed.Body.String(), "项目周报") || !strings.Contains(listed.Body.String(), "\"report_type\":\"weekly\"") {
		t.Fatalf("list: %d %s", listed.Code, listed.Body.String())
	}
	form := url.Values{"title": {"项目周报"}, "report_type": {"weekly"}, "report_date": {"2026-07-28"}, "summary": {"进展顺利"}, "completed_work": {"完成联调"}, "next_work": {"准备上线"}, "recipient_users": {"2", "4"}, "submit": {"1"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/personal/report/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != 200 || !store.created.Submitted || len(store.created.RecipientIDs) != 2 {
		t.Fatalf("create: %d %#v", created.Code, store.created)
	}
	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/personal/report/3/view/", nil))
	if detail.Code != 200 || store.detailID != 3 || !strings.Contains(detail.Body.String(), "项目周报") {
		t.Fatalf("detail: %d %s", detail.Code, detail.Body.String())
	}
}
