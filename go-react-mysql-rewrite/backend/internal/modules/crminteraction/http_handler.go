package crminteraction

import (
	"context"
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/callrecord/", h.callPage)
	mux.HandleFunc("GET /customer/contact/list/data/", h.contacts)
	mux.HandleFunc("POST /customer/contact/{rest...}", h.contactPost)
	mux.HandleFunc("GET /customer/followup/data/", h.follows)
	mux.HandleFunc("POST /customer/followup/{rest...}", h.followPost)
	mux.HandleFunc("GET /customer/callrecord/data/", h.calls)
	mux.HandleFunc("POST /customer/callrecord/{rest...}", h.callPost)
	mux.HandleFunc("POST /customer/call/status/update/", h.updateCallStatus)
}

func (h Handler) callPage(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.user(r); !ok {
		unauthenticated(w)
		return
	}
	http.Redirect(w, r, "/#crm-interactions", http.StatusTemporaryRedirect)
}
func (h Handler) contactPost(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(r.URL.Path, "/customer/contact/")
	if strings.HasPrefix(path, "delete/") {
		h.deleteContact(w, r)
		return
	}
	h.saveContact(w, r)
}
func (h Handler) followPost(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(r.URL.Path, "/customer/followup/")
	if strings.HasPrefix(path, "delete/") {
		h.deleteFollow(w, r)
		return
	}
	h.saveFollow(w, r)
}
func (h Handler) callPost(w http.ResponseWriter, r *http.Request) {
	path := strings.TrimPrefix(r.URL.Path, "/customer/callrecord/")
	if strings.HasPrefix(path, "delete/") {
		h.deleteCall(w, r)
		return
	}
	h.saveCall(w, r)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) contacts(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	items, err := h.store.ListContacts(r.Context(), user, optionalID(r.URL.Query().Get("customer_id")))
	if err != nil {
		failed(w, "联系人加载失败")
		return
	}
	output(w, map[string]any{"code": 0, "data": items, "count": len(items)})
}
func (h Handler) follows(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	items, err := h.store.ListFollowRecords(r.Context(), user, optionalID(r.URL.Query().Get("customer_id")))
	if err != nil {
		failed(w, "跟进记录加载失败")
		return
	}
	output(w, map[string]any{"code": 0, "data": items, "count": len(items)})
}
func (h Handler) calls(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	items, err := h.store.ListCallRecords(r.Context(), user, optionalID(r.URL.Query().Get("customer_id")))
	if err != nil {
		failed(w, "呼叫记录加载失败")
		return
	}
	output(w, map[string]any{"code": 0, "data": items, "count": len(items)})
}
func (h Handler) saveContact(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	input, message := contactInput(r)
	if message != "" {
		failed(w, message)
		return
	}
	item, err := h.store.SaveContact(r.Context(), user, pathID(r), input)
	if err != nil {
		failed(w, "客户不存在或无权限操作")
		return
	}
	output(w, map[string]any{"code": 0, "msg": "联系人保存成功", "data": item})
}
func (h Handler) saveFollow(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	input, message := followInput(r, user)
	if message != "" {
		failed(w, message)
		return
	}
	item, err := h.store.SaveFollowRecord(r.Context(), user, pathID(r), input)
	if err != nil {
		failed(w, "客户不存在或无权限操作")
		return
	}
	output(w, map[string]any{"code": 0, "msg": "跟进记录保存成功", "data": item})
}
func (h Handler) saveCall(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	input, message := callInput(r)
	if message != "" {
		failed(w, message)
		return
	}
	item, err := h.store.SaveCallRecord(r.Context(), user, pathID(r), input)
	if err != nil {
		failed(w, "呼叫记录不存在或无权限操作")
		return
	}
	output(w, map[string]any{"code": 0, "msg": "呼叫记录保存成功", "data": item})
}
func (h Handler) updateCallStatus(w http.ResponseWriter, r *http.Request) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	_ = r.ParseForm()
	id, status, duration := optionalID(r.FormValue("id")), integer(r.FormValue("status")), integer(r.FormValue("duration"))
	if id == 0 || status < 0 || status > 3 || duration < 0 {
		failed(w, "呼叫状态或通话时长不正确")
		return
	}
	if h.store.UpdateCallStatus(r.Context(), user, id, status, duration) != nil {
		failed(w, "呼叫记录不存在或无权限操作")
		return
	}
	output(w, map[string]any{"code": 0, "msg": "呼叫状态更新成功"})
}
func (h Handler) deleteContact(w http.ResponseWriter, r *http.Request) {
	h.delete(w, r, h.store.DeleteContact, "联系人删除成功")
}
func (h Handler) deleteFollow(w http.ResponseWriter, r *http.Request) {
	h.delete(w, r, h.store.DeleteFollowRecord, "跟进记录删除成功")
}
func (h Handler) deleteCall(w http.ResponseWriter, r *http.Request) {
	h.delete(w, r, h.store.DeleteCallRecord, "呼叫记录删除成功")
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request, action func(context.Context, int64, int64) error, message string) {
	user, ok := h.user(r)
	if !ok {
		unauthenticated(w)
		return
	}
	if id := pathID(r); id == 0 || action(r.Context(), user, id) != nil {
		failed(w, "记录不存在或无权限操作")
		return
	}
	output(w, map[string]any{"code": 0, "msg": message})
}

