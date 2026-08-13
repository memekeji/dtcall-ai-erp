package officeassets

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	asset       Asset
	repair      Repair
	vehicle     Vehicle
	maintenance VehicleMaintenance
	fee         VehicleFee
	oil         VehicleOil
	categories  []Category
	brands      []Brand
}

func (s *fakeStore) ListCategories(context.Context, ListQuery) (Page[Category], error) {
	return Page[Category]{Items: s.categories, Total: len(s.categories)}, nil
}
func (s *fakeStore) SaveCategory(_ context.Context, x Category) (Category, error) {
	x.ID = 1
	s.categories = append(s.categories, x)
	return x, nil
}
func (s *fakeStore) DeleteCategory(context.Context, int64) error { return nil }
func (s *fakeStore) ListBrands(context.Context, ListQuery) (Page[Brand], error) {
	return Page[Brand]{Items: s.brands, Total: len(s.brands)}, nil
}
func (s *fakeStore) SaveBrand(_ context.Context, x Brand) (Brand, error) {
	x.ID = 2
	s.brands = append(s.brands, x)
	return x, nil
}
func (s *fakeStore) DeleteBrand(context.Context, int64) error             { return nil }
func (s *fakeStore) NextAssetNumber(context.Context, int) (string, error) { return "ZC20260003", nil }
func (s *fakeStore) ListAssets(context.Context) ([]Asset, error)          { return []Asset{s.asset}, nil }
func (s *fakeStore) SaveAsset(_ context.Context, x Asset) (Asset, error) {
	x.ID = 3
	s.asset = x
	return x, nil
}
func (s *fakeStore) DeleteAsset(context.Context, int64) error      { return nil }
func (s *fakeStore) ListRepairs(context.Context) ([]Repair, error) { return []Repair{s.repair}, nil }
func (s *fakeStore) SaveRepair(_ context.Context, x Repair) (Repair, error) {
	x.ID = 4
	s.repair = x
	return x, nil
}
func (s *fakeStore) CompleteRepair(_ context.Context, id int64) (Repair, error) {
	s.repair.ID, s.repair.Status = id, "completed"
	return s.repair, nil
}
func (s *fakeStore) DeleteRepair(context.Context, int64) error { return nil }
func (s *fakeStore) ListVehicles(context.Context) ([]Vehicle, error) {
	return []Vehicle{s.vehicle}, nil
}
func (s *fakeStore) SaveVehicle(_ context.Context, x Vehicle) (Vehicle, error) {
	x.ID = 5
	s.vehicle = x
	return x, nil
}
func (s *fakeStore) DeleteVehicle(context.Context, int64) error { return nil }
func (s *fakeStore) ListMaintenance(context.Context) ([]VehicleMaintenance, error) {
	return []VehicleMaintenance{s.maintenance}, nil
}
func (s *fakeStore) SaveMaintenance(_ context.Context, x VehicleMaintenance) (VehicleMaintenance, error) {
	x.ID = 6
	s.maintenance = x
	return x, nil
}
func (s *fakeStore) DeleteMaintenance(context.Context, int64) error { return nil }
func (s *fakeStore) ListFees(context.Context) ([]VehicleFee, error) { return []VehicleFee{s.fee}, nil }
func (s *fakeStore) SaveFee(_ context.Context, x VehicleFee) (VehicleFee, error) {
	x.ID = 7
	s.fee = x
	return x, nil
}
func (s *fakeStore) DeleteFee(context.Context, int64) error        { return nil }
func (s *fakeStore) ListOil(context.Context) ([]VehicleOil, error) { return []VehicleOil{s.oil}, nil }
func (s *fakeStore) SaveOil(_ context.Context, x VehicleOil) (VehicleOil, error) {
	x.ID = 8
	s.oil = x
	return x, nil
}
func (s *fakeStore) DeleteOil(context.Context, int64) error { return nil }

