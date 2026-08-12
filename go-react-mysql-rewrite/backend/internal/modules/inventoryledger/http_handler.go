package inventoryledger

import (
	"encoding/json"
	"net/http"
	"strconv"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /inventory/api/", h.listBalances)
	mux.HandleFunc("GET /inventory/api/transaction/", h.listTransactions)
	mux.HandleFunc("GET /inventory/api/report/summary/", h.reportSummary)
	mux.HandleFunc("GET /inventory/api/report/transaction/", h.reportTransactions)
	mux.HandleFunc("GET /inventory/api/report/valuation/", h.reportValuation)
}
func (h Handler) reportSummary(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ReportSummary(r.Context(), BalanceFilter{WarehouseID: idQuery(r, "warehouse_id"), CategoryID: idQuery(r, "category_id")})
	if err != nil {
		write(w, map[string]any{"code": 1, "msg": "库存汇总报表生成失败", "data": nil})
		return
	}
	write(w, map[string]any{"code": 0, "msg": "success", "data": data})
}
func (h Handler) reportTransactions(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ReportTransactions(r.Context(), TransactionFilter{Type: r.URL.Query().Get("transaction_type"), StartDate: r.URL.Query().Get("start_date"), EndDate: r.URL.Query().Get("end_date")})
	if err != nil {
		write(w, map[string]any{"code": 1, "msg": "库存流水报表生成失败", "data": nil})
		return
	}
	write(w, map[string]any{"code": 0, "msg": "success", "data": data})
}
func (h Handler) reportValuation(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ReportValuation(r.Context(), idQuery(r, "warehouse_id"))
	if err != nil {
		write(w, map[string]any{"code": 1, "msg": "库存估值报表生成失败", "data": nil})
		return
	}
	write(w, map[string]any{"code": 0, "msg": "success", "data": data})
}

func (h Handler) listBalances(w http.ResponseWriter, r *http.Request) {
	items, total, err := h.store.ListBalances(r.Context(), BalanceFilter{
		ItemID: idQuery(r, "item_id"), WarehouseID: idQuery(r, "warehouse_id"), LocationID: idQuery(r, "location_id"), CategoryID: idQuery(r, "category_id"),
		ItemCode: r.URL.Query().Get("item_code"), ItemName: r.URL.Query().Get("item_name"), Status: r.URL.Query().Get("status"),
	})
	if err != nil {
		write(w, map[string]any{"code": 1, "msg": "库存数据加载失败", "data": []Balance{}})
		return
	}
	write(w, map[string]any{"code": 0, "msg": "success", "data": items, "count": len(items), "total": total})
}

func (h Handler) listTransactions(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListTransactions(r.Context(), TransactionFilter{
		Type: r.URL.Query().Get("transaction_type"), ItemCode: r.URL.Query().Get("item_code"), StartDate: r.URL.Query().Get("start_date"), EndDate: r.URL.Query().Get("end_date"),
	})
	if err != nil {
		write(w, map[string]any{"code": 1, "msg": "库存流水加载失败", "data": []Transaction{}})
		return
	}
	write(w, map[string]any{"code": 0, "msg": "success", "data": items, "count": len(items)})
}

func idQuery(r *http.Request, name string) int64 {
	id, _ := strconv.ParseInt(r.URL.Query().Get(name), 10, 64)
	return id
}

func write(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(value)
}
