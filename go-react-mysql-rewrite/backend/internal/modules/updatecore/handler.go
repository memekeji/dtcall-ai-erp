package updatecore

import (
	"encoding/json"
	"net/http"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /system/version/info/", h.info)
	mux.HandleFunc("GET /system/version/health/", h.health)
	mux.HandleFunc("POST /system/version/backup/", h.action("backup"))
	mux.HandleFunc("POST /system/version/update/", h.action("online-update"))
	mux.HandleFunc("POST /system/version/import-package/", h.action("offline-import"))
	mux.HandleFunc("POST /system/version/rollback/", h.action("rollback"))
}
func (h Handler) info(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.Info(r.Context())
	if err != nil {
		out(w, http.StatusInternalServerError, map[string]any{"success": false, "error": "版本信息加载失败"})
		return
	}
	out(w, http.StatusOK, map[string]any{"success": true, "data": value})
}
func (h Handler) health(w http.ResponseWriter, r *http.Request) {
	value, err := h.store.Health(r.Context())
	if err != nil {
		out(w, http.StatusServiceUnavailable, Health{Status: "degraded"})
		return
	}
	out(w, http.StatusOK, value)
}
func (h Handler) action(name string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var input ActionInput
		_ = json.NewDecoder(r.Body).Decode(&input)
		result, err := h.store.Act(r.Context(), name, input)
		if err != nil {
			out(w, http.StatusServiceUnavailable, ActionResult{Error: err.Error()})
			return
		}
		out(w, http.StatusOK, result)
	}
}
func out(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}
