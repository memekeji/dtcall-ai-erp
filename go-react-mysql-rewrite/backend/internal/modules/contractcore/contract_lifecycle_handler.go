package contractcore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
)

func (h Handler) registerLifecycle(m *http.ServeMux) {
	m.HandleFunc("POST /contract/archive/action/", h.contractAction("archive"))
	m.HandleFunc("POST /contract/archive/unarchive/", h.contractAction("unarchive"))
	m.HandleFunc("POST /contract/terminate/action/", h.contractAction("terminate"))
	m.HandleFunc("POST /contract/cancel/action/", h.contractAction("cancel"))
}

func (h Handler) contractAction(kind string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		action, message := contractActionInput(r, kind)
		if message != "" {
			out(w, map[string]any{"code": 1, "msg": message})
			return
		}
		if h.currentUser != nil {
			action.ActorID, _ = h.currentUser(r)
		}
		if err := h.lifecycle.TransitionContract(r.Context(), action); err != nil {
			out(w, map[string]any{"code": 1, "msg": contractActionFailedMessage(kind)})
			return
		}
		out(w, map[string]any{"code": 0, "msg": contractActionSuccessMessage(kind)})
	}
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
