package productionstatistics

import (
	"context"
	"encoding/json"
	"net/http"
	"strconv"
	"time"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

func (h Handler) Register(mux *http.ServeMux) {
	for _, prefix := range []string{"/production/api/statistics/", "/production/statistics/"} {
		h.registerAt(mux, prefix)
	}
}

func (h Handler) registerAt(mux *http.ServeMux, prefix string) {
	mux.HandleFunc("GET "+prefix+"summary/", h.summary)
	mux.HandleFunc("GET "+prefix+"trend/", h.trend)
	mux.HandleFunc("GET "+prefix+"quality/", h.quality)
	mux.HandleFunc("GET "+prefix+"equipment/", h.equipment)
	mux.HandleFunc("GET "+prefix+"equipment-efficiency/", h.equipment)
	mux.HandleFunc("GET "+prefix+"labor/", h.labor)
	mux.HandleFunc("GET "+prefix+"labor-efficiency/", h.labor)
	mux.HandleFunc("GET "+prefix+"cost/", h.cost)
	mux.HandleFunc("GET "+prefix+"delivery/", h.delivery)
	mux.HandleFunc("GET "+prefix+"on-time-delivery/", h.delivery)
	mux.HandleFunc("GET "+prefix+"report/", h.report)
	mux.HandleFunc("GET "+prefix+"comprehensive-report/", h.report)
}

func (h Handler) summary(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取生产概览失败", h.store.Summary)
}
func (h Handler) trend(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取生产趋势失败", h.store.Trend)
}
func (h Handler) quality(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取质量统计失败", h.store.Quality)
}
func (h Handler) equipment(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取设备效率失败", h.store.Equipment)
}
func (h Handler) labor(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取人员效率失败", h.store.Labor)
}
func (h Handler) cost(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取成本分析失败", h.store.Cost)
}
func (h Handler) delivery(w http.ResponseWriter, r *http.Request) {
	fetch(w, r, "获取交期统计失败", h.store.Delivery)
}

func fetch[T any](w http.ResponseWriter, r *http.Request, message string, fn func(context.Context, Filter) (T, error)) {
	filter, ok := parseFilter(r)
	if !ok {
		write(w, 1, "统计日期参数错误", nil)
		return
	}
	data, err := fn(r.Context(), filter)
	if err != nil {
		write(w, 1, message, nil)
		return
	}
	write(w, 0, "success", data)
}

func (h Handler) report(w http.ResponseWriter, r *http.Request) {
	filter, ok := parseFilter(r)
	if !ok {
		write(w, 1, "统计日期参数错误", nil)
		return
	}
	summary, err := h.store.Summary(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	quality, err := h.store.Quality(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	equipment, err := h.store.Equipment(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	labor, err := h.store.Labor(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	cost, err := h.store.Cost(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	delivery, err := h.store.Delivery(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	trend, err := h.store.Trend(r.Context(), filter)
	if err != nil {
		write(w, 1, "生成综合报告失败", nil)
		return
	}
	write(w, 0, "success", Report{ReportDate: time.Now().Format(time.RFC3339), Period: period(filter), ProductionSummary: summary, QualityStatistics: quality, EquipmentEfficiency: equipment, LaborEfficiency: labor, CostAnalysis: cost, OnTimeDelivery: delivery, ProductionTrend: trend})
}

func parseFilter(r *http.Request) (Filter, bool) {
	now := time.Now()
	filter := Filter{Start: now.AddDate(0, 0, -30), End: now, Granularity: r.URL.Query().Get("granularity")}
	if filter.Granularity == "" {
		filter.Granularity = "day"
	}
	if filter.Granularity != "day" && filter.Granularity != "hour" && filter.Granularity != "week" && filter.Granularity != "month" {
		return Filter{}, false
	}
	var err error
	if value := r.URL.Query().Get("start_date"); value != "" {
		filter.Start, err = time.Parse("2006-01-02", value)
		if err != nil {
			return Filter{}, false
		}
	}
	if value := r.URL.Query().Get("end_date"); value != "" {
		filter.End, err = time.Parse("2006-01-02", value)
		if err != nil {
			return Filter{}, false
		}
	}
	if filter.Start.After(filter.End) {
		return Filter{}, false
	}
	if value := r.URL.Query().Get("department_id"); value != "" {
		filter.DepartmentID, err = strconv.ParseInt(value, 10, 64)
		if err != nil || filter.DepartmentID < 1 {
			return Filter{}, false
		}
	}
	return filter, true
}

func period(filter Filter) Period {
	return Period{Start: filter.Start.Format("2006-01-02"), End: filter.End.Format("2006-01-02")}
}

func write(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
