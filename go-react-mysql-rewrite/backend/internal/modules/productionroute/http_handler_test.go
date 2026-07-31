package productionroute

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerTestStore struct {
	createdSet   ProcedureSetInput
	createdRoute ProcessRouteInput
	auditedID    int64
}

func (s *handlerTestStore) ListProcedureSets(context.Context) ([]ProcedureSet, error) {
	return []ProcedureSet{{ID: 1, Name: "标准工序集", Code: "PS-001", Items: []ProcedureItem{{Sequence: 1, ProcedureID: 7}}}}, nil
}
func (s *handlerTestStore) CreateProcedureSet(_ context.Context, value ProcedureSetInput) (int64, error) {
	s.createdSet = value
	return 2, nil
}
func (s *handlerTestStore) UpdateProcedureSet(context.Context, int64, ProcedureSetInput) error {
	return nil
}
func (s *handlerTestStore) DeleteProcedureSet(context.Context, int64) error { return nil }
func (s *handlerTestStore) ListProcessRoutes(context.Context) ([]ProcessRoute, error) {
	return []ProcessRoute{{ID: 8, Name: "装配路线", Code: "PR-001", Status: 1}}, nil
}
func (s *handlerTestStore) CreateProcessRoute(_ context.Context, value ProcessRouteInput) (int64, error) {
	s.createdRoute = value
	return 9, nil
}
func (s *handlerTestStore) UpdateProcessRoute(context.Context, int64, ProcessRouteInput) error {
	return nil
}
func (s *handlerTestStore) DeleteProcessRoute(context.Context, int64) error { return nil }
func (s *handlerTestStore) AuditProcessRoute(_ context.Context, id int64) error {
	s.auditedID = id
	return nil
}
func (s *handlerTestStore) CopyProcessRoute(context.Context, int64) (int64, error) { return 10, nil }

func TestHandlerCreatesOrderedProcedureSet(t *testing.T) {
	store := &handlerTestStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	body := `{"name":"装配工序集","code":"PS-002","status":1,"items":[{"procedure_id":7,"sequence":1,"estimated_time":1.5}]}`
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/procedure-set/", strings.NewReader(body)))
	if recorder.Code != http.StatusOK || store.createdSet.Items[0].Sequence != 1 || store.createdSet.Items[0].EstimatedTime != 1.5 {
		t.Fatal(recorder.Code, recorder.Body.String(), store.createdSet)
	}
}

func TestHandlerAuditsProcessRoute(t *testing.T) {
	store := &handlerTestStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/process-route/8/audit/", nil))
	if recorder.Code != http.StatusOK || store.auditedID != 8 || !strings.Contains(recorder.Body.String(), "审核成功") {
		t.Fatal(recorder.Code, recorder.Body.String(), store.auditedID)
	}
}