func contactInput(r *http.Request) (ContactInput, string) {
	_ = r.ParseForm()
	input := ContactInput{CustomerID: optionalID(r.FormValue("customer_id")), ContactPerson: strings.TrimSpace(r.FormValue("contact_person")), Phone: strings.TrimSpace(r.FormValue("phone")), Position: strings.TrimSpace(r.FormValue("position")), Email: strings.TrimSpace(r.FormValue("email")), IsPrimary: boolForm(r.FormValue("is_primary"))}
	if input.CustomerID == 0 {
		return ContactInput{}, "请选择客户"
	}
	if input.Phone == "" && input.Email == "" {
		return ContactInput{}, "联系人必须填写电话或邮箱"
	}
	if input.Email != "" && !strings.Contains(input.Email, "@") {
		return ContactInput{}, "邮箱格式不正确"
	}
	return input, ""
}
func followInput(r *http.Request, userID int64) (FollowInput, string) {
	_ = r.ParseForm()
	input := FollowInput{CustomerID: optionalID(r.FormValue("customer_id")), FollowType: strings.TrimSpace(r.FormValue("follow_type")), Content: strings.TrimSpace(r.FormValue("content")), FollowUserID: userID}
	if input.CustomerID == 0 {
		return FollowInput{}, "请选择客户"
	}
	if !map[string]bool{"phone": true, "visit": true, "email": true, "meeting": true, "other": true}[input.FollowType] {
		return FollowInput{}, "跟进类型不正确"
	}
	if input.Content == "" {
		return FollowInput{}, "请填写跟进内容"
	}
	if raw := strings.TrimSpace(r.FormValue("next_follow_time")); raw != "" {
		parsed, err := time.ParseInLocation("2006-01-02T15:04", raw, time.Local)
		if err != nil {
			parsed, err = time.ParseInLocation("2006-01-02 15:04:05", raw, time.Local)
		}
		if err != nil {
			return FollowInput{}, "下次跟进时间不正确"
		}
		input.NextFollowTime = &parsed
	}
	return input, ""
}
func callInput(r *http.Request) (CallInput, string) {
	_ = r.ParseForm()
	input := CallInput{CustomerID: optionalID(r.FormValue("customer_id")), Phone: strings.TrimSpace(r.FormValue("phone")), CustomerName: strings.TrimSpace(r.FormValue("customer_name")), FlowID: strings.TrimSpace(r.FormValue("flow_id")), Remark: strings.TrimSpace(r.FormValue("remark")), Status: integer(r.FormValue("status")), Duration: integer(r.FormValue("duration")), CallCount: integer(r.FormValue("call_count"))}
	if input.Phone == "" {
		return CallInput{}, "请填写电话号码"
	}
	if input.Status < 0 || input.Status > 3 {
		return CallInput{}, "呼叫状态不正确"
	}
	if input.Duration < 0 {
		return CallInput{}, "通话时长不能小于零"
	}
	if input.CallCount < 0 {
		return CallInput{}, "拨通次数不能小于零"
	}
	return input, ""
}
func optionalID(raw string) int64 {
	id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	if err != nil || id < 1 {
		return 0
	}
	return id
}
func pathID(r *http.Request) int64 {
	if id := optionalID(r.PathValue("id")); id > 0 {
		return id
	}
	for _, part := range strings.Split(strings.Trim(r.URL.Path, "/"), "/") {
		if id := optionalID(part); id > 0 {
			return id
		}
	}
	return 0
}
func integer(raw string) int   { value, _ := strconv.Atoi(strings.TrimSpace(raw)); return value }
func boolForm(raw string) bool { return raw == "1" || strings.EqualFold(raw, "true") || raw == "on" }
func unauthenticated(w http.ResponseWriter) {
	output(w, map[string]any{"code": 401, "msg": "登录已过期"})
}
func failed(w http.ResponseWriter, message string) {
	output(w, map[string]any{"code": 1, "msg": message})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
