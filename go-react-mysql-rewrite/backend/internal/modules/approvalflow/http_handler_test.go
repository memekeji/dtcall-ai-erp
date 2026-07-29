package approvalflow

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items            []Flow
	filter           Filter
	created, updated Input
	deletedID        int64
}

func (s *fakeStore) List(_ context.Context, filter Filter) ([]Flow, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, input Input) (Flow, error) {
	s.created = input
	return Flow{ID: 5, Name: input.Name, Code: input.Code}, nil
}
func (s *fakeStore) Update(_ context.Context, id int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, id int64) error { s.deletedID = id; return nil }

func TestApprovalFlowRoutesListAndMutateFlows(t *testing.T) {
	typeID := int64(2)
	store := &fakeStore{items: []Flow{{ID: 4, Name: "采购审批", Code: "PURCHASE_FLOW_001", ApprovalTypeID: &typeID, ApprovalTypeName: "采购申请", Active: true}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/approval/approvalflow/?search=%E9%87%87%E8%B4%AD&page=2&limit=10", nil))
	if list.Code != http.StatusOK || !strings.Contains(list.Body.String(), "采购审批") || store.filter.Search != "采购" || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", list.Code, list.Body.String(), store.filter)
	}

	form := url.Values{"name": {"报销审批"}, "code": {"REIMBURSE_FLOW_001"}, "description": {"差旅报销"}, "approval_type": {"2"}, "is_active": {"true"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/approval/approvalflow/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Code != "REIMBURSE_FLOW_001" || store.created.ApprovalTypeID == nil || *store.created.ApprovalTypeID != 2 || !store.created.Active || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/approval/approvalflow/4/edit/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updated.Name != "报销审批" || store.updated.ApprovalTypeID == nil || *store.updated.ApprovalTypeID != 2 {
		t.Fatalf("unexpected edit: %d %#v", edited.Code, store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/approval/delete/approvalflow/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), `"success":true`) {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}
}

func TestApprovalFlowRequiresNameAndCode(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/approval/approvalflow/add/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":1`) {
		t.Fatalf("unexpected validation: %d %s", recorder.Code, recorder.Body.String())
	}
}
