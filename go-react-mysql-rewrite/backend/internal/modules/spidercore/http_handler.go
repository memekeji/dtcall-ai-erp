package spidercore

import (
	"encoding/json"
	"net/http"
	"strconv"
)

type Handler struct {
	store       Store
	currentUser func(*http.Request) (int64, bool)
}
type Option func(*Handler)

func WithCurrentUser(fn func(*http.Request) (int64, bool)) Option {
	return func(h *Handler) { h.currentUser = fn }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /spider/", func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "/#spider", http.StatusTemporaryRedirect)
	})
	mux.HandleFunc("GET /spider/api/tasks/", h.list)
	mux.HandleFunc("POST /spider/api/tasks/", h.create)
	mux.HandleFunc("GET /spider/api/tasks/{id}/", h.detail)
	mux.HandleFunc("POST /spider/api/tasks/{id}/action/", h.action)
	mux.HandleFunc("GET /spider/api/profiles/", h.listProfiles)
	mux.HandleFunc("POST /spider/api/profiles/", h.createProfile)
	mux.HandleFunc("GET /spider/api/documents/", h.listDocuments)
	mux.HandleFunc("POST /spider/api/documents/", h.createDocument)
	mux.HandleFunc("POST /spider/api/resolve/", h.resolve)
	mux.HandleFunc("GET /spider/api/reviews/", h.listReviews)
	mux.HandleFunc("POST /spider/api/reviews/{id}/action/", h.reviewAction)
	mux.HandleFunc("GET /spider/api/public-records/", h.listPublicRecords)
	mux.HandleFunc("POST /spider/api/public-records/", h.createPublicRecord)
}
func (h Handler) listPublicRecords(w http.ResponseWriter, r *http.Request) {
	profileID, _ := strconv.ParseInt(r.URL.Query().Get("profile_id"), 10, 64)
	values, err := h.store.ListPublicRecords(r.Context(), profileID)
	if err != nil {
		reply(w, 1, "获取公开记录失败", []PublicRecord{})
		return
	}
	reply(w, 0, "", values)
}
func (h Handler) createPublicRecord(w http.ResponseWriter, r *http.Request) {
	var input PublicRecordInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || ValidPublicRecordInput(input) != nil {
		reply(w, 1, "公开记录参数无效", nil)
		return
	}
	value, err := h.store.CreatePublicRecord(r.Context(), input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "公开记录已保存", value)
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		reply(w, 1, "获取采集任务失败", []Task{})
		return
	}
	reply(w, 0, "", items)
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	if !ok {
		reply(w, 1, "任务参数错误", nil)
		return
	}
	item, err := h.store.Get(r.Context(), id)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "", item)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var input TaskInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || ValidTaskInput(input) != nil {
		reply(w, 1, "采集任务参数无效", nil)
		return
	}
	item, err := h.store.Create(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "采集任务已创建", item)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	var body struct {
		Action string `json:"action"`
	}
	if !ok || json.NewDecoder(r.Body).Decode(&body) != nil || body.Action == "" {
		reply(w, 1, "任务操作参数无效", nil)
		return
	}
	item, err := h.store.Action(r.Context(), id, body.Action, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "采集任务状态已更新", item)
}
func (h Handler) listProfiles(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListProfiles(r.Context())
	if err != nil {
		reply(w, 1, "获取企业档案失败", []EnterpriseProfile{})
		return
	}
	reply(w, 0, "", items)
}
func (h Handler) createProfile(w http.ResponseWriter, r *http.Request) {
	var input EnterpriseProfileInput
	if json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "企业档案参数无效", nil)
		return
	}
	item, err := h.store.CreateProfile(r.Context(), input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "企业档案已创建", item)
}
func (h Handler) listDocuments(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListDocuments(r.Context())
	if err != nil {
		reply(w, 1, "获取来源文档失败", []SourceDocument{})
		return
	}
	reply(w, 0, "", items)
}
func (h Handler) createDocument(w http.ResponseWriter, r *http.Request) {
	var input SourceDocumentInput
	if json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "来源文档参数无效", nil)
		return
	}
	item, err := h.store.CreateDocument(r.Context(), input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "来源文档已记录", item)
}
func (h Handler) resolve(w http.ResponseWriter, r *http.Request) {
	var input ResolutionInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || input.Name == "" {
		reply(w, 1, "企业身份参数无效", nil)
		return
	}
	item, err := h.store.Resolve(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "企业身份解析完成", item)
}
func (h Handler) listReviews(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListReviews(r.Context())
	if err != nil {
		reply(w, 1, "获取身份复核失败", []ResolutionReview{})
		return
	}
	reply(w, 0, "", items)
}
func (h Handler) reviewAction(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	var input ReviewActionInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "复核操作参数无效", nil)
		return
	}
	item, err := h.store.ReviewAction(r.Context(), id, input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "身份复核已处理", item)
}
func (h Handler) actor(r *http.Request) int64 {
	if h.currentUser == nil {
		return 0
	}
	id, ok := h.currentUser(r)
	if !ok {
		return 0
	}
	return id
}
func pathID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func reply(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
