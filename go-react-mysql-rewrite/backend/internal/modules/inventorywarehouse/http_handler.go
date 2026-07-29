package inventorywarehouse

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /inventory/api/warehouse/", h.list)
	mux.HandleFunc("POST /inventory/api/warehouse/", h.create)
	mux.HandleFunc("GET /inventory/api/warehouse/{id}/", h.detail)
	mux.HandleFunc("PUT /inventory/api/warehouse/{id}/", h.update)
	mux.HandleFunc("DELETE /inventory/api/warehouse/{id}/", h.delete)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "获取仓库失败", "data": []Warehouse{}, "count": 0})
		return
	}
	output := make([]Warehouse, len(items))
	for index, item := range items {
		output[index] = item
		output[index].WarehouseType = typeDisplay(item.WarehouseType)
		output[index].StatusDisplay = statusDisplay(item.Status)
		output[index].UsageRate = usageRate(item.Capacity, item.UsedCapacity)
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "success", "data": output, "count": len(output)})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	id, ok := warehouseID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "仓库不存在", "data": nil})
		return
	}
	item, err := h.store.Get(r.Context(), id)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "仓库不存在", "data": nil})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "success", "data": item})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	input, message := parseInput(r)
	if message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), input)
	if err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "创建失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "创建成功", "data": map[string]int64{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := warehouseID(r)
	input, message := parseInput(r)
	if !ok || message != "" {
		writeJSON(w, map[string]any{"code": 1, "msg": "仓库参数错误"})
		return
	}
	if err := h.store.Update(r.Context(), id, input); err != nil {
		writeJSON(w, map[string]any{"code": 1, "msg": "更新失败"})
		return
	}
	writeJSON(w, map[string]any{"code": 0, "msg": "更新成功", "data": map[string]int64{"id": id}})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, ok := warehouseID(r)
	if !ok {
		writeJSON(w, map[string]any{"code": 1, "msg": "仓库不存在"})
		return
	}
	err := h.store.Delete(r.Context(), id)
	if err == nil {
		writeJSON(w, map[string]any{"code": 0, "msg": "删除成功"})
		return
	}
	if errors.Is(err, ErrHasInventory) {
		writeJSON(w, map[string]any{"code": 1, "msg": "该仓库下有库存记录，无法删除"})
		return
	}
	writeJSON(w, map[string]any{"code": 1, "msg": "删除失败"})
}
func parseInput(r *http.Request) (Input, string) {
	var raw struct {
		Name          string  `json:"name"`
		Code          string  `json:"code"`
		WarehouseType string  `json:"warehouse_type"`
		Address       string  `json:"address"`
		ManagerID     int64   `json:"manager_id"`
		Phone         string  `json:"phone"`
		Email         string  `json:"email"`
		Capacity      float64 `json:"capacity"`
		Status        *int    `json:"status"`
		IsDefault     bool    `json:"is_default"`
		Remark        string  `json:"remark"`
	}
	if err := json.NewDecoder(r.Body).Decode(&raw); err != nil {
		return Input{}, "请求数据格式错误"
	}
	input := Input{Name: strings.TrimSpace(raw.Name), Code: strings.TrimSpace(raw.Code), WarehouseType: raw.WarehouseType, Address: strings.TrimSpace(raw.Address), ManagerID: raw.ManagerID, Phone: strings.TrimSpace(raw.Phone), Email: strings.TrimSpace(raw.Email), Capacity: raw.Capacity, IsDefault: raw.IsDefault, Remark: strings.TrimSpace(raw.Remark), Status: 1}
	if raw.Status != nil {
		input.Status = *raw.Status
	}
	if input.Name == "" || input.Code == "" {
		return Input{}, "仓库名称和编码不能为空"
	}
	if !validType(input.WarehouseType) || input.Capacity < 0 || (input.Status != 0 && input.Status != 1) || input.ManagerID < 0 {
		return Input{}, "仓库参数错误"
	}
	return input, ""
}
func validType(value string) bool {
	return map[string]bool{"main": true, "branch": true, "virtual": true, "production": true, "quality": true}[value]
}
func warehouseID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func typeDisplay(value string) string {
	return map[string]string{"main": "主仓库", "branch": "分仓库", "virtual": "虚拟仓库", "production": "生产仓库", "quality": "质检仓库"}[value]
}
func statusDisplay(status int) string {
	if status == 1 {
		return "启用"
	}
	return "禁用"
}
func usageRate(capacity, used float64) float64 {
	if capacity <= 0 {
		return 0
	}
	return used / capacity * 100
}
func writeJSON(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