func TestLegacyAssetAndVehicleRoutes(t *testing.T) {
	store := &fakeStore{categories: []Category{{ID: 1, Code: "IT", Name: "设备"}}, brands: []Brand{{ID: 2, Code: "IBM", Name: "IBM"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, path := range []string{"/system/admin_office/asset/category/data/?keyword=%E8%AE%BE", "/system/admin_office/asset/brand/data/", "/system/admin_office/asset/", "/system/admin_office/asset_repair/", "/system/admin_office/vehicle/", "/system/admin_office/vehicle_maintenance/", "/system/admin_office/vehicle_fee/", "/system/admin_office/vehicle_oil/"} {
		r := httptest.NewRecorder()
		mux.ServeHTTP(r, httptest.NewRequest(http.MethodGet, path, nil))
		if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), `"code":0`) {
			t.Fatalf("route %s failed: %d %s", path, r.Code, r.Body.String())
		}
	}
	r := httptest.NewRecorder()
	mux.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/system/admin_office/asset/generate_number/", nil))
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), `"asset_number":"ZC20260003"`) {
		t.Fatalf("asset number route failed: %d %s", r.Code, r.Body.String())
	}

	postForm(t, mux, "/system/admin_office/asset/create/", url.Values{"asset_number": {"ZC20260003"}, "name": {"笔记本"}, "purchase_date": {"2026-08-01"}, "purchase_price": {"5999.00"}})
	if store.asset.Name != "笔记本" || store.asset.PurchasePrice != "5999.00" {
		t.Fatalf("asset input not persisted: %#v", store.asset)
	}
	postForm(t, mux, "/system/admin_office/asset/category/create/", url.Values{"code": {"OFFICE"}, "name": {"办公"}})
	postForm(t, mux, "/system/admin_office/asset/category/1/update/", url.Values{"code": {"OFFICE"}, "name": {"行政办公"}})
	postForm(t, mux, "/system/admin_office/asset/brand/create/", url.Values{"code": {"LEN"}, "name": {"联想"}})
	if len(store.categories) < 2 || len(store.brands) < 2 {
		t.Fatalf("category or brand was not saved")
	}
	postForm(t, mux, "/system/admin_office/asset_repair/create/", url.Values{"asset": {"3"}, "fault_description": {"无法开机"}})
	postForm(t, mux, "/system/admin_office/asset_repair/complete/4/", nil)
	if store.repair.ReporterID != 9 || store.repair.Status != "completed" {
		t.Fatalf("repair workflow failed: %#v", store.repair)
	}
	postForm(t, mux, "/system/admin_office/vehicle/create/", url.Values{"license_plate": {"京A12345"}, "brand": {"比亚迪"}, "model": {"汉"}, "color": {"黑"}, "purchase_date": {"2026-08-01"}, "purchase_price": {"200000"}})
	postForm(t, mux, "/system/admin_office/vehicle_maintenance/create/", url.Values{"vehicle": {"5"}, "maintenance_date": {"2026-08-02"}, "maintenance_type": {"maintain"}, "cost": {"400"}, "description": {"保养"}})
	postForm(t, mux, "/system/admin_office/vehicle_fee/create/", url.Values{"vehicle": {"5"}, "fee_date": {"2026-08-02"}, "fee_type": {"fuel"}, "amount": {"300"}})
	postForm(t, mux, "/system/admin_office/vehicle_oil/create/", url.Values{"vehicle": {"5"}, "oil_date": {"2026-08-02"}, "oil_amount": {"30"}, "oil_cost": {"250"}})
	if store.vehicle.LicensePlate == "" || store.maintenance.VehicleID != 5 || store.fee.OperatorID != 9 || store.oil.OperatorID != 9 {
		t.Fatalf("vehicle records not persisted: %#v %#v %#v %#v", store.vehicle, store.maintenance, store.fee, store.oil)
	}
}

func TestAssetVehicleRoutesValidateAndRequireLogin(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 0, false })).Register(mux)
	r := httptest.NewRecorder()
	mux.ServeHTTP(r, httptest.NewRequest(http.MethodGet, "/system/admin_office/asset/", nil))
	if r.Code != http.StatusUnauthorized {
		t.Fatalf("expected login requirement, got %d", r.Code)
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 1, true })).Register(mux)
	r = httptest.NewRecorder()
	mux.ServeHTTP(r, httptest.NewRequest(http.MethodPost, "/system/admin_office/vehicle/create/", strings.NewReader("license_plate=A")))
	if r.Code != http.StatusBadRequest || !strings.Contains(r.Body.String(), "请填写") {
		t.Fatalf("expected validation response: %d %s", r.Code, r.Body.String())
	}
}

func postForm(t *testing.T, mux *http.ServeMux, path string, values url.Values) {
	t.Helper()
	encoded := ""
	if values != nil {
		encoded = values.Encode()
	}
	r := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, path, strings.NewReader(encoded))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(r, req)
	if r.Code != http.StatusOK || !strings.Contains(r.Body.String(), `"code":0`) {
		t.Fatalf("post %s failed: %d %s", path, r.Code, r.Body.String())
	}
}
