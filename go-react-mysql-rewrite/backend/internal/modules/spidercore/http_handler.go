package spidercore

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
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
	mux.HandleFunc("GET /spider/api/dossier-records/", h.listDossierRecords)
	mux.HandleFunc("POST /spider/api/dossier-records/", h.createDossierRecord)
	mux.HandleFunc("PATCH /spider/api/dossier-records/{section}/{id}/", h.updateDossierRecord)
	mux.HandleFunc("DELETE /spider/api/dossier-records/{section}/{id}/", h.deleteDossierRecord)
	mux.HandleFunc("GET /spider/api/extended-dossier-records/", h.listExtendedAssetRecords)
	mux.HandleFunc("POST /spider/api/extended-dossier-records/", h.createExtendedAssetRecord)
	mux.HandleFunc("PATCH /spider/api/extended-dossier-records/{kind}/{id}/", h.updateExtendedAssetRecord)
	mux.HandleFunc("DELETE /spider/api/extended-dossier-records/{kind}/{id}/", h.deleteExtendedAssetRecord)
	mux.HandleFunc("GET /spider/dossier/customer/{customer_id}/", h.dossier)
	// Django-compatible acquisition routes are retained for old integrations.
	mux.HandleFunc("GET /spider/{rest...}", h.legacyGet)
	mux.HandleFunc("POST /spider/{rest...}", h.legacyPost)
}

func (h Handler) legacyGet(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	switch {
	case len(parts) == 1 && parts[0] == "":
		http.Redirect(w, r, "/#spider", http.StatusTemporaryRedirect)
	case len(parts) == 1 && parts[0] == "data":
		h.legacyList(w, r)
	case len(parts) == 1 && parts[0] == "create":
		h.legacyPage(w, r)
	case len(parts) == 1:
		r.SetPathValue("id", parts[0])
		h.detail(w, r)
	case len(parts) == 2 && parts[1] == "status":
		r.SetPathValue("id", parts[0])
		h.detail(w, r)
	default:
		http.NotFound(w, r)
	}
}

func (h Handler) dossier(w http.ResponseWriter, r *http.Request) {
	customerID, err := strconv.ParseInt(r.PathValue("customer_id"), 10, 64)
	if err != nil || customerID < 1 {
		replyStatus(w, http.StatusBadRequest, 1, "客户参数无效", nil)
		return
	}
	section := strings.TrimSpace(r.URL.Query().Get("section"))
	if section != "" && !dossierSection(section) {
		replyStatus(w, http.StatusBadRequest, 1, "未知的档案分组", nil)
		return
	}
	page, pageErr := strconv.Atoi(r.URL.Query().Get("page"))
	limit, limitErr := strconv.Atoi(r.URL.Query().Get("limit"))
	if r.URL.Query().Get("page") == "" {
		page = 1
	}
	if r.URL.Query().Get("limit") == "" {
		limit = 20
	}
	if pageErr != nil || limitErr != nil || page < 1 || limit < 1 || limit > 100 {
		replyStatus(w, http.StatusBadRequest, 1, "分页参数无效", nil)
		return
	}
	store, ok := h.store.(DossierStore)
	if !ok {
		replyStatus(w, http.StatusNotImplemented, 1, "企业档案功能不可用", nil)
		return
	}
	profile, records, err := store.DossierByCustomer(r.Context(), customerID)
	if err != nil {
		replyStatus(w, http.StatusNotFound, 1, "企业档案尚未建立", nil)
		return
	}
	reply(w, 0, "", dossierData(profile, records, section, page, limit))
}

func (h Handler) legacyPost(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	switch {
	case len(parts) == 1 && parts[0] == "create":
		h.legacyCreate(w, r)
	case len(parts) == 1 && parts[0] == "preview":
		h.legacyPreview(w, r)
	case len(parts) == 2 && parts[1] == "cancel":
		r.SetPathValue("id", parts[0])
		h.legacyCancel(w, r)
	case len(parts) == 2 && parts[1] == "retry":
		r.SetPathValue("id", parts[0])
		h.legacyRetry(w, r)
	default:
		http.NotFound(w, r)
	}
}

func (h Handler) legacyPage(w http.ResponseWriter, r *http.Request) {
	http.Redirect(w, r, "/#spider", http.StatusTemporaryRedirect)
}

