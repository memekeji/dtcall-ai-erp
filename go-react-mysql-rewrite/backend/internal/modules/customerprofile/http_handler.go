package customerprofile

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/list/data/", h.list)
	mux.HandleFunc("GET /customer/public/list/data/", h.publicList)
	mux.HandleFunc("GET /customer/abandoned/list/data/", h.abandonedList)
	mux.HandleFunc("GET /customer/get_shared_employees/{id}/", h.sharedEmployees)
	mux.HandleFunc("POST /customer/set_customer_share/{id}/", h.setSharedEmployees)
	mux.HandleFunc("POST /customer/public/claim/{id}/", h.claimPublic)
	mux.HandleFunc("POST /customer/discard/{id}/", h.discard)
	mux.HandleFunc("POST /customer/restore/{id}/", h.restore)
	mux.HandleFunc("POST /customer/clean_abandoned/", h.cleanAbandoned)
	mux.HandleFunc("POST /customer/auto_move_to_public/", h.autoMoveToPublic)
	mux.HandleFunc("GET /customer/import/progress/", h.importProgress)
	mux.HandleFunc("POST /customer/create/", h.create)
	mux.HandleFunc("POST /customer/edit/{id}/", h.edit)
	mux.HandleFunc("POST /customer/delete/{id}/", h.delete)
}

func (h Handler) publicList(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthenticated(w)
		return
	}
	items, count, err := h.store.ListPublic(r.Context(), listFilter(r))
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户加载失败", "data": []Customer{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}
func (h Handler) abandonedList(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthenticated(w)
		return
	}
	items, count, err := h.store.ListAbandoned(r.Context(), listFilter(r))
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户加载失败", "data": []Customer{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}
func listFilter(r *http.Request) Filter {
	return Filter{Search: strings.TrimSpace(firstValue(r, "search", "customer_name")), Page: positive(r.URL.Query().Get("page"), 1), Limit: positive(r.URL.Query().Get("limit"), 20)}
}
func firstValue(r *http.Request, names ...string) string {
	for _, name := range names {
		if value := r.URL.Query().Get(name); value != "" {
			return value
		}
	}
	return ""
}
func (h Handler) sharedEmployees(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, "/customer/get_shared_employees/")
	if !valid {
		http.NotFound(w, r)
		return
	}
	items, err := h.store.SharedEmployees(r.Context(), userID, id)
	if err != nil {
		output(w, []int64{})
		return
	}
	output(w, items)
}
func (h Handler) setSharedEmployees(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, "/customer/set_customer_share/")
	if !valid {
		http.NotFound(w, r)
		return
	}
	_ = r.ParseForm()
	ids := formIDs(r.Form["user_ids[]"])
	if err := h.store.SetSharedEmployees(r.Context(), userID, id, ids); err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户不存在或无权限设置共享"})
		return
	}
	output(w, map[string]any{"code": 0, "status": "success", "msg": "客户共享设置成功"})
}
func formIDs(values []string) []int64 {
	ids := make([]int64, 0, len(values))
	for _, value := range values {
		if id, ok := parseID(value); ok {
			ids = append(ids, id)
		}
	}
	return ids
}
func (h Handler) claimPublic(w http.ResponseWriter, r *http.Request) {
	h.lifecycle(w, r, "/customer/public/claim/", h.store.ClaimPublic, "客户认领成功")
}
func (h Handler) discard(w http.ResponseWriter, r *http.Request) {
	h.lifecycle(w, r, "/customer/discard/", h.store.Discard, "客户已成功移入废弃列表")
}
func (h Handler) restore(w http.ResponseWriter, r *http.Request) {
	h.lifecycle(w, r, "/customer/restore/", h.store.Restore, "客户已成功恢复至公海")
}
func (h Handler) lifecycle(w http.ResponseWriter, r *http.Request, prefix string, action func(context.Context, int64, int64) error, message string) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, prefix)
	if !valid {
		http.NotFound(w, r)
		return
	}
	if err := action(r.Context(), userID, id); err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户不存在或当前状态不允许操作"})
		return
	}
	output(w, map[string]any{"code": 0, "status": "success", "msg": message})
}
func (h Handler) cleanAbandoned(w http.ResponseWriter, r *http.Request) {
	h.bulkLifecycle(w, r, "成功清理%d个过期废弃客户", h.store.CleanAbandoned)
}
func (h Handler) autoMoveToPublic(w http.ResponseWriter, r *http.Request) {
	h.bulkLifecycle(w, r, "成功将%d个长期未跟进客户移入公海", h.store.AutoMoveToPublic)
}
func (h Handler) bulkLifecycle(w http.ResponseWriter, r *http.Request, pattern string, action func(context.Context, int) (int, error)) {
	if _, ok := h.user(r); !ok {
		unauthenticated(w)
		return
	}
	days := positive(r.URL.Query().Get("days"), 0)
	if days == 0 {
		days = 90
	}
	if strings.Contains(pattern, "长期") && r.URL.Query().Get("days") == "" {
		days = 30
	}
	count, err := action(r.Context(), days)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "操作失败"})
		return
	}
	output(w, map[string]any{"code": 0, "status": "success", "msg": fmt.Sprintf(pattern, count)})
}
func (h Handler) importProgress(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthenticated(w)
		return
	}
	taskID := strings.TrimSpace(r.URL.Query().Get("task_id"))
	if taskID == "" {
		output(w, map[string]any{"code": 1, "msg": "任务ID不能为空"})
		return
	}
	progress, err := h.store.ImportProgress(r.Context(), taskID)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "任务不存在或已过期"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "获取进度成功", "data": progress})
}

