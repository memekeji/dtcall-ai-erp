package approvaltype

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items            []Type
	filter           Filter
	created, updated Input
	deletedID        int64
}

func (s *fakeStore) List(_ context.Context, filter Filter) ([]Type, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, input Input) (Type, error) {
	s.created = input
	return Type{ID: 5, Name: input.Name, Code: "APPROVAL_001"}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, id int64) error { s.deletedID = id; return nil }

func TestApprovalTypeRoutesListAndMutateTypes(t *testing.T) {
	store := &fakeStore{items: []Type{{ID: 4, Name: "采购申请", Code: "APPROVAL_001", Active: true}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/approval/approval_type/?search=%E9%87%87%E8%B4%AD&page=2&limit=10", nil))
	if list.Code != http.StatusOK || !strings.Contains(list.Body.String(), "采购申请") || store.filter.Search != "采购" || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", list.Code, list.Body.String(), store.filter)
	}
	form := url.Values{"name": {"报销申请"}, "description": {"差旅报销"}, "icon": {"layui-icon-rmb"}, "sort_order": {"3"}, "is_active": {"true"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/approval/approval_type/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Name != "报销申请" || !store.created.Active || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}
	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/approval/approval_type/4/edit/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updated.SortOrder != 3 {
		t.Fatalf("unexpected edit: %d %#v", edited.Code, store.updated)
	}
	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/approval/delete/approvaltype/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), `"success":true`) {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}
}

func TestApprovalTypeRequiresName(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/approval/approval_type/add/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":1`) {
		t.Fatalf("unexpected validation: %d %s", recorder.Code, recorder.Body.String())
	}
}