func (h Handler) legacyList(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context())
	if err != nil {
		reply(w, 1, "获取采集任务失败", []Task{})
		return
	}
	search := strings.ToLower(strings.TrimSpace(r.URL.Query().Get("search")))
	filtered := make([]Task, 0, len(items))
	for _, item := range items {
		if search == "" || strings.Contains(strings.ToLower(item.Name), search) {
			filtered = append(filtered, item)
		}
	}
	page, limit := legacyPageValues(r)
	start := (page - 1) * limit
	if start > len(filtered) {
		start = len(filtered)
	}
	end := start + limit
	if end > len(filtered) {
		end = len(filtered)
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": 0, "msg": "", "count": len(filtered), "data": filtered[start:end]})
}

func legacyPageValues(r *http.Request) (int, int) {
	page, _ := strconv.Atoi(r.URL.Query().Get("page"))
	limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	if page < 1 {
		page = 1
	}
	if limit < 1 {
		limit = 20
	}
	if limit > 100 {
		limit = 100
	}
	return page, limit
}

func (h Handler) legacyCreate(w http.ResponseWriter, r *http.Request) {
	input, err := decodeLegacyTaskInput(r)
	if err != nil {
		replyStatus(w, http.StatusBadRequest, 1, "目标配置无效", nil)
		return
	}
	item, err := h.store.Create(r.Context(), input, h.actor(r))
	if err == nil {
		item, err = h.store.Action(r.Context(), item.ID, "queue", h.actor(r))
	}
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	replyStatus(w, http.StatusCreated, 0, "采集任务已进入队列", item)
}

func (h Handler) legacyPreview(w http.ResponseWriter, r *http.Request) {
	input, err := decodeLegacyTaskInput(r)
	if err != nil {
		replyStatus(w, http.StatusBadRequest, 1, "目标配置无效", nil)
		return
	}
	// The source parser's normalized target contract is persisted in target_spec.
	if input.TargetSpec == nil {
		input.TargetSpec = map[string]any{}
	}
	input.TargetSpec["version"] = 1
	input.TargetSpec["target_description"] = input.TargetDescription
	reply(w, 0, "目标解析完成", map[string]any{"target_count": input.TargetCount, "spec": input.TargetSpec})
}

func decodeLegacyTaskInput(r *http.Request) (TaskInput, error) {
	if strings.Contains(strings.ToLower(r.Header.Get("Content-Type")), "application/json") {
		var input TaskInput
		if err := json.NewDecoder(r.Body).Decode(&input); err != nil {
			return TaskInput{}, err
		}
		if input.Name == "" {
			input.Name = taskName(input.TargetDescription)
		}
		if input.TargetCount > 1000 {
			return TaskInput{}, strconv.ErrRange
		}
		return input, ValidTaskInput(input)
	}
	if err := r.ParseForm(); err != nil {
		return TaskInput{}, err
	}
	count, err := strconv.ParseInt(r.Form.Get("target_count"), 10, 64)
	input := TaskInput{TargetDescription: strings.TrimSpace(r.Form.Get("target_description")), TargetCount: count}
	input.Name = taskName(input.TargetDescription)
	if err != nil || input.TargetCount > 1000 {
		return TaskInput{}, strconv.ErrRange
	}
	return input, ValidTaskInput(input)
}

func taskName(target string) string {
	name := strings.Join(strings.Fields(strings.TrimSpace(target)), " ")
	runes := []rune(name)
	if len(runes) > 80 {
		return string(runes[:80])
	}
	return name
}

