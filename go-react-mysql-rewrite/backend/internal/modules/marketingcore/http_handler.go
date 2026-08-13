package marketingcore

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
	mux.HandleFunc("GET /marketing/", func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "/#marketing", http.StatusTemporaryRedirect)
	})
	for _, path := range []string{
		"GET /customer/crm/workbench/",
		"GET /customer/crm/dashboard/",
		"GET /customer/crm/forecast/",
	} {
		mux.HandleFunc(path, redirectTo("/#crm-commercial"))
	}
	for _, path := range []string{
		"GET /customer/crm/customer-success/",
		"GET /customer/crm/campaigns/",
	} {
		mux.HandleFunc(path, redirectTo("/#marketing"))
	}
	mux.HandleFunc("POST /customer/crm/campaigns/create/{$}", h.legacyCreateCampaign)
	mux.HandleFunc("POST /customer/crm/campaigns/{id}/audience/", h.legacyBuildAudience)
	mux.HandleFunc("POST /customer/crm/campaigns/{id}/queue/", h.legacyQueueDelivery)
	mux.HandleFunc("GET /marketing/api/dashboard/", h.dashboard)
	mux.HandleFunc("GET /marketing/api/credentials/", h.credentials)
	mux.HandleFunc("POST /marketing/api/credentials/", h.createCredential)
	mux.HandleFunc("POST /marketing/api/credentials/{id}/validate/", h.validateCredential)
	mux.HandleFunc("POST /marketing/api/credentials/{id}/test-send/", h.testSend)
	mux.HandleFunc("GET /marketing/api/campaigns/", h.campaigns)
	mux.HandleFunc("POST /marketing/api/campaigns/", h.createCampaign)
	mux.HandleFunc("POST /marketing/api/campaigns/{id}/action/", h.action)
}

func redirectTo(target string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target, http.StatusTemporaryRedirect)
	}
}

// legacyCampaignInput preserves the former single-channel campaign request while
// translating it into a one-step campaign for the managed lifecycle.
type legacyCampaignInput struct {
	Name            string         `json:"name"`
	Channel         string         `json:"channel"`
	ContentTemplate string         `json:"content_template"`
	Objective       string         `json:"objective"`
	AudienceFilter  map[string]any `json:"audience_filter"`
}

func (h Handler) legacyCreateCampaign(w http.ResponseWriter, r *http.Request) {
	actor, ok := h.requireActor(w, r)
	if !ok {
		return
	}
	var legacy legacyCampaignInput
	if json.NewDecoder(r.Body).Decode(&legacy) != nil {
		reply(w, 1, "营销活动创建参数无效", nil)
		return
	}
	input := CampaignInput{
		Name:             strings.TrimSpace(legacy.Name),
		Objective:        strings.TrimSpace(legacy.Objective),
		TargetDefinition: legacy.AudienceFilter,
		Steps: []JourneyStep{{
			Key:          "legacy-" + strings.TrimSpace(legacy.Channel) + "-initial",
			Position:     1,
			Channel:      strings.TrimSpace(legacy.Channel),
			TemplateBody: strings.TrimSpace(legacy.ContentTemplate),
			Active:       true,
		}},
	}
	if !ValidCampaignInput(input) {
		reply(w, 1, "营销活动创建参数无效", nil)
		return
	}
	campaign, err := h.store.CreateCampaign(r.Context(), input, actor)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	w.WriteHeader(http.StatusCreated)
	legacyReply(w, 0, "营销活动已创建", map[string]any{"id": campaign.ID, "name": campaign.Name})
}

func (h Handler) legacyBuildAudience(w http.ResponseWriter, r *http.Request) {
	h.legacyAction(w, r, "validate", "受众已构建", func(c Campaign) map[string]any {
		return map[string]any{"member_count": c.AudienceCount, "suppressed_count": c.Metrics.Suppressed}
	})
}

func (h Handler) legacyQueueDelivery(w http.ResponseWriter, r *http.Request) {
	h.legacyAction(w, r, "start", "投递已进入队列", func(c Campaign) map[string]any {
		return map[string]any{"queued_count": c.Metrics.Scheduled}
	})
}

