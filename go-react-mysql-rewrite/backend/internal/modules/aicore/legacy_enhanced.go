package aicore

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"net/http"
	"strconv"
	"strings"
	"time"
)

func (h Handler) apiKeys(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.apiKeyManagementActor(w, r)
	if !ok {
		return
	}
	store, ok := h.store.(APIKeyStore)
	if !ok {
		reply(w, reqError("API密钥存储不可用"), "", nil)
		return
	}
	keys, err := store.ListAPIKeys(r.Context(), userID)
	if err != nil {
		reply(w, err, "获取API密钥列表失败", nil)
		return
	}
	items := make([]map[string]any, 0, len(keys))
	for _, item := range keys {
		items = append(items, apiKeyInfo(item))
	}
	reply(w, nil, "", map[string]any{"status": "success", "api_keys": items})
}

func (h Handler) createAPIKey(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.apiKeyManagementActor(w, r)
	if !ok {
		return
	}
	var body struct {
		WorkflowIDs   []string `json:"workflow_ids"`
		Permissions   []string `json:"permissions"`
		RateLimit     int      `json:"rate_limit"`
		ExpiresInDays *int     `json:"expires_in_days"`
	}
	if !decode(w, r, &body) {
		reply(w, reqError("请求参数错误"), "", nil)
		return
	}
	if body.RateLimit <= 0 {
		body.RateLimit = 100
	}
	rawID, rawValue := make([]byte, 8), make([]byte, 24)
	if _, err := rand.Read(rawID); err != nil {
		reply(w, err, "创建API密钥失败", nil)
		return
	}
	if _, err := rand.Read(rawValue); err != nil {
		reply(w, err, "创建API密钥失败", nil)
		return
	}
	keyID, keyValue := hex.EncodeToString(rawID), "dk_"+hex.EncodeToString(rawValue)
	hash := sha256.Sum256([]byte(keyValue))
	now := time.Now()
	item := APIKey{KeyID: keyID, KeyHash: hex.EncodeToString(hash[:]), UserID: userID, WorkflowIDs: body.WorkflowIDs, Permissions: body.Permissions, RateLimit: body.RateLimit, CreatedAt: now, IsActive: true}
	if body.ExpiresInDays != nil && *body.ExpiresInDays > 0 {
		expires := now.AddDate(0, 0, *body.ExpiresInDays)
		item.ExpiresAt = &expires
	}
	store, ok := h.store.(APIKeyStore)
	if !ok {
		reply(w, reqError("API密钥存储不可用"), "", nil)
		return
	}
	if _, err := store.CreateAPIKey(r.Context(), item); err != nil {
		reply(w, err, "创建API密钥失败", nil)
		return
	}
	h.writeWorkflowAudit(r, "create_api_key", "api_key", keyID, map[string]any{})
	result := map[string]any{"status": "success", "key_id": keyID, "key_value": keyValue, "expires_at": nil}
	if item.ExpiresAt != nil {
		result["expires_at"] = item.ExpiresAt.Format(time.RFC3339)
	}
	reply(w, nil, "", result)
}

func (h Handler) revokeAPIKey(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.apiKeyManagementActor(w, r)
	if !ok {
		return
	}
	keyID := strings.TrimSpace(r.PathValue("key_id"))
	if keyID == "" {
		reply(w, reqError("API密钥不存在"), "", nil)
		return
	}
	store, ok := h.store.(APIKeyStore)
	if !ok {
		reply(w, reqError("API密钥存储不可用"), "", nil)
		return
	}
	if err := store.RevokeAPIKey(r.Context(), keyID, userID); err != nil {
		reply(w, err, "撤销API密钥失败", nil)
		return
	}
	h.writeWorkflowAudit(r, "revoke_api_key", "api_key", keyID, map[string]any{})
	reply(w, nil, "", map[string]any{"status": "success"})
}

func (h Handler) apiKeyManagementActor(w http.ResponseWriter, r *http.Request) (int64, bool) {
	actor := h.actor(r)
	if actor < 1 {
		apiKeyAuthError(w, http.StatusUnauthorized, "登录已过期")
		return 0, false
	}
	return actor, true
}

