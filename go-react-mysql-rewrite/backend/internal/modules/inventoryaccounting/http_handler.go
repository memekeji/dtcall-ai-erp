package inventoryaccounting

import (
	"encoding/json"
	"net/http"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /inventory/api/accounting-profile/", h.get)
	mux.HandleFunc("POST /inventory/api/accounting-profile/", h.save)
}

func (h Handler) get(w http.ResponseWriter, r *http.Request) {
	profile, accounts, err := h.store.Get(r.Context())
	if err != nil {
		out(w, 1, "库存会计配置加载失败", nil)
		return
	}
	out(w, 0, "success", map[string]any{"profile": profile, "accounts": accounts})
}

func (h Handler) save(w http.ResponseWriter, r *http.Request) {
	var input Input
	if json.NewDecoder(r.Body).Decode(&input) != nil || !input.Complete() {
		out(w, 1, "请完整配置存货、采购暂估、主营业务成本和成本差异科目", nil)
		return
	}
	if err := h.store.Save(r.Context(), input); err != nil {
		out(w, 1, "所选会计科目不存在或已停用", nil)
		return
	}
	out(w, 0, "库存会计配置已保存", nil)
}

func out(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
