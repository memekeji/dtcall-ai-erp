package employee

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

type fakeStore struct {
	filter Filter
	items  []Employee
}

func (s *fakeStore) List(_ context.Context, f Filter) ([]Employee, int64, error) {
	s.filter = f
	return s.items, int64(len(s.items)), nil
}
func TestEmployeeListPreservesLegacyFiltersAndPayload(t *testing.T) {
	store := &fakeStore{items: []Employee{{ID: 7, Username: "zhang", Name: "张三", JobNumber: "S001", Mobile: "138", DepartmentName: "销售", PositionName: "销售", Status: 1, EntryAt: time.Date(2026, 1, 2, 0, 0, 0, 0, time.UTC)}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/user/admin/list/?page=2&limit=10&keyword=%E5%BC%A0&dept_id=4&status=1", nil))
	if store.filter.Page != 2 || store.filter.Limit != 10 || store.filter.DepartmentID != 4 || store.filter.Status == nil || *store.filter.Status != 1 {
		t.Fatalf("filters not preserved: %#v", store.filter)
	}
	var p map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &p)
	if p["code"] != float64(0) || p["count"] != float64(1) || p["data"].([]any)[0].(map[string]any)["entry_time"] != "2026-01-02" {
		t.Fatalf("unexpected employee payload: %#v", p)
	}
}
