package officeassets

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

const legacyPrefix = "/system/admin_office/"

func (h Handler) Register(mux *http.ServeMux) {
	for _, route := range []struct {
		path string
		next http.HandlerFunc
	}{
		{"asset/category/data/", h.categories}, {"asset/brand/data/", h.brands}, {"asset/generate_number/", h.assetNumber},
		{"asset/", h.assets}, {"asset/category/", h.categories}, {"asset/brand/", h.brands}, {"asset_repair/", h.repairs}, {"vehicle/", h.vehicles}, {"vehicle_maintenance/", h.maintenance}, {"vehicle_fee/", h.fees}, {"vehicle_oil/", h.oil},
	} {
		mux.HandleFunc("GET "+legacyPrefix+route.path, h.login(route.next))
	}
	for _, prefix := range []string{"asset", "asset_repair", "vehicle", "vehicle_maintenance", "vehicle_fee", "vehicle_oil"} {
		mux.HandleFunc("POST "+legacyPrefix+prefix+"/{rest...}", h.login(h.actionFor(prefix)))
	}
}
func (h Handler) actionFor(prefix string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		r.SetPathValue("rest", prefix+"/"+strings.Trim(r.PathValue("rest"), "/"))
		h.action(w, r)
	}
}
func (h Handler) login(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if h.currentUser == nil {
			fail(w, 401, "请先登录")
			return
		}
		if _, ok := h.currentUser(r); !ok {
			fail(w, 401, "请先登录")
			return
		}
		next(w, r)
	}
}
func (h Handler) categories(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListCategories(r.Context(), query(r))
	if err != nil {
		fail(w, 500, "资产分类加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) brands(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListBrands(r.Context(), query(r))
	if err != nil {
		fail(w, 500, "资产品牌加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) assetNumber(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.NextAssetNumber(r.Context(), time.Now().Year())
	if err != nil {
		fail(w, 500, "资产编号生成失败")
		return
	}
	raw(w, 200, map[string]any{"code": 200, "data": map[string]string{"asset_number": value}})
}
func (h Handler) assets(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListAssets(r.Context())
	if err != nil {
		fail(w, 500, "资产加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) repairs(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListRepairs(r.Context())
	if err != nil {
		fail(w, 500, "资产维修记录加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) vehicles(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListVehicles(r.Context())
	if err != nil {
		fail(w, 500, "车辆加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) maintenance(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListMaintenance(r.Context())
	if err != nil {
		fail(w, 500, "车辆保养记录加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) fees(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListFees(r.Context())
	if err != nil {
		fail(w, 500, "车辆费用记录加载失败")
		return
	}
	ok(w, data)
}
func (h Handler) oil(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListOil(r.Context())
	if err != nil {
		fail(w, 500, "车辆加油记录加载失败")
		return
	}
	ok(w, data)
}

func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	user, _ := h.currentUser(r)
	_ = r.ParseForm()
	path := strings.Trim(r.PathValue("rest"), "/")
	parts := strings.Split(path, "/")
	if len(parts) == 4 && (parts[0] == "asset" && (parts[1] == "category" || parts[1] == "brand")) && (parts[3] == "update" || parts[3] == "delete") {
		id := parseID(parts[2])
		if id < 1 {
			http.NotFound(w, r)
			return
		}
		name := strings.Join(parts[:2], "/")
		if parts[3] == "delete" {
			h.delete(w, r, name, id)
			return
		}
		path, parts = name+"/update/"+parts[2], []string{name, "update", parts[2]}
	}
	if len(parts) == 0 {
		http.NotFound(w, r)
		return
	}
	name, id := parts[0], int64(0)
	if len(parts) == 2 && parts[0] == "asset" && (parts[1] == "create" || parts[1] == "generate_number") {
		name = "asset"
	} else if len(parts) >= 2 {
		id = parseID(parts[len(parts)-1])
		if parts[len(parts)-1] == "create" {
			id = 0
		}
		name = strings.Join(parts[:len(parts)-1], "_")
	}
	if strings.HasSuffix(path, "/create") {
		id = 0
		name = strings.TrimSuffix(path, "/create")
	}
	if strings.Contains(path, "/update/") {
		name = strings.Split(path, "/update/")[0]
	}
	if strings.Contains(path, "/delete/") {
		name = strings.Split(path, "/delete/")[0]
		h.delete(w, r, name, id)
		return
	}
	if path == "asset_repair/complete/"+strconv.FormatInt(id, 10) {
		item, err := h.store.CompleteRepair(r.Context(), id)
		if err != nil {
			fail(w, 404, "资产维修记录不存在")
			return
		}
		success(w, "资产维修已完成", item)
		return
	}
	switch name {
	case "asset/category":
		x := Category{ID: id, Code: field(r, "code"), Name: field(r, "name"), ParentID: number64(r, "parent"), Description: field(r, "description"), SortOrder: number(r, "sort_order"), Active: active(r)}
		if x.Code == "" || x.Name == "" {
			fail(w, 400, "请填写分类编码和名称")
			return
		}
		saved, e := h.store.SaveCategory(r.Context(), x)
		respond(w, e, "资产分类保存成功", saved)
	case "asset/brand":
		x := Brand{ID: id, Code: field(r, "code"), Name: field(r, "name"), Description: field(r, "description"), Logo: field(r, "logo"), Active: active(r)}
		if x.Code == "" || x.Name == "" {
			fail(w, 400, "请填写品牌编码和名称")
			return
		}
		saved, e := h.store.SaveBrand(r.Context(), x)
		respond(w, e, "资产品牌保存成功", saved)
	case "asset":
		x := Asset{ID: id, AssetNumber: field(r, "asset_number"), Name: field(r, "name"), CategoryID: number64(r, "category"), BrandID: number64(r, "brand"), Model: field(r, "model"), Specification: field(r, "specification"), PurchaseDate: field(r, "purchase_date"), PurchasePrice: field(r, "purchase_price"), Supplier: field(r, "supplier"), WarrantyPeriod: number(r, "warranty_period"), Location: field(r, "location"), ResponsibleID: number64(r, "responsible_person"), DepartmentID: number64(r, "department"), Status: field(r, "status"), Description: field(r, "description")}
		if x.AssetNumber == "" || x.Name == "" || x.PurchaseDate == "" || x.PurchasePrice == "" {
			fail(w, 400, "请填写资产编号、名称、购买日期和价格")
			return
		}
		if x.Status == "" {
			x.Status = "normal"
		}
		saved, e := h.store.SaveAsset(r.Context(), x)
		respond(w, e, "资产保存成功", saved)
	case "asset_repair":
		x := Repair{ID: id, AssetID: number64(r, "asset"), ReporterID: user, RepairPersonID: number64(r, "repair_person"), FaultDescription: field(r, "fault_description"), RepairDescription: field(r, "repair_description"), RepairCost: field(r, "repair_cost"), Status: field(r, "status")}
		if x.AssetID < 1 || x.FaultDescription == "" {
			fail(w, 400, "请填写资产和故障描述")
			return
		}
		if x.Status == "" {
			x.Status = "pending"
		}
		saved, e := h.store.SaveRepair(r.Context(), x)
		respond(w, e, "资产维修记录保存成功", saved)
	case "vehicle":
		x := Vehicle{ID: id, LicensePlate: field(r, "license_plate"), Brand: field(r, "brand"), Model: field(r, "model"), Color: field(r, "color"), EngineNumber: field(r, "engine_number"), FrameNumber: field(r, "frame_number"), PurchaseDate: field(r, "purchase_date"), PurchasePrice: field(r, "purchase_price"), DriverID: number64(r, "driver"), Status: field(r, "status"), InsuranceExpire: field(r, "insurance_expire"), AnnualInspection: field(r, "annual_inspection"), Description: field(r, "description")}
		if x.LicensePlate == "" || x.Brand == "" || x.Model == "" || x.Color == "" || x.PurchaseDate == "" || x.PurchasePrice == "" {
			fail(w, 400, "请填写车辆必填信息")
			return
		}
		if x.Status == "" {
			x.Status = "normal"
		}
		saved, e := h.store.SaveVehicle(r.Context(), x)
		respond(w, e, "车辆保存成功", saved)
	case "vehicle_maintenance":
		x := VehicleMaintenance{ID: id, VehicleID: number64(r, "vehicle"), MaintenanceDate: field(r, "maintenance_date"), MaintenanceType: field(r, "maintenance_type"), Mileage: number(r, "mileage"), Cost: field(r, "cost"), ServiceProvider: field(r, "service_provider"), Description: field(r, "description"), NextMaintenance: field(r, "next_maintenance"), OperatorID: user}
		if x.VehicleID < 1 || x.MaintenanceDate == "" || x.MaintenanceType == "" || x.Cost == "" || x.Description == "" {
			fail(w, 400, "请填写车辆保养必填信息")
			return
		}
		saved, e := h.store.SaveMaintenance(r.Context(), x)
		respond(w, e, "车辆保养记录保存成功", saved)
	case "vehicle_fee":
		x := VehicleFee{ID: id, VehicleID: number64(r, "vehicle"), FeeDate: field(r, "fee_date"), FeeType: field(r, "fee_type"), Amount: first(r, "amount", "fee_amount"), Description: first(r, "description", "remarks"), PaymentMethod: field(r, "payment_method"), OperatorID: user}
		if x.VehicleID < 1 || x.FeeDate == "" || x.FeeType == "" || x.Amount == "" {
			fail(w, 400, "请填写车辆费用必填信息")
			return
		}
		saved, e := h.store.SaveFee(r.Context(), x)
		respond(w, e, "车辆费用记录保存成功", saved)
	case "vehicle_oil":
		x := VehicleOil{ID: id, VehicleID: number64(r, "vehicle"), OilDate: field(r, "oil_date"), OilType: field(r, "oil_type"), OilAmount: field(r, "oil_amount"), OilCost: field(r, "oil_cost"), Mileage: number(r, "mileage"), GasStation: field(r, "gas_station"), Description: first(r, "description", "remarks"), OperatorID: user}
		if x.VehicleID < 1 || x.OilDate == "" || x.OilAmount == "" || x.OilCost == "" {
			fail(w, 400, "请填写车辆加油必填信息")
			return
		}
		saved, e := h.store.SaveOil(r.Context(), x)
		respond(w, e, "车辆加油记录保存成功", saved)
	default:
		http.NotFound(w, r)
	}
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request, name string, id int64) {
	var e error
	switch name {
	case "asset/category":
		e = h.store.DeleteCategory(r.Context(), id)
	case "asset/brand":
		e = h.store.DeleteBrand(r.Context(), id)
	case "asset":
		e = h.store.DeleteAsset(r.Context(), id)
	case "asset_repair":
		e = h.store.DeleteRepair(r.Context(), id)
	case "vehicle":
		e = h.store.DeleteVehicle(r.Context(), id)
	case "vehicle_maintenance":
		e = h.store.DeleteMaintenance(r.Context(), id)
	case "vehicle_fee":
		e = h.store.DeleteFee(r.Context(), id)
	case "vehicle_oil":
		e = h.store.DeleteOil(r.Context(), id)
	default:
		http.NotFound(w, r)
		return
	}
	if e != nil {
		fail(w, 404, "记录不存在")
		return
	}
	success(w, "删除成功", nil)
}
func query(r *http.Request) ListQuery {
	p := number(r, "page")
	if p < 1 {
		p = 1
	}
	s := number(r, "page_size")
	if s < 1 || s > 100 {
		s = 10
	}
	return ListQuery{Keyword: first(r, "keyword", "search"), Status: field(r, "status"), Page: p, PageSize: s}
}
func field(r *http.Request, n string) string { return strings.TrimSpace(r.FormValue(n)) }
func first(r *http.Request, names ...string) string {
	for _, n := range names {
		if v := field(r, n); v != "" {
			return v
		}
	}
	return ""
}
func number64(r *http.Request, n string) int64 {
	v, _ := strconv.ParseInt(field(r, n), 10, 64)
	return v
}
func number(r *http.Request, n string) int { v, _ := strconv.Atoi(field(r, n)); return v }
func parseID(s string) int64               { v, _ := strconv.ParseInt(s, 10, 64); return v }
func active(r *http.Request) bool {
	return field(r, "is_active") != "false" && field(r, "is_active") != "0"
}
func respond(w http.ResponseWriter, e error, msg string, data any) {
	if e != nil {
		fail(w, 500, msg+"失败")
		return
	}
	success(w, msg, data)
}
func ok(w http.ResponseWriter, data any) {
	raw(w, 200, map[string]any{"code": 0, "msg": "success", "data": data})
}
func success(w http.ResponseWriter, msg string, data any) {
	raw(w, 200, map[string]any{"code": 0, "msg": msg, "data": data})
}
func fail(w http.ResponseWriter, status int, msg string) {
	raw(w, status, map[string]any{"code": 1, "msg": msg})
}
func raw(w http.ResponseWriter, status int, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(data)
}