func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	sourceID, _ := parseID(r.URL.Query().Get("customer_source"))
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("customer_name")), SourceID: sourceID, Page: positive(r.URL.Query().Get("page"), 1), Limit: positive(r.URL.Query().Get("limit"), 20)}
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户加载失败", "data": []Customer{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "", "count": count, "data": items})
}

func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	input, message := parseInput(r)
	if message != "" {
		output(w, map[string]any{"code": 1, "msg": message})
		return
	}
	item, err := h.store.Create(r.Context(), userID, input)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "客户保存失败"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "客户添加成功！", "data": map[string]any{"id": item.ID}})
}

func (h Handler) edit(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, "/customer/edit/")
	if !valid {
		http.NotFound(w, r)
		return
	}
	input, message := parseInput(r)
	if message != "" || h.store.Update(r.Context(), userID, id, input) != nil {
		if message != "" {
			output(w, map[string]any{"code": 1, "msg": message})
			return
		}
		output(w, map[string]any{"code": 1, "msg": "客户不存在或无权限操作"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "客户信息更新成功！"})
}

func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	id, valid := exactPathID(r, "/customer/delete/")
	if !valid {
		http.NotFound(w, r)
		return
	}
	if h.store.MoveToPublic(r.Context(), userID, id) != nil {
		output(w, map[string]any{"code": 1, "msg": "客户不存在或无权限操作"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "客户已成功移入公海"})
}

func parseInput(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	values := []string{"customer_source", "grade_id", "industry_id", "services_id"}
	numbers := make([]int64, len(values))
	for index, field := range values {
		value, err := parseOptionalID(r.FormValue(field))
		if err != nil {
			return Input{}, "客户基础数据必须是有效数字"
		}
		numbers[index] = value
	}
	input := Input{Name: strings.TrimSpace(r.FormValue("name")), SourceID: numbers[0], GradeID: numbers[1], IndustryID: numbers[2], ServicesID: numbers[3], Province: strings.TrimSpace(r.FormValue("province")), City: strings.TrimSpace(r.FormValue("city")), District: strings.TrimSpace(r.FormValue("district")), Town: strings.TrimSpace(r.FormValue("town")), Address: strings.TrimSpace(r.FormValue("address")), Content: strings.TrimSpace(r.FormValue("content")), Market: strings.TrimSpace(r.FormValue("market")), Remark: strings.TrimSpace(r.FormValue("remark")), TaxBank: strings.TrimSpace(r.FormValue("tax_bank")), TaxBankSN: strings.TrimSpace(r.FormValue("tax_banksn")), TaxNum: strings.TrimSpace(r.FormValue("tax_num")), TaxMobile: strings.TrimSpace(r.FormValue("tax_mobile")), TaxAddress: strings.TrimSpace(r.FormValue("tax_address"))}
	if input.Name == "" {
		return Input{}, "请填写客户名称"
	}
	return input, ""
}

func parseID(value string) (int64, bool) {
	parsed, err := strconv.ParseInt(strings.TrimSpace(value), 10, 64)
	return parsed, err == nil && parsed > 0
}
func parseOptionalID(value string) (int64, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return 0, nil
	}
	return strconv.ParseInt(value, 10, 64)
}
func exactPathID(r *http.Request, prefix string) (int64, bool) {
	raw := r.PathValue("id")
	if r.URL.Path != prefix+raw+"/" {
		return 0, false
	}
	return parseID(raw)
}
func positive(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}
func unauthenticated(w http.ResponseWriter) {
	output(w, map[string]any{"code": 401, "msg": "登录已过期"})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
