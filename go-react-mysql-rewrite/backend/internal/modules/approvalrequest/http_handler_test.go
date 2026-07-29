package approvalrequest

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items             []Request
	filter            Filter
	created, updated  Input
	deletedID, userID int64
}

func (s *fakeStore) List(_ context.Context, userID int64, filter Filter) ([]Request, int, error) {
	s.userID, s.filter = userID, filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, userID int64, input Input) (Request, error) {
	s.userID, s.created = userID, input
	return Request{ID: 5, Title: input.Title, FlowID: input.FlowID, Status: "pending"}, nil
}
func (s *fakeStore) Update(_ context.Context, userID, id int64, input Input) error {
	s.userID, s.updated = userID, input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error {
	s.userID, s.deletedID = userID, id
	return nil
}

func TestApprovalRequestRoutesListAndMutateRequests(t *testing.T) {
	store := &fakeStore{items: []Request{{ID: 4, Title: "北京出差申请", Content: "参加行业峰会", FlowID: 2, FlowName: "出差审批", Status: "pending", SubmitTime: "2026-07-29 09:00:00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/oa/approval/list/?search=%E5%87%BA%E5%B7%AE&status=pending&page=2&limit=10", nil))
	if list.Code != http.StatusOK || !strings.Contains(list.Body.String(), "北京出差申请") || store.userID != 8 || store.filter.Search != "出差" || store.filter.Status != "pending" || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", list.Code, list.Body.String(), store.filter)
	}

	form := url.Values{"title": {"上海培训申请"}, "content": {"参加产品培训"}, "flow_id": {"2"}, "attachments": {"[]"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/oa/approval/request/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Title != "上海培训申请" || store.created.FlowID != 2 || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/oa/approval/request/4/edit/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updated.Content != "参加产品培训" || store.updated.FlowID != 2 {
		t.Fatalf("unexpected edit: %d %#v", edited.Code, store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/oa/approval/request/4/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), `"code":0`) {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}
}

func TestApprovalRequestRequiresAuthenticatedApplicantAndRequiredFields(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/oa/approval/list/", nil))
	if unauthenticated.Code != http.StatusOK || !strings.Contains(unauthenticated.Body.String(), `"code":401`) {
		t.Fatalf("unexpected unauthenticated response: %d %s", unauthenticated.Code, unauthenticated.Body.String())
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodPost, "/oa/approval/request/add/", nil))
	if invalid.Code != http.StatusOK || !strings.Contains(invalid.Body.String(), `"code":1`) {
		t.Fatalf("unexpected validation: %d %s", invalid.Code, invalid.Body.String())
	}
}
