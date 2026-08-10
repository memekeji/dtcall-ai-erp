package contractcore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) registerLifecycle(m *http.ServeMux) {
	m.HandleFunc("GET /contract/archive/", h.contractLifecycleList("archive"))
	m.HandleFunc("GET /contract/archive/datalist/", h.contractLifecycleList("archive"))
	m.HandleFunc("GET /contract/archivelist/", h.contractLifecycleList("archive"))
	m.HandleFunc("GET /contract/terminate/", h.contractLifecycleList("terminate"))
	m.HandleFunc("GET /contract/terminate/datalist/", h.contractLifecycleList("terminate"))
	m.HandleFunc("GET /contract/stoplist/", h.contractLifecycleList("terminate"))
	m.HandleFunc("GET /contract/cancel/", h.contractLifecycleList("cancel"))
	m.HandleFunc("GET /contract/cancel/datalist/", h.contractLifecycleList("cancel"))
	m.HandleFunc("GET /contract/voidlist/", h.contractLifecycleList("cancel"))
	m.HandleFunc("POST /contract/archive/action/", h.contractAction("archive"))
	m.HandleFunc("POST /contract/archive/unarchive/", h.contractAction("unarchive"))
	m.HandleFunc("POST /contract/terminate/action/", h.contractAction("terminate"))
	m.HandleFunc("POST /contract/cancel/action/", h.contractAction("cancel"))
}

func (h Handler) contractLifecycleList(lifecycle string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		items, count, err := h.contracts.ListContracts(r.Context(), ContractFilter{
			Search: strings.TrimSpace(r.URL.Query().Get("search")), Lifecycle: lifecycle,
			Page: contractPositive(r.URL.Query().Get("page"), 1), Limit: contractPositive(r.URL.Query().Get("limit"), 20),
		})
		if err != nil {
			out(w, map[string]any{"code": 1, "msg": "合同加载失败", "data": []Contract{}})
			return
		}
		out(w, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
	}
}

func (h Handler) registerApprovalActions(m *http.ServeMux) {
	m.HandleFunc("POST /contract/sales/approval/action/", h.contractApprovalAction)
}

func (h Handler) contractApprovalAction(w http.ResponseWriter, r *http.Request) {
	actorID, ok := h.authenticatedActor(w, r)
	if !ok {
		return
	}
	var payload struct {
		ID       int64  `json:"id"`
		RecordID int64  `json:"record_id"`
		Action   string `json:"action"`
		Comment  string `json:"comment"`
		Notes    string `json:"notes"`
	}
	if json.NewDecoder(r.Body).Decode(&payload) != nil {
		out(w, map[string]any{"code": 1, "msg": "缺少合同ID"})
		return
	}
	if payload.ID < 1 {
		payload.ID = payload.RecordID
	}
	kind, message := contractApprovalKind(payload.Action)
	if payload.ID < 1 || kind == "" {
		out(w, map[string]any{"code": 1, "msg": "审批操作参数错误"})
		return
	}
	remark := strings.TrimSpace(payload.Comment)
	if remark == "" {
		remark = strings.TrimSpace(payload.Notes)
	}
	if err := h.lifecycle.TransitionContract(r.Context(), ContractAction{ID: payload.ID, ActorID: actorID, Kind: kind, Remark: remark}); err != nil {
		out(w, map[string]any{"code": 1, "msg": "审批操作失败，请确认合同状态后重试"})
		return
	}
	status := map[string]int64{"approval_submit": 1, "approval_approve": 2, "approval_reject": 3, "approval_revoke": 4}[kind]
	out(w, map[string]any{"code": 0, "msg": message, "approval_status": status})
}

func contractApprovalKind(action string) (string, string) {
	switch strings.ToLower(strings.TrimSpace(action)) {
	case "submit":
		return "approval_submit", "已提交审批"
	case "approve", "approved":
		return "approval_approve", "审批已通过"
	case "reject", "rejected":
		return "approval_reject", "审批已驳回"
	case "revoke", "withdraw", "cancel":
		return "approval_revoke", "已撤销审批"
	default:
		return "", ""
	}
}

func (h Handler) contractAction(kind string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		actorID, ok := h.authenticatedActor(w, r)
		if !ok {
			return
		}
		action, message := contractActionInput(r, kind)
		if message != "" {
			out(w, map[string]any{"code": 1, "msg": message})
			return
		}
		action.ActorID = actorID
		if err := h.lifecycle.TransitionContract(r.Context(), action); err != nil {
			out(w, map[string]any{"code": 1, "msg": contractActionFailedMessage(kind)})
			return
		}
		out(w, map[string]any{"code": 0, "msg": contractActionSuccessMessage(kind)})
	}
}

func (h Handler) authenticatedActor(w http.ResponseWriter, r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		contractUnauthorized(w)
		return 0, false
	}
	userID, ok := h.currentUser(r)
	if !ok || userID < 1 {
		contractUnauthorized(w)
		return 0, false
	}
	return userID, true
}

func contractUnauthorized(w http.ResponseWriter) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(http.StatusUnauthorized)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 401, "msg": "登录已过期"})
}

func contractActionInput(r *http.Request, kind string) (ContractAction, string) {
	var raw struct {
		ID     int64  `json:"id"`
		Remark string `json:"remark"`
	}
	if strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		if err := json.NewDecoder(r.Body).Decode(&raw); err != nil {
			return ContractAction{}, "缺少合同ID"
		}
	} else {
		raw.ID = contractActionID(r.FormValue("id"))
		raw.Remark = r.FormValue("remark")
	}
	if raw.ID < 1 {
		return ContractAction{}, "缺少合同ID"
	}
	return ContractAction{ID: raw.ID, Kind: kind, Remark: strings.TrimSpace(raw.Remark)}, ""
}
func contractActionID(raw string) int64 {
	id, _ := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	return id
}
func contractActionSuccessMessage(kind string) string {
	return map[string]string{"archive": "归档成功", "unarchive": "取消归档成功", "terminate": "终止成功", "cancel": "作废成功"}[kind]
}
func contractActionFailedMessage(kind string) string {
	return map[string]string{"archive": "归档操作失败，请确认合同状态后重试", "unarchive": "归档操作失败，请确认合同状态后重试", "terminate": "终止操作失败，请确认合同状态后重试", "cancel": "作废操作失败，请确认合同状态后重试"}[kind]
}
