package productionquality

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type testStore struct{ created Input }

func (s *testStore) List(context.Context, ListFilter) ([]QualityCheck, error) {
	return []QualityCheck{{ID: 1, TaskID: 9, TaskName: "焊接工单", CheckQuantity: 100, QualifiedQuantity: 98, DefectiveQuantity: 2, Result: 1}}, nil
}
func (s *testStore) Summary(context.Context, ListFilter) (Summary, error) {
	return Summary{Total: 1, TotalChecked: 100, TotalQualified: 98, QualifiedRate: 98}, nil
}
func (s *testStore) Create(_ context.Context, input Input) (int64, error) {
	s.created = input
	return 2, nil
}
func (s *testStore) Update(context.Context, int64, Input) error { return nil }
func (s *testStore) Delete(context.Context, int64) error        { return nil }

func TestHandlerListsCreatesAndSummarizesQualityChecks(t *testing.T) {
	store := &testStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/production/api/quality/?task=9&result=1", nil))
	if list.Code != http.StatusOK || !strings.Contains(list.Body.String(), "焊接工单") {
		t.Fatal(list.Code, list.Body.String())
	}

	create := httptest.NewRecorder()
	body := `{"task_id":9,"check_quantity":100,"qualified_quantity":98,"defective_quantity":2,"result":1,"defect_description":"气孔"}`
	mux.ServeHTTP(create, httptest.NewRequest(http.MethodPost, "/production/api/quality/", strings.NewReader(body)))
	if create.Code != http.StatusOK || store.created.TaskID != 9 || store.created.QualifiedQuantity != 98 {
		t.Fatal(create.Code, create.Body.String(), store.created)
	}

	summary := httptest.NewRecorder()
	mux.ServeHTTP(summary, httptest.NewRequest(http.MethodGet, "/production/api/quality/summary/", nil))
	if summary.Code != http.StatusOK || !strings.Contains(summary.Body.String(), `"qualified_rate":98`) {
		t.Fatal(summary.Code, summary.Body.String())
	}
}

func TestHandlerRejectsInvalidQualityQuantities(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&testStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	body := `{"task_id":9,"check_quantity":10,"qualified_quantity":8,"defective_quantity":3,"result":1}`
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/production/api/quality/", strings.NewReader(body)))
	if !strings.Contains(recorder.Body.String(), "质量检查参数错误") {
		t.Fatal(recorder.Code, recorder.Body.String())
	}
}
