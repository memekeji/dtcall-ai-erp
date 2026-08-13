package crmleads

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) { mux.HandleFunc("/customer/crm/leads/", h.routes) }
func (h Handler) routes(w http.ResponseWriter, r *http.Request) {
	tail := strings.Trim(strings.TrimPrefix(r.URL.Path, "/customer/crm/leads/"), "/")
	if (tail == "" || tail == "data") && r.Method == http.MethodGet {
		h.list(w, r)
		return
	}
	if tail == "create" && r.Method == http.MethodPost {
		h.create(w, r)
		return
	}
	if tail == "duplicate-preview" && r.Method == http.MethodGet {
		h.duplicates(w, r)
		return
	}
	if tail == "actions/assign" && r.Method == http.MethodPost {
		h.assign(w, r)
		return
	}
	if tail == "actions/invalidate" && r.Method == http.MethodPost {
		h.invalidate(w, r)
		return
	}
	parts := strings.Split(tail, "/")
	if len(parts) == 1 && r.Method == http.MethodGet {
		h.detail(w, r, parts[0])
		return
	}
	if len(parts) == 2 && parts[1] == "edit" && r.Method == http.MethodPost {
		h.update(w, r, parts[0])
		return
	}
	if len(parts) == 2 && parts[1] == "convert" && r.Method == http.MethodPost {
		h.convert(w, r, parts[0])
		return
	}
	http.NotFound(w, r)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	query := r.URL.Query()
	filter := Filter{Search: strings.TrimSpace(query.Get("q")), Status: strings.TrimSpace(query.Get("status")), OwnerID: positiveID(query.Get("owner_id")), DepartmentID: positiveID(query.Get("department_id")), Page: positiveInt(query.Get("page"), 1), Limit: positiveInt(query.Get("limit"), 20)}
	if filter.Limit > 100 {
		filter.Limit = 100
	}
	items, count, err := h.store.List(r.Context(), user, filter)
	if err != nil {
		failure(w, http.StatusInternalServerError, "线索加载失败")
		return
	}
	respond(w, http.StatusOK, map[string]any{"code": 0, "msg": "", "message": "", "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	item, err := h.store.Get(r.Context(), user, positiveID(rawID))
	if err != nil {
		failure(w, http.StatusNotFound, "线索不存在或无权访问")
		return
	}
	respond(w, http.StatusOK, map[string]any{"code": 0, "msg": "", "data": item})
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	input, message := inputFromRequest(r)
	if message != "" {
		failure(w, http.StatusBadRequest, message)
		return
	}
	item, err := h.store.Create(r.Context(), user, input)
	if err != nil {
		failure(w, http.StatusInternalServerError, "线索创建失败")
		return
	}
	respond(w, http.StatusCreated, map[string]any{"code": 0, "msg": "线索已创建", "message": "线索已创建", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	input, message := inputFromRequest(r)
	if message != "" {
		failure(w, http.StatusBadRequest, message)
		return
	}
	item, err := h.store.Update(r.Context(), user, positiveID(rawID), input)
	if err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, ErrNotFound) {
			status = http.StatusNotFound
		}
		failure(w, status, "线索不存在或无权访问")
		return
	}
	respond(w, http.StatusOK, map[string]any{"code": 0, "msg": "线索已更新", "message": "线索已更新", "data": map[string]any{"id": item.ID}})
}
func (h Handler) duplicates(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	leadID := positiveID(r.URL.Query().Get("lead_id"))
	if leadID == 0 {
		failure(w, http.StatusBadRequest, "lead_id 必须是正整数")
		return
	}
	items, err := h.store.Duplicates(r.Context(), user, leadID)
	if err != nil {
		failure(w, http.StatusNotFound, "线索不存在或无权访问")
		return
	}
	respond(w, http.StatusOK, map[string]any{"code": 0, "msg": "", "message": "", "count": len(items), "data": items})
}
func (h Handler) assign(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	var input struct {
		IDs          []int64 `json:"ids"`
		OwnerID      int64   `json:"owner_id"`
		DepartmentID int64   `json:"department_id"`
	}
	if err := json.NewDecoder(r.Body).Decode(&input); err != nil {
		failure(w, http.StatusBadRequest, "请求数据不是有效的 JSON")
		return
	}
	if err := validIDs(input.IDs); err != nil || input.OwnerID < 1 || input.DepartmentID < 1 {
		failure(w, http.StatusBadRequest, "负责人、部门和线索参数无效")
		return
	}
	results, err := h.store.Assign(r.Context(), user, uniqueIDs(input.IDs), input.OwnerID, input.DepartmentID)
	if err != nil {
		failure(w, http.StatusInternalServerError, "线索分配失败")
		return
	}
	batch(w, results)
}
func (h Handler) invalidate(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	var input struct {
		IDs    []int64 `json:"ids"`
		Reason string  `json:"reason"`
	}
	if err := json.NewDecoder(r.Body).Decode(&input); err != nil {
		failure(w, http.StatusBadRequest, "请求数据不是有效的 JSON")
		return
	}
	if strings.TrimSpace(input.Reason) == "" {
		failure(w, http.StatusBadRequest, "无效原因不能为空")
		return
	}
	if err := validIDs(input.IDs); err != nil {
		failure(w, http.StatusBadRequest, err.Error())
		return
	}
	results, err := h.store.Invalidate(r.Context(), user, uniqueIDs(input.IDs), strings.TrimSpace(input.Reason))
	if err != nil {
		failure(w, http.StatusInternalServerError, "线索作废失败")
		return
	}
	batch(w, results)
}
func (h Handler) convert(w http.ResponseWriter, r *http.Request, rawID string) {
	user, ok := h.user(r)
	if !ok {
		unauthorized(w)
		return
	}
	result, err := h.store.Convert(r.Context(), user, positiveID(rawID))
	if err != nil {
		failure(w, http.StatusBadRequest, err.Error())
		return
	}
	respond(w, http.StatusOK, map[string]any{"code": 0, "msg": "线索已转化", "message": "线索已转化", "data": result})
}
func inputFromRequest(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	score, err := strconv.Atoi(strings.TrimSpace(r.FormValue("score")))
	if r.FormValue("score") == "" {
		score = 0
	}
	input := Input{CompanyName: strings.TrimSpace(r.FormValue("company_name")), ContactName: strings.TrimSpace(r.FormValue("contact_name")), Position: strings.TrimSpace(r.FormValue("position")), Phone: strings.TrimSpace(r.FormValue("phone")), Email: strings.TrimSpace(r.FormValue("email")), Source: strings.TrimSpace(r.FormValue("source")), SourceDetail: strings.TrimSpace(r.FormValue("source_detail")), Industry: strings.TrimSpace(r.FormValue("industry")), CompanySize: strings.TrimSpace(r.FormValue("company_size")), ProductInterest: strings.TrimSpace(r.FormValue("product_interest")), Score: score, NextFollowAt: strings.TrimSpace(r.FormValue("next_follow_at"))}
	if err != nil || input.Score < 0 || input.Score > 100 {
		return Input{}, "评分必须在 0 到 100 之间"
	}
	if input.CompanyName == "" && input.ContactName == "" && input.Phone == "" && input.Email == "" {
		return Input{}, "企业、联系人、电话或邮箱至少填写一项"
	}
	if input.Email != "" && !strings.Contains(input.Email, "@") {
		return Input{}, "邮箱格式不正确"
	}
	return input, ""
}
func validIDs(ids []int64) error {
	if len(ids) == 0 {
		return errors.New("请选择至少一条线索")
	}
	if len(ids) > 100 {
		return errors.New("单次最多处理 100 条线索")
	}
	for _, id := range ids {
		if id < 1 {
			return errors.New("线索 ID 必须是正整数")
		}
	}
	return nil
}
func uniqueIDs(ids []int64) []int64 {
	seen := map[int64]bool{}
	out := make([]int64, 0, len(ids))
	for _, id := range ids {
		if !seen[id] {
			seen[id] = true
			out = append(out, id)
		}
	}
	return out
}
func positiveID(raw string) int64 {
	value, _ := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	if value < 1 {
		return 0
	}
	return value
}
func positiveInt(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}
func batch(w http.ResponseWriter, results []ActionResult) {
	success := 0
	for _, result := range results {
		if result.OK {
			success++
		}
	}
	respond(w, http.StatusOK, map[string]any{"code": 0, "msg": "批量操作已完成", "message": "批量操作已完成", "summary": map[string]int{"success": success, "failed": len(results) - success}, "results": results})
}
func unauthorized(w http.ResponseWriter) { failure(w, http.StatusUnauthorized, "登录已过期") }
func failure(w http.ResponseWriter, status int, message string) {
	respond(w, status, map[string]any{"code": status, "msg": message, "message": message, "errors": map[string]any{}})
}
func respond(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}
