package approvalrequest

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /oa/approval/list/", h.list)
	mux.HandleFunc("POST /oa/approval/request/", h.mutate)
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
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: strings.TrimSpace(r.URL.Query().Get("status")), Page: positive(r.URL.Query().Get("page"), 1), Limit: positive(r.URL.Query().Get("limit"), 20)}
	items, count, err := h.store.List(r.Context(), userID, filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批申请加载失败", "data": []Request{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}

func (h Handler) mutate(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/oa/approval/request/"), "/"), "/")
	if len(parts) == 2 && parts[1] == "delete" {
		id, err := strconv.ParseInt(parts[0], 10, 64)
		if err == nil && id > 0 && h.store.Delete(r.Context(), userID, id) == nil {
			output(w, map[string]any{"code": 0, "msg": "审批申请已删除"})
			return
		}
		output(w, map[string]any{"code": 1, "msg": "审批申请不存在或无权限操作"})
		return
	}
	input, message := parseInput(r)
	if message != "" {
		output(w, map[string]any{"code": 1, "msg": message})
		return
	}
	if len(parts) == 1 && parts[0] == "add" {
		item, err := h.store.Create(r.Context(), userID, input)
		if err != nil {
			output(w, map[string]any{"code": 1, "msg": "审批申请提交失败"})
			return
		}
		output(w, map[string]any{"code": 0, "msg": "审批申请已提交", "data": map[string]any{"id": item.ID}})
		return
	}
	if len(parts) == 2 && parts[1] == "edit" {
		id, err := strconv.ParseInt(parts[0], 10, 64)
		if err == nil && id > 0 && h.store.Update(r.Context(), userID, id, input) == nil {
			output(w, map[string]any{"code": 0, "msg": "审批申请已更新"})
			return
		}
	}
	output(w, map[string]any{"code": 1, "msg": "审批申请不存在或无权限操作"})
}

func parseInput(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	flowID, err := strconv.ParseInt(strings.TrimSpace(r.FormValue("flow_id")), 10, 64)
	input := Input{Title: strings.TrimSpace(r.FormValue("title")), Content: strings.TrimSpace(r.FormValue("content")), FlowID: flowID, Attachments: strings.TrimSpace(r.FormValue("attachments"))}
	if input.Title == "" || input.FlowID < 1 || err != nil {
		return Input{}, "请填写审批标题并选择审批流程"
	}
	if input.Attachments == "" {
		input.Attachments = "[]"
	}
	return input, ""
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