func (h Handler) legacyCancel(w http.ResponseWriter, r *http.Request) {
	h.legacyAction(w, r, "cancel", "任务已取消")
}
func (h Handler) legacyRetry(w http.ResponseWriter, r *http.Request) {
	h.legacyAction(w, r, "retry", "任务已重新进入队列")
}
func (h Handler) legacyAction(w http.ResponseWriter, r *http.Request, action, message string) {
	id, ok := pathID(r)
	if !ok {
		replyStatus(w, http.StatusBadRequest, 1, "任务参数错误", nil)
		return
	}
	item, err := h.store.Action(r.Context(), id, action, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, message, item)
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
func (h Handler) listDossierRecords(w http.ResponseWriter, r *http.Request) {
	profileID, err := strconv.ParseInt(r.URL.Query().Get("profile_id"), 10, 64)
	section := strings.TrimSpace(r.URL.Query().Get("section"))
	if err != nil || profileID < 1 || (section != "" && (!dossierSection(section) || section == "evidence")) {
		reply(w, 1, "企业档案明细参数无效", nil)
		return
	}
	values, err := h.store.ListDossierRecords(r.Context(), profileID, section)
	if err != nil {
		reply(w, 1, "获取企业档案明细失败", nil)
		return
	}
	reply(w, 0, "", values)
}
func (h Handler) createDossierRecord(w http.ResponseWriter, r *http.Request) {
	var input DossierRecordInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || ValidDossierRecordInput(input) != nil {
		reply(w, 1, "企业档案明细参数无效", nil)
		return
	}
	value, err := h.store.CreateDossierRecord(r.Context(), input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	replyStatus(w, http.StatusCreated, 0, "企业档案明细已保存", value)
}
func (h Handler) updateDossierRecord(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	section := strings.TrimSpace(r.PathValue("section"))
	var input DossierRecordInput
	if !ok || !dossierSection(section) || section == "evidence" || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "企业档案明细参数无效", nil)
		return
	}
	value, err := h.store.UpdateDossierRecord(r.Context(), section, id, input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "企业档案明细已更新", value)
}
func (h Handler) deleteDossierRecord(w http.ResponseWriter, r *http.Request) {
	id, ok := pathID(r)
	section := strings.TrimSpace(r.PathValue("section"))
	if !ok || !dossierSection(section) || section == "evidence" {
		reply(w, 1, "企业档案明细参数无效", nil)
		return
	}
	if err := h.store.DeleteDossierRecord(r.Context(), section, id); err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "企业档案明细已删除", map[string]any{"id": id, "section": section})
}
func (h Handler) listExtendedAssetRecords(w http.ResponseWriter, r *http.Request) {
	profileID, err := strconv.ParseInt(r.URL.Query().Get("profile_id"), 10, 64)
	kind := strings.TrimSpace(r.URL.Query().Get("kind"))
	store, ok := h.store.(ExtendedAssetStore)
	if err != nil || profileID < 1 || (kind != "" && !validExtendedAssetKind(kind)) {
		replyStatus(w, http.StatusBadRequest, 1, "企业扩展档案参数无效", nil)
		return
	}
	if !ok {
		replyStatus(w, http.StatusNotImplemented, 1, "企业扩展档案功能不可用", nil)
		return
	}
	values, err := store.ListExtendedAssetRecords(r.Context(), profileID, kind)
	if err != nil {
		reply(w, 1, "获取企业扩展档案失败", nil)
		return
	}
	reply(w, 0, "", values)
}
func (h Handler) createExtendedAssetRecord(w http.ResponseWriter, r *http.Request) {
	store, ok := h.store.(ExtendedAssetStore)
	var input ExtendedAssetRecordInput
	if !ok {
		replyStatus(w, http.StatusNotImplemented, 1, "企业扩展档案功能不可用", nil)
		return
	}
	if json.NewDecoder(r.Body).Decode(&input) != nil || ValidExtendedAssetRecordInput(input) != nil {
		replyStatus(w, http.StatusBadRequest, 1, "企业扩展档案参数无效", nil)
		return
	}
	value, err := store.CreateExtendedAssetRecord(r.Context(), input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	replyStatus(w, http.StatusCreated, 0, "企业扩展档案已保存", value)
}
func (h Handler) updateExtendedAssetRecord(w http.ResponseWriter, r *http.Request) {
	store, ok := h.store.(ExtendedAssetStore)
	id, validID := pathID(r)
	kind := strings.TrimSpace(r.PathValue("kind"))
	var input ExtendedAssetRecordInput
	if !ok {
		replyStatus(w, http.StatusNotImplemented, 1, "企业扩展档案功能不可用", nil)
		return
	}
	if !validID || !validExtendedAssetKind(kind) || json.NewDecoder(r.Body).Decode(&input) != nil {
		replyStatus(w, http.StatusBadRequest, 1, "企业扩展档案参数无效", nil)
		return
	}
	value, err := store.UpdateExtendedAssetRecord(r.Context(), kind, id, input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "企业扩展档案已更新", value)
}
func (h Handler) deleteExtendedAssetRecord(w http.ResponseWriter, r *http.Request) {
	store, ok := h.store.(ExtendedAssetStore)
	id, validID := pathID(r)
	kind := strings.TrimSpace(r.PathValue("kind"))
	if !ok {
		replyStatus(w, http.StatusNotImplemented, 1, "企业扩展档案功能不可用", nil)
		return
	}
	if !validID || !validExtendedAssetKind(kind) {
		replyStatus(w, http.StatusBadRequest, 1, "企业扩展档案参数无效", nil)
		return
	}
	if err := store.DeleteExtendedAssetRecord(r.Context(), kind, id); err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "企业扩展档案已删除", map[string]any{"id": id, "kind": kind})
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
	replyStatus(w, http.StatusOK, code, message, data)
}
func replyStatus(w http.ResponseWriter, status, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
