package productionmaterialflow

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerTestStore struct {
	created Input
	action  string
}

func (s *handlerTestStore) List(context.Context, DocumentType) ([]Document, error) {
	return []Document{{ID: 7, Code: "ISS-001", DocumentType: Issue, Status: 1, StatusDisplay: "待审核"}}, nil
}
func (s *handlerTestStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 7, nil
}
func (s *handlerTestStore) Update(context.Context, int64, Input) error { return nil }
func (s *handlerTestStore) Transition(_ context.Context, _ int64, _ int64, _ DocumentType, action string) error {
	s.action = action
	return nil
}

func TestHandlerCreatesIssueAndExecutesLifecycle(t *testing.T) {
	store := &handlerTestStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	create := `{"code":"ISS-001","production_plan_id":8,"warehouse_id":2,"items":[{"item_id":3,"quantity":2,"unit_cost":12.5}]}`
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/material-issue/", strings.NewReader(create)))
	if recorder.Code != http.StatusOK || store.created.DocumentType != Issue || len(store.created.Items) != 1 || store.created.Items[0].Quantity != 2 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.created)
	}

	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/material-issue/7/review/", nil))
	if recorder.Code != http.StatusOK || store.action != "review" {
		t.Fatal(recorder.Code, recorder.Body.String(), store.action)
	}
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/material-issue/7/execute/", nil))
	if recorder.Code != http.StatusOK || store.action != "execute" {
		t.Fatal(recorder.Code, recorder.Body.String(), store.action)
	}
}