func apiKeyInfo(item APIKey) map[string]any {
	result := map[string]any{"key_id": item.KeyID, "user_id": item.UserID, "workflow_ids": item.WorkflowIDs, "permissions": item.Permissions, "rate_limit": item.RateLimit, "created_at": item.CreatedAt.Format(time.RFC3339), "expires_at": nil, "last_used_at": nil, "is_active": item.IsActive}
	if item.ExpiresAt != nil {
		result["expires_at"] = item.ExpiresAt.Format(time.RFC3339)
	}
	if item.LastUsedAt != nil {
		result["last_used_at"] = item.LastUsedAt.Format(time.RFC3339)
	}
	return result
}

func (h Handler) contentSecurity(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Content string `json:"content"`
	}
	if !decode(w, r, &body) {
		reply(w, reqError("请求参数错误"), "", nil)
		return
	}
	rules, err := h.store.ListComplianceRules(r.Context())
	if err != nil {
		reply(w, err, "内容安全检查失败", nil)
		return
	}
	result := Recognize(body.Content, nil, nil, rules)
	violations := make([]ComplianceMatch, 0)
	warnings := make([]ComplianceMatch, 0)
	for _, match := range result.Compliance {
		if strings.EqualFold(match.Action, "block") {
			violations = append(violations, match)
		} else {
			warnings = append(warnings, match)
		}
	}
	reply(w, nil, "", map[string]any{"status": "success", "check_result": map[string]any{"is_safe": len(violations) == 0, "violations": violations, "warnings": warnings, "suggestions": []any{}}})
}

func (h Handler) auditLogs(w http.ResponseWriter, r *http.Request) {
	limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	if limit <= 0 || limit > 500 {
		limit = 100
	}
	actor := h.actor(r)
	if actor < 1 {
		apiKeyAuthError(w, http.StatusUnauthorized, "登录已过期")
		return
	}
	startTime, err := parseAuditLogTime(r.URL.Query().Get("start_time"))
	if err != nil {
		apiKeyAuthError(w, http.StatusBadRequest, "start_time必须是ISO 8601时间")
		return
	}
	endTime, err := parseAuditLogTime(r.URL.Query().Get("end_time"))
	if err != nil {
		apiKeyAuthError(w, http.StatusBadRequest, "end_time必须是ISO 8601时间")
		return
	}
	userID := actor
	if h.auditLogAdmin != nil && h.auditLogAdmin(r) {
		userID = 0
	}
	query := WorkflowAuditLogQuery{
		UserID:       userID,
		ResourceType: strings.TrimSpace(r.URL.Query().Get("resource_type")),
		ResourceID:   strings.TrimSpace(r.URL.Query().Get("resource_id")),
		StartTime:    startTime,
		EndTime:      endTime,
		Limit:        limit,
	}
	store, ok := h.store.(WorkflowAuditQueryStore)
	if !ok {
		reply(w, reqError("审计日志存储不可用"), "", nil)
		return
	}
	items, err := store.QueryWorkflowAuditLogs(r.Context(), query)
	reply(w, err, "查询审计日志失败", map[string]any{"status": "success", "logs": items})
}

func parseAuditLogTime(value string) (*time.Time, error) {
	value = strings.TrimSpace(value)
	if value == "" {
		return nil, nil
	}
	parsed, err := time.Parse(time.RFC3339, value)
	if err == nil {
		return &parsed, nil
	}
	parsed, err = time.ParseInLocation("2006-01-02T15:04:05", value, time.Local)
	if err != nil {
		return nil, err
	}
	return &parsed, nil
}

func (h Handler) modelList(w http.ResponseWriter, r *http.Request) {
	configs, err := h.store.ListModelConfigs(r.Context())
	if err != nil {
		reply(w, err, "获取模型列表失败", nil)
		return
	}
	models := make([]map[string]any, 0)
	for _, config := range configs {
		if !config.IsActive {
			continue
		}
		for _, name := range config.ModelNames {
			models = append(models, map[string]any{"id": config.ID, "name": config.Name, "model_name": name, "api_base": config.APIBase, "is_default": config.IsDefault})
		}
	}
	reply(w, nil, "", map[string]any{"status": "success", "models": models})
}
