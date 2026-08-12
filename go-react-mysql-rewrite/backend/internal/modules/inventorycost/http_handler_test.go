package inventorycost

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	created  Input
	approved int64
}

func (s *fakeStore) List(context.Context) ([]Adjustment, error) {
	return []Adjustment{{ID: 8, Code: "COST-001", ItemName: "铝板", Status: "pending"}}, nil
}
func (s *fakeStore) Create(_ context.Context, value Input, _ int64) (int64, error) {
	s.created = value
	return 8, nil
}
func (s *fakeStore) Approve(_ context.Context, id, _ int64) error {
	s.approved = id
	return nil
}

func TestHandlerSupportsCostAdjustmentLifecycle(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/inventory/api/cost-adjustment/", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "COST-001") {
		t.Fatal(listed.Code, listed.Body.String())
	}

	created := httptest.NewRecorder()
	mux.ServeHTTP(created, httptest.NewRequest(http.MethodPost, "/inventory/api/cost-adjustment/", strings.NewReader(`{"inventory_id":5,"new_unit_cost":22.5,"remark":"月末调整"}`)))
	if created.Code != http.StatusOK || store.created.InventoryID != 5 || store.created.NewUnitCost != 22.5 {
		t.Fatal(created.Code, created.Body.String(), store.created)
	}

	approved := httptest.NewRecorder()
	mux.ServeHTTP(approved, httptest.NewRequest(http.MethodPost, "/inventory/api/cost-adjustment/8/approve/", nil))
	if approved.Code != http.StatusOK || store.approved != 8 {
		t.Fatal(approved.Code, approved.Body.String(), store.approved)
	}
}

func TestHandlerRejectsNegativeCost(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/inventory/api/cost-adjustment/", strings.NewReader(`{"inventory_id":5,"new_unit_cost":-1}`)))
	if !strings.Contains(recorder.Body.String(), "成本调整参数错误") {
		t.Fatal(recorder.Body.String())
	}
}
