package inventoryaccounting

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	profile Profile
	updated Input
}

func (s *fakeStore) Get(context.Context) (Profile, []Account, error) {
	return s.profile, []Account{{ID: 11, Code: "1405", Name: "库存商品"}, {ID: 12, Code: "2202", Name: "采购暂估"}, {ID: 13, Code: "6401", Name: "主营业务成本"}, {ID: 14, Code: "1406", Name: "成本差异"}}, nil
}
func (s *fakeStore) Save(_ context.Context, input Input) error { s.updated = input; return nil }

func TestHandlerGetsAndSavesCompleteProfile(t *testing.T) {
	store := &fakeStore{profile: Profile{ID: 3, InventoryAccountID: 11, IsActive: true}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)

	get := httptest.NewRecorder()
	mux.ServeHTTP(get, httptest.NewRequest(http.MethodGet, "/inventory/api/accounting-profile/", nil))
	if get.Code != http.StatusOK || !strings.Contains(get.Body.String(), "库存商品") {
		t.Fatal(get.Code, get.Body.String())
	}

	post := httptest.NewRecorder()
	body := `{"inventory_account_id":11,"purchase_clearing_account_id":12,"cost_of_sales_account_id":13,"cost_variance_account_id":14,"is_active":true}`
	mux.ServeHTTP(post, httptest.NewRequest(http.MethodPost, "/inventory/api/accounting-profile/", strings.NewReader(body)))
	if post.Code != http.StatusOK || store.updated.CostVarianceAccountID != 14 || !store.updated.IsActive {
		t.Fatal(post.Code, post.Body.String(), store.updated)
	}
}

func TestHandlerRejectsIncompleteProfile(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/inventory/api/accounting-profile/", strings.NewReader(`{"inventory_account_id":11}`)))
	if !strings.Contains(response.Body.String(), "请完整配置") {
		t.Fatal(response.Body.String())
	}
}