func (h Handler) legacyAction(w http.ResponseWriter, r *http.Request, action, message string, data func(Campaign) map[string]any) {
	actor, ok := h.requireActor(w, r)
	if !ok {
		return
	}
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "营销活动不存在", nil)
		return
	}
	campaign, err := h.store.Action(r.Context(), id, action, actor)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	legacyReply(w, 0, message, data(campaign))
}

func legacyReply(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "message": message, "data": data})
}
func (h Handler) dashboard(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.requireActor(w, r); !ok {
		return
	}
	data, err := h.store.Dashboard(r.Context())
	if err != nil {
		reply(w, 1, "获取营销工作台失败", nil)
		return
	}
	reply(w, 0, "", data)
}
func (h Handler) credentials(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.requireActor(w, r); !ok {
		return
	}
	data, err := h.store.ListCredentials(r.Context())
	if err != nil {
		reply(w, 1, "获取渠道凭证失败", []Credential{})
		return
	}
	reply(w, 0, "", data)
}
func (h Handler) createCredential(w http.ResponseWriter, r *http.Request) {
	actor, ok := h.requireActor(w, r)
	if !ok {
		return
	}
	var input CredentialInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidCredentialInput(input) {
		reply(w, 1, "渠道配置无效", nil)
		return
	}
	data, err := h.store.CreateCredential(r.Context(), input, actor)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "渠道配置已加密保存", data)
}
func (h Handler) validateCredential(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.requireActor(w, r); !ok {
		return
	}
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "渠道配置不存在", nil)
		return
	}
	data, err := h.store.ValidateCredential(r.Context(), id)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "渠道验证完成", data)
}
func (h Handler) testSend(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.requireActor(w, r); !ok {
		return
	}
	id, ok := idFrom(r)
	var input TestSendInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || strings.TrimSpace(input.Recipient) == "" {
		reply(w, 1, "测试发送参数无效", nil)
		return
	}
	data, messageID, err := h.store.TestSend(r.Context(), id, input)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "真实测试发送已被服务商接受", map[string]any{"credential": data, "provider_message_id": messageID})
}
func (h Handler) campaigns(w http.ResponseWriter, r *http.Request) {
	if _, ok := h.requireActor(w, r); !ok {
		return
	}
	data, err := h.store.ListCampaigns(r.Context())
	if err != nil {
		reply(w, 1, "获取营销活动失败", []Campaign{})
		return
	}
	reply(w, 0, "", data)
}
func (h Handler) createCampaign(w http.ResponseWriter, r *http.Request) {
	actor, ok := h.requireActor(w, r)
	if !ok {
		return
	}
	var input CampaignInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidCampaignInput(input) {
		reply(w, 1, "活动配置无效", nil)
		return
	}
	data, err := h.store.CreateCampaign(r.Context(), input, actor)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "活动已创建", data)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	actor, authorized := h.requireActor(w, r)
	if !authorized {
		return
	}
	id, ok := idFrom(r)
	var body struct {
		Action string `json:"action"`
	}
	if !ok || json.NewDecoder(r.Body).Decode(&body) != nil {
		reply(w, 1, "活动操作无效", nil)
		return
	}
	data, err := h.store.Action(r.Context(), id, strings.TrimSpace(body.Action), actor)
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "活动状态已更新", data)
}
func (h Handler) actor(r *http.Request) int64 {
	if h.currentUser == nil {
		return 0
	}
	id, ok := h.currentUser(r)
	if !ok || id < 1 {
		return 0
	}
	return id
}

func (h Handler) requireActor(w http.ResponseWriter, r *http.Request) (int64, bool) {
	actor := h.actor(r)
	if actor > 0 {
		return actor, true
	}
	w.WriteHeader(http.StatusUnauthorized)
	reply(w, 401, "登录已过期", nil)
	return 0, false
}
func idFrom(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func reply(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
