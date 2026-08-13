package contractcore

import (
	"net/http"
	"strconv"
	"strings"
)

var basicDataKinds = map[string]string{
	"product": "product", "services": "services", "service": "services",
	"category": "contract_category", "productcategory": "product_category",
	"servicecategory": "service_category", "purchasecategory": "purchase_category",
	"purchaseitem": "purchase_item",
}

func (h Handler) registerBasicData(m *http.ServeMux) {
	if h.basicData == nil {
		return
	}
	for path, kind := range basicDataKinds {
		kind := kind
		m.HandleFunc("GET /contract/"+path+"/", h.basicList(kind))
		m.HandleFunc("GET /contract/"+path+"/datalist/", h.basicList(kind))
		m.HandleFunc("POST /contract/"+path+"/add/", h.basicSave(kind))
		m.HandleFunc("POST /contract/"+path+"/edit/{id}/", h.basicSave(kind))
	}
	for _, kind := range []string{"contract_category", "product_category", "service_category", "purchase_category", "purchase_item", "product", "services"} {
		kind := kind
		m.HandleFunc("POST /contract/"+kind+"/delete/{id}/", h.basicDelete(kind))
	}
	m.HandleFunc("GET /contract/category/children/", h.basicChildren)
	m.HandleFunc("GET /contract/category/children/{parentID}/", h.basicChildren)
}

func (h Handler) basicList(kind string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		items, count, err := h.basicData.ListBasicData(r.Context(), kind, strings.TrimSpace(r.URL.Query().Get("search")))
		if err != nil {
			out(w, map[string]any{"code": 1, "msg": "获取基础资料失败", "data": []BasicData{}})
			return
		}
		out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
	}
}
func (h Handler) basicChildren(w http.ResponseWriter, r *http.Request) {
	parentID, _ := strconv.ParseInt(strings.TrimSpace(r.PathValue("parentID")), 10, 64)
	if raw := strings.TrimSpace(r.URL.Query().Get("parent_id")); raw != "" {
		parentID, _ = strconv.ParseInt(raw, 10, 64)
	}
	items, err := h.basicData.ChildrenBasicData(r.Context(), "contract_category", parentID)
	if err != nil {
		out(w, map[string]any{"code": 1, "msg": "获取分类失败", "data": []BasicData{}})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "success", "data": items})
}
func (h Handler) basicSave(kind string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		input, message := basicInput(r, kind)
		if message != "" {
			out(w, map[string]any{"code": 1, "msg": message})
			return
		}
		if raw := r.PathValue("id"); raw != "" {
			id, err := strconv.ParseInt(raw, 10, 64)
			if err != nil || id < 1 || h.basicData.UpdateBasicData(r.Context(), kind, id, input) != nil {
				out(w, map[string]any{"code": 1, "msg": "基础资料不存在或保存失败"})
				return
			}
			out(w, map[string]any{"code": 0, "msg": "保存成功"})
			return
		}
		item, err := h.basicData.CreateBasicData(r.Context(), kind, input)
		if err != nil {
			out(w, map[string]any{"code": 1, "msg": "保存失败，请检查编码是否重复"})
			return
		}
		out(w, map[string]any{"code": 0, "msg": "保存成功", "data": map[string]int64{"id": item.ID}})
	}
}
func (h Handler) basicDelete(kind string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
		if err != nil || id < 1 || h.basicData.DeleteBasicData(r.Context(), kind, id) != nil {
			out(w, map[string]any{"code": 1, "msg": "基础资料不存在"})
			return
		}
		out(w, map[string]any{"code": 0, "msg": "删除成功"})
	}
}
func basicInput(r *http.Request, kind string) (BasicDataInput, string) {
	name := strings.TrimSpace(r.FormValue("name"))
	title := strings.TrimSpace(r.FormValue("title"))
	if kind == "services" && name == "" {
		name = title
	}
	if title == "" {
		title = name
	}
	code := strings.TrimSpace(r.FormValue("code"))
	if name == "" || code == "" {
		return BasicDataInput{}, "请填写名称和编码"
	}
	parseID := func(key string) (int64, string) {
		raw := strings.TrimSpace(r.FormValue(key))
		if raw == "" {
			return 0, ""
		}
		value, err := strconv.ParseInt(raw, 10, 64)
		if err != nil || value < 0 {
			return 0, key + "参数错误"
		}
		return value, ""
	}
	parentID, message := parseID("parent_id")
	if message != "" {
		return BasicDataInput{}, message
	}
	if parentID == 0 {
		parentID, _ = parseID("pid")
	}
	categoryID, message := parseID("category_id")
	if message != "" {
		return BasicDataInput{}, message
	}
	supplierID, message := parseID("supplier_id")
	if message != "" {
		return BasicDataInput{}, message
	}
	duration, message := parseID("duration")
	if message != "" {
		return BasicDataInput{}, message
	}
	sortOrder, message := parseID("sort_order")
	if message != "" {
		return BasicDataInput{}, message
	}
	price := strings.TrimSpace(r.FormValue("price"))
	if price == "" {
		price = strings.TrimSpace(r.FormValue("reference_price"))
	}
	if price != "" {
		n, err := strconv.ParseFloat(price, 64)
		if err != nil || n < 0 {
			return BasicDataInput{}, "价格不能小于0"
		}
	}
	active := r.FormValue("is_active") != "false" && r.FormValue("is_active") != "0"
	return BasicDataInput{Name: name, Title: title, Code: code, ParentID: parentID, CategoryID: categoryID, SupplierID: supplierID, Specification: strings.TrimSpace(r.FormValue("specification")), Unit: strings.TrimSpace(r.FormValue("unit")), Price: price, Duration: duration, Description: strings.TrimSpace(r.FormValue("description")), Requirements: strings.TrimSpace(r.FormValue("requirements")), TemplatePath: strings.TrimSpace(r.FormValue("template_path")), SortOrder: sortOrder, Active: active}, ""
}
