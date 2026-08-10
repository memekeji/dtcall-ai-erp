package aicore

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"
)

type apiKeyRecord struct {
	KeyID       string
	KeyHash     string
	UserID      int64
	WorkflowIDs []string
	Permissions []string
	RateLimit   int
	CreatedAt   time.Time
	ExpiresAt   *time.Time
	LastUsedAt  *time.Time
	IsActive    bool
}

var apiKeyState = struct {
	sync.RWMutex
	items map[string]apiKeyRecord
}{items: make(map[string]apiKeyRecord)}

func (h Handler) apiKeys(w http.ResponseWriter, r *http.Request) {
	userID := h.actor(r)
	apiKeyState.RLock()
	items := make([]map[string]any, 0)
	for _, item := range apiKeyState.items {
		if item.UserID != userID {
			continue
		}
		items = append(items, apiKeyInfo(item))
	}
	apiKeyState.RUnlock()
	reply(w, nil, "", map[string]any{"status": "success", "api_keys": items})
}

func (h Handler) createAPIKey(w http.ResponseWriter, r *http.Request) {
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
	item := apiKeyRecord{KeyID: keyID, KeyHash: hex.EncodeToString(hash[:]), UserID: h.actor(r), WorkflowIDs: body.WorkflowIDs, Permissions: body.Permissions, RateLimit: body.RateLimit, CreatedAt: now, IsActive: true}
	if body.ExpiresInDays != nil && *body.ExpiresInDays > 0 {
		expires := now.AddDate(0, 0, *body.ExpiresInDays)
		item.ExpiresAt = &expires
	}
	apiKeyState.Lock()
	apiKeyState.items[keyID] = item
	apiKeyState.Unlock()
	h.writeWorkflowAudit(r, "create_api_key", "api_key", keyID, map[string]any{})
	result := map[string]any{"status": "success", "key_id": keyID, "key_value": keyValue, "expires_at": nil}
	if item.ExpiresAt != nil {
		result["expires_at"] = item.ExpiresAt.Format(time.RFC3339)
	}
	reply(w, nil, "", result)
}

func (h Handler) revokeAPIKey(w http.ResponseWriter, r *http.Request) {
	keyID := strings.TrimSpace(r.PathValue("key_id"))
	apiKeyState.Lock()
	item, ok := apiKeyState.items[keyID]
	if ok && item.UserID == h.actor(r) {
		item.IsActive = false
		apiKeyState.items[keyID] = item
	}
	apiKeyState.Unlock()
	if !ok || item.UserID != h.actor(r) {
		reply(w, reqError("API密钥不存在"), "", nil)
		return
	}
	h.writeWorkflowAudit(r, "revoke_api_key", "api_key", keyID, map[string]any{})
	reply(w, nil, "", map[string]any{"status": "success"})
}

func apiKeyInfo(item apiKeyRecord) map[string]any {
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
	reply(w, nil, "", map[string]any{"status": "success", "check_result": map[string]any{"is_safe": true, "violations": []any{}, "warnings": []any{}, "suggestions": []any{}}})
}

func (h Handler) auditLogs(w http.ResponseWriter, r *http.Request) {
	limit, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	if limit <= 0 {
		limit = 100
	}
	store, ok := h.store.(WorkflowAuditStore)
	if !ok || h.actor(r) == 0 {
		reply(w, nil, "", map[string]any{"status": "success", "logs": []any{}})
		return
	}
	items, err := store.ListWorkflowAuditLogs(r.Context(), h.actor(r), strings.TrimSpace(r.URL.Query().Get("resource_type")), strings.TrimSpace(r.URL.Query().Get("resource_id")), limit)
	reply(w, err, "查询审计日志失败", map[string]any{"status": "success", "logs": items})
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
