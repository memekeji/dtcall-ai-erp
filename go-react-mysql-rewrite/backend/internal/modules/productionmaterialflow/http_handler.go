package productionmaterialflow

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	for _, value := range []struct {
		kind DocumentType
		path string
	}{{Issue, "material-issue"}, {Return, "material-return"}, {Scrap, "material-scrap"}} {
		h.registerDocument(mux, value.kind, value.path)
	}
}

func (h Handler) registerDocument(mux *http.ServeMux, kind DocumentType, path string) {
	base := "/production/api/" + path + "/"
	mux.HandleFunc("GET "+base, h.list(kind))
	mux.HandleFunc("POST "+base, h.create(kind))
	mux.HandleFunc("PUT "+base+"{id}/", h.update(kind))
	mux.HandleFunc("POST "+base+"{id}/review/", h.transition(kind, "review"))
	mux.HandleFunc("POST "+base+"{id}/execute/", h.transition(kind, "execute"))
	mux.HandleFunc("POST "+base+"{id}/cancel/", h.transition(kind, "cancel"))
}
func (h Handler) list(kind DocumentType) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		values, err := h.store.List(r.Context(), kind)
		if err != nil {
			write(w, 1, "生产物料单据加载失败", []Document{})
			return
		}
		write(w, 0, "success", values)
	}
}
func (h Handler) create(kind DocumentType) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		value, ok := parse(r, kind)
		if !ok {
			write(w, 1, "生产物料单据参数错误", nil)
			return
		}
		id, err := h.store.Create(r.Context(), value)
		if err != nil {
			write(w, 1, "创建生产物料单据失败", nil)
			return
		}
		write(w, 0, "创建成功", map[string]int64{"id": id})
	}
}
func (h Handler) update(kind DocumentType) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, valid := routeID(r)
		value, ok := parse(r, kind)
		if !valid || !ok || h.store.Update(r.Context(), id, value) != nil {
			write(w, 1, "更新生产物料单据失败", nil)
			return
		}
		write(w, 0, "更新成功", map[string]int64{"id": id})
	}
}
func (h Handler) transition(kind DocumentType, action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		id, valid := routeID(r)
		if !valid || h.store.Transition(r.Context(), 0, id, kind, action) != nil {
			write(w, 1, "生产物料单据状态不允许该操作", nil)
			return
		}
		write(w, 0, "操作成功", nil)
	}
}
func parse(r *http.Request, kind DocumentType) (Input, bool) {
	var value Input
	if json.NewDecoder(r.Body).Decode(&value) != nil {
		return Input{}, false
	}
	value.DocumentType, value.Code, value.DocumentDate, value.Reason, value.Description = kind, strings.TrimSpace(value.Code), strings.TrimSpace(value.DocumentDate), strings.TrimSpace(value.Reason), strings.TrimSpace(value.Description)
	if value.ProductionPlanID <= 0 || value.MaterialRequestID < 0 || value.WarehouseID < 0 || len(value.Items) == 0 || (kind != Issue && value.Reason == "") {
		return Input{}, false
	}
	if value.DocumentDate != "" {
		if _, err := time.Parse("2006-01-02", value.DocumentDate); err != nil {
			return Input{}, false
		}
	}
	for index := range value.Items {
		item := &value.Items[index]
		item.ItemCode, item.ItemName, item.Unit, item.Specification, item.Remark = strings.TrimSpace(item.ItemCode), strings.TrimSpace(item.ItemName), strings.TrimSpace(item.Unit), strings.TrimSpace(item.Specification), strings.TrimSpace(item.Remark)
		if item.ItemID <= 0 || item.Quantity <= 0 || item.UnitCost < 0 {
			return Input{}, false
		}
		item.Amount = item.Quantity * item.UnitCost
	}
	if kind != Issue && (value.MaterialRequestID != 0 || anyRequestItemLink(value.Items)) {
		return Input{}, false
	}
	if value.MaterialRequestID == 0 && anyRequestItemLink(value.Items) {
		return Input{}, false
	}
	if value.MaterialRequestID > 0 && !allRequestItemsLinked(value.Items) {
		return Input{}, false
	}
	return value, true
}
func anyRequestItemLink(items []Item) bool {
	for _, item := range items {
		if item.MaterialRequestItemID > 0 {
			return true
		}
	}
	return false
}
func allRequestItemsLinked(items []Item) bool {
	for _, item := range items {
		if item.MaterialRequestItemID <= 0 {
			return false
		}
	}
	return true
}
func routeID(r *http.Request) (int64, bool) {
	value, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return value, err == nil && value > 0
}
func write(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
