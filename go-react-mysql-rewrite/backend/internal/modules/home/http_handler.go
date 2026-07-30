package home

import (
	"context"
	"dtcall-rewrite/backend/internal/auth"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"time"
)

type Handler struct {
	store       Store
	sessions    auth.LegacySessionManager
	permissions auth.PermissionCodeRepository
	menuRules   map[string]string
}

func NewHandler(store Store, sessions auth.LegacySessionManager, permissions auth.PermissionCodeRepository, menuRules map[string]string) Handler {
	return Handler{store: store, sessions: sessions, permissions: permissions, menuRules: menuRules}
}

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /home/quick-menus/", h.list)
	mux.HandleFunc("POST /home/quick-menus/pin/", h.pin)
	mux.HandleFunc("POST /home/menu-usage/", h.usage)
}

func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	userID, permissions, ok := h.identity(w, r)
	if !ok {
		return
	}
	items, err := h.store.List(r.Context(), userID)
	if err != nil {
		h.failure(w, http.StatusInternalServerError, "获取快捷菜单失败")
		return
	}
	pinned := make([]map[string]any, 0)
	frequent := make([]map[string]any, 0)
	for _, item := range items {
		if !h.allowed(item, permissions) {
			continue
		}
		if item.Pinned {
			pinned = append(pinned, legacy(item))
			continue
		}
		if len(frequent) < 8 {
			frequent = append(frequent, legacy(item))
		}
	}
	writeJSON(w, http.StatusOK, map[string]any{"success": true, "pinned_menus": pinned, "frequent_menus": frequent})
}

func (h Handler) usage(w http.ResponseWriter, r *http.Request) {
	userID, permissions, ok := h.identity(w, r)
	if !ok {
		return
	}
	menuID, valid := menuIDFromRequest(w, r)
	if !valid {
		return
	}
	menu, ok := h.accessibleMenu(w, r.Context(), menuID, permissions)
	if !ok {
		return
	}
	item, err := h.store.RecordUsage(r.Context(), userID, menu.ID)
	if err != nil {
		h.failure(w, http.StatusInternalServerError, "记录菜单使用失败")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"success": true, "menu": legacy(item)})
}

func (h Handler) pin(w http.ResponseWriter, r *http.Request) {
	userID, permissions, ok := h.identity(w, r)
	if !ok {
		return
	}
	var input struct {
		MenuID   int64 `json:"menu_id"`
		IsPinned bool  `json:"is_pinned"`
	}
	if !decodeJSON(w, r, &input) {
		return
	}
	if input.MenuID <= 0 {
		h.failure(w, http.StatusBadRequest, "缺少 menu_id")
		return
	}
	menu, ok := h.accessibleMenu(w, r.Context(), input.MenuID, permissions)
	if !ok {
		return
	}
	item, err := h.store.SetPinned(r.Context(), userID, menu.ID, input.IsPinned)
	if err != nil {
		h.failure(w, http.StatusInternalServerError, "更新快捷菜单失败")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"success": true, "menu": legacy(item)})
}

func (h Handler) identity(w http.ResponseWriter, r *http.Request) (int64, auth.PermissionSet, bool) {
	cookie, err := r.Cookie(auth.LegacySessionCookieName)
	if err != nil || h.sessions == nil {
		h.failure(w, http.StatusUnauthorized, "登录已过期，请重新登录")
		return 0, auth.PermissionSet{}, false
	}
	session, err := h.sessions.Read(r.Context(), cookie.Value)
	if err != nil || session.AdminID <= 0 {
		h.failure(w, http.StatusUnauthorized, "登录已过期，请重新登录")
		return 0, auth.PermissionSet{}, false
	}
	if h.permissions == nil {
		h.failure(w, http.StatusInternalServerError, "获取用户权限失败")
		return 0, auth.PermissionSet{}, false
	}
	codes, err := h.permissions.ListCodes(r.Context(), session.AdminID)
	if err != nil {
		h.failure(w, http.StatusInternalServerError, "获取用户权限失败")
		return 0, auth.PermissionSet{}, false
	}
	return session.AdminID, auth.NewPermissionSet(codes, false), true
}

func (h Handler) accessibleMenu(w http.ResponseWriter, ctx context.Context, menuID int64, permissions auth.PermissionSet) (QuickMenu, bool) {
	menu, err := h.store.GetMenu(ctx, menuID)
	if errors.Is(err, ErrNotFound) {
		h.failure(w, http.StatusNotFound, "菜单不存在或无权访问")
		return QuickMenu{}, false
	}
	if err != nil {
		h.failure(w, http.StatusInternalServerError, "获取菜单失败")
		return QuickMenu{}, false
	}
	if !h.allowed(menu, permissions) {
		h.failure(w, http.StatusNotFound, "菜单不存在或无权访问")
		return QuickMenu{}, false
	}
	return menu, true
}

func (h Handler) allowed(menu QuickMenu, permissions auth.PermissionSet) bool {
	permission, ok := h.menuRules[menu.Src]
	return ok && permissions.Allows(permission)
}

func menuIDFromRequest(w http.ResponseWriter, r *http.Request) (int64, bool) {
	var input struct {
		MenuID int64 `json:"menu_id"`
	}
	if !decodeJSON(w, r, &input) {
		return 0, false
	}
	if input.MenuID <= 0 {
		writeJSON(w, http.StatusBadRequest, map[string]any{"success": false, "message": "缺少 menu_id"})
		return 0, false
	}
	return input.MenuID, true
}

func decodeJSON(w http.ResponseWriter, r *http.Request, target any) bool {
	decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20))
	if err := decoder.Decode(target); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]any{"success": false, "message": "无效的JSON格式"})
		return false
	}
	if err := decoder.Decode(&struct{}{}); err != io.EOF {
		writeJSON(w, http.StatusBadRequest, map[string]any{"success": false, "message": "无效的JSON格式"})
		return false
	}
	return true
}

func (h Handler) failure(w http.ResponseWriter, status int, message string) {
	writeJSON(w, status, map[string]any{"success": false, "message": message})
}

func legacy(item QuickMenu) map[string]any {
	var lastUsedAt any
	if !item.LastUsedAt.IsZero() {
		lastUsedAt = item.LastUsedAt.Format(time.RFC3339)
	}
	return map[string]any{"id": item.ID, "title": item.Title, "src": item.Src, "icon": item.Icon, "use_count": item.UseCount, "is_pinned": item.Pinned, "last_used_at": lastUsedAt}
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
