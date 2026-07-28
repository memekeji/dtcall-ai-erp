package workreport

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) Register(m *http.ServeMux) {
	h.handle(m, "GET /personal/report/", "personal.view_workreport", h.list)
	h.handle(m, "GET /personal/report/{id}/view/", "personal.view_workreport", h.detail)
	m.HandleFunc("POST /personal/report/", h.route)
}
func (h Handler) handle(m *http.ServeMux, p, perm string, n http.HandlerFunc) {
	var x http.Handler = n
	if h.authorizer != nil {
		x = h.authorizer.Require(perm, x)
	}
	m.Handle(p, x)
}
func (h Handler) user(r *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(r)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	if !ok {
		out(w, map[string]any{"code": 401})
		return
	}
	items, count, e := h.store.List(r.Context(), u, Filter{Search: strings.TrimSpace(r.URL.Query().Get("search")), ReportType: r.URL.Query().Get("report_type")})
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "工作汇报加载失败", "data": []Report{}})
		return
	}
	out(w, map[string]any{"code": 0, "count": count, "data": items})
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, e := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if !ok || e != nil {
		out(w, map[string]any{"code": 1, "msg": "工作汇报不存在"})
		return
	}
	item, e := h.store.Detail(r.Context(), u, id)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "工作汇报不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "data": item})
}
func (h Handler) route(w http.ResponseWriter, r *http.Request) {
	p := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/report/"), "/"), "/")
	var n http.HandlerFunc
	perm := ""
	if len(p) == 1 && p[0] == "add" {
		n, perm = h.create, "personal.add_workreport"
	}
	if len(p) == 2 && p[1] == "edit" {
		n, perm = h.update, "personal.change_workreport"
	}
	if len(p) == 2 && p[1] == "delete" {
		n, perm = h.delete, "personal.delete_workreport"
	}
	if n == nil {
		out(w, map[string]any{"code": 1, "msg": "工作汇报不存在"})
		return
	}
	var x http.Handler = n
	if h.authorizer != nil {
		x = h.authorizer.Require(perm, x)
	}
	x.ServeHTTP(w, r)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	i, msg := parse(r)
	if !ok {
		out(w, map[string]any{"code": 401})
		return
	}
	if msg != "" {
		out(w, map[string]any{"code": 1, "msg": msg})
		return
	}
	item, e := h.store.Create(r.Context(), u, i)
	if e != nil {
		out(w, map[string]any{"code": 1, "msg": "保存失败"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "工作汇报保存成功！", "data": map[string]any{"id": item.ID}})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, idOK := reportID(r)
	i, msg := parse(r)
	if !ok || !idOK || msg != "" {
		out(w, map[string]any{"code": 1, "msg": "工作汇报参数错误"})
		return
	}
	if h.store.Update(r.Context(), u, id, i) != nil {
		out(w, map[string]any{"code": 1, "msg": "工作汇报不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "工作汇报保存成功！"})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	u, ok := h.user(r)
	id, idOK := reportID(r)
	if !ok || !idOK || h.store.Delete(r.Context(), u, id) != nil {
		out(w, map[string]any{"code": 1, "msg": "工作汇报不存在"})
		return
	}
	out(w, map[string]any{"code": 0, "msg": "工作汇报删除成功！"})
}
func parse(r *http.Request) (Input, string) {
	_ = r.ParseForm()
	ids := []int64{}
	for _, raw := range r.Form["recipient_users"] {
		id, e := strconv.ParseInt(raw, 10, 64)
		if e == nil && id > 0 {
			ids = append(ids, id)
		}
	}
	i := Input{Title: strings.TrimSpace(r.FormValue("title")), ReportType: r.FormValue("report_type"), ReportDate: r.FormValue("report_date"), Summary: strings.TrimSpace(r.FormValue("summary")), CompletedWork: strings.TrimSpace(r.FormValue("completed_work")), NextWork: strings.TrimSpace(r.FormValue("next_work")), Problems: strings.TrimSpace(r.FormValue("problems")), Suggestions: strings.TrimSpace(r.FormValue("suggestions")), Submitted: r.FormValue("submit") != "", RecipientIDs: ids}
	_, dateErr := time.Parse("2006-01-02", i.ReportDate)
	allowed := map[string]bool{"daily": true, "weekly": true, "monthly": true, "project": true, "special": true}
	if i.Title == "" || i.Summary == "" || i.CompletedWork == "" || i.NextWork == "" || dateErr != nil || !allowed[i.ReportType] {
		return Input{}, "工作汇报参数错误"
	}
	return i, ""
}
func reportID(r *http.Request) (int64, bool) {
	p := strings.Split(strings.Trim(strings.TrimPrefix(r.URL.Path, "/personal/report/"), "/"), "/")
	if len(p) != 2 {
		return 0, false
	}
	id, e := strconv.ParseInt(p[0], 10, 64)
	return id, e == nil && id > 0
}
func out(w http.ResponseWriter, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(v)
}
