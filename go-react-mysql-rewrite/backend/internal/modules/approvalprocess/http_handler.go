package approvalprocess

import (
	"encoding/json"
	"errors"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /approval/pending/api/", h.pending)
	// A prefix handler avoids ServeMux ambiguity with the legacy
	// /approval/approval_type/ route while retaining /approval/{id}/records/.
	mux.HandleFunc("GET /approval/", h.recordsRouter)
	mux.HandleFunc("POST /approval/api/{id}/action/", h.action)
	mux.HandleFunc("POST /oa/approval/submit/{id}/", h.legacyAction)
}

func (h Handler) recordsRouter(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/approval/"), "/"), "/")
	if len(parts) != 2 || parts[1] != "records" {
		http.NotFound(w, r)
		return
	}
	r.SetPathValue("id", parts[0])
	h.records(w, r)
}

func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}

func (h Handler) pending(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	if !ok {
		output(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Page: positive(r.URL.Query().Get("page"), 1), Limit: positive(r.URL.Query().Get("limit"), 20)}
	items, count, err := h.store.ListPending(r.Context(), userID, filter)
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "待办审批加载失败", "data": []Pending{}})
		return
	}
	output(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}

func (h Handler) records(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := approvalID(r)
	if !ok {
		output(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批记录不存在"})
		return
	}
	items, err := h.store.Records(r.Context(), userID, id)
	if errors.Is(err, ErrNotFound) {
		output(w, map[string]any{"code": 1, "msg": "审批记录不存在"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批记录加载失败"})
		return
	}
	output(w, map[string]any{"code": 0, "data": items})
}

func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := approvalID(r)
	if !ok {
		output(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批申请不存在"})
		return
	}
	var input ActionInput
	if json.NewDecoder(r.Body).Decode(&input) != nil {
		output(w, map[string]any{"code": 1, "msg": "数据格式错误"})
		return
	}
	input.Action, input.Comment = strings.TrimSpace(input.Action), strings.TrimSpace(input.Comment)
	if input.Action != "approve" && input.Action != "reject" {
		output(w, map[string]any{"code": 1, "msg": "不支持的审批操作"})
		return
	}
	h.performAction(w, r, userID, id, input)
}

func (h Handler) legacyAction(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.user(r)
	id, err := approvalID(r)
	if !ok {
		output(w, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批申请不存在"})
		return
	}
	var payload struct {
		Action  string `json:"action"`
		Status  string `json:"status"`
		Comment string `json:"comment"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		output(w, map[string]any{"code": 1, "msg": "数据格式错误"})
		return
	}
	action := strings.TrimSpace(payload.Action)
	if action == "" {
		action = strings.TrimSpace(payload.Status)
	}
	switch action {
	case "approved":
		action = "approve"
	case "rejected":
		action = "reject"
	}
	if action != "approve" && action != "reject" {
		output(w, map[string]any{"code": 1, "msg": "不支持的审批操作"})
		return
	}
	h.performAction(w, r, userID, id, ActionInput{Action: action, Comment: strings.TrimSpace(payload.Comment)})
}

func (h Handler) performAction(w http.ResponseWriter, r *http.Request, userID, id int64, input ActionInput) {
	result, err := h.store.Action(r.Context(), userID, id, input)
	if errors.Is(err, ErrNotFound) {
		output(w, map[string]any{"code": 1, "msg": "待办审批不存在或已处理"})
		return
	}
	if err != nil {
		output(w, map[string]any{"code": 1, "msg": "审批处理失败"})
		return
	}
	output(w, map[string]any{"code": 0, "msg": result.Message, "data": map[string]string{"status": result.Status}})
}

func approvalID(r *http.Request) (int64, error) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		return 0, errors.New("invalid approval id")
	}
	return id, nil
}

func positive(raw string, fallback int) int {
	value, err := strconv.Atoi(raw)
	if err != nil || value < 1 {
		return fallback
	}
	return value
}

func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
