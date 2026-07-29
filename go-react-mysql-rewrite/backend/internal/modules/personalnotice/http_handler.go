package personalnotice

import (
	"encoding/json"
	"net/http"
	"strings"
)

func (h Handler) Register(mux *http.ServeMux) {
	h.handle(mux, "GET /personal/notice/", h.notice)
	h.handle(mux, "GET /personal/news/", h.news)
}

func (h Handler) handle(mux *http.ServeMux, pattern string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require("personal.view_notice", wrapped)
	}
	mux.Handle(pattern, wrapped)
}

func (h Handler) signedIn(request *http.Request) bool {
	if h.currentUser == nil {
		return false
	}
	_, ok := h.currentUser(request)
	return ok
}

func (h Handler) notice(writer http.ResponseWriter, request *http.Request) {
	h.list(writer, request, request.URL.Query().Get("notice_type"))
}

func (h Handler) news(writer http.ResponseWriter, request *http.Request) {
	h.list(writer, request, "company")
}

func (h Handler) list(writer http.ResponseWriter, request *http.Request, noticeType string) {
	if !h.signedIn(request) {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	filter := Filter{Search: strings.TrimSpace(request.URL.Query().Get("search")), NoticeType: noticeType, PublishedOnly: true}
	items, count, err := h.store.List(request.Context(), filter)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "公告数据加载失败", "count": 0, "data": []Notice{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 0, "msg": "success", "count": count, "data": items})
}

func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}
