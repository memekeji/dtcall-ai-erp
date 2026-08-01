package productionscheduling

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store: store} }

// Register keeps both the React API and the legacy Django-shaped paths available.
func (h Handler) Register(mux *http.ServeMux) {
	for _, prefix := range []string{"/production/api/", "/production/"} {
		mux.HandleFunc("GET "+prefix+"technology/", h.optimize)
		mux.HandleFunc("GET "+prefix+"scheduling/optimize/", h.optimize)
		mux.HandleFunc("GET "+prefix+"scheduling/bottleneck/", h.bottleneck)
		mux.HandleFunc("GET "+prefix+"scheduling/simulation/", h.simulation)
		mux.HandleFunc("GET "+prefix+"scheduling/gantt/", h.gantt)
		mux.HandleFunc("GET "+prefix+"delivery/prediction/", h.prediction)
	}
}

func (h Handler) optimize(w http.ResponseWriter, r *http.Request) {
	filter, ok := parseFilter(r, true)
	if !ok {
		write(w, 1, "排程日期参数错误", nil)
		return
	}
	tasks, err := h.store.Pending(r.Context(), filter)
	if err != nil {
		write(w, 1, "获取待排程任务失败", nil)
		return
	}
	strategy := r.URL.Query().Get("strategy")
	if strategy == "" {
		strategy = "hybrid"
	}
	if normalizedStrategy(strategy) != strategy {
		write(w, 1, "不支持的排程策略", nil)
		return
	}
	write(w, 0, "success", Optimize(tasks, filter.Start, filter.End, strategy))
}

func (h Handler) bottleneck(w http.ResponseWriter, r *http.Request) {
	filter, ok := parseFilter(r, true)
	if !ok {
		write(w, 1, "排程日期参数错误", nil)
		return
	}
	tasks, err := h.store.Pending(r.Context(), filter)
	if err != nil {
		write(w, 1, "获取瓶颈数据失败", nil)
		return
	}
	write(w, 0, "success", Bottlenecks(tasks, filter.Start, filter.End))
}

func (h Handler) simulation(w http.ResponseWriter, r *http.Request) {
	planID, ok := trailingID(r.URL.Path, "/scheduling/simulation/")
	if !ok {
		write(w, 1, "生产计划参数错误", nil)
		return
	}
	filter, ok := parseFilter(r, false)
	if !ok {
		write(w, 1, "排程日期参数错误", nil)
		return
	}
	tasks, err := h.store.Pending(r.Context(), filter)
	if err != nil {
		write(w, 1, "获取待排程任务失败", nil)
		return
	}
	write(w, 0, "success", Simulate(planID, tasks, filter.Start))
}

func (h Handler) gantt(w http.ResponseWriter, r *http.Request) {
	filter, ok := parseFilter(r, true)
	if !ok {
		write(w, 1, "排程日期参数错误", nil)
		return
	}
	tasks, err := h.store.Pending(r.Context(), filter)
	if err != nil {
		write(w, 1, "获取甘特图数据失败", nil)
		return
	}
	write(w, 0, "success", map[string]any{"tasks": Gantt(tasks), "start_date": filter.Start, "end_date": filter.End, "total_tasks": len(tasks)})
}

func (h Handler) prediction(w http.ResponseWriter, r *http.Request) {
	filter, ok := parseFilter(r, false)
	if !ok {
		write(w, 1, "交期日期参数错误", nil)
		return
	}
	tasks, err := h.store.Pending(r.Context(), filter)
	if err != nil {
		write(w, 1, "获取交期预测失败", nil)
		return
	}
	if planID, found := trailingID(r.URL.Path, "/delivery/prediction/"); found {
		write(w, 0, "success", PredictDelivery(planID, tasks, filter.Start))
		return
	}
	plans := map[int64]struct{}{}
	for _, task := range tasks {
		plans[task.PlanID] = struct{}{}
	}
	items := make([]DeliveryPrediction, 0, len(plans))
	for planID := range plans {
		items = append(items, PredictDelivery(planID, tasks, filter.Start))
	}
	write(w, 0, "success", items)
}

func parseFilter(r *http.Request, needEnd bool) (Filter, bool) {
	start := startOfDay(time.Now())
	end := start.AddDate(0, 0, 30)
	var err error
	if value := r.URL.Query().Get("start_date"); value != "" {
		start, err = time.Parse("2006-01-02", value)
		if err != nil {
			return Filter{}, false
		}
	}
	if value := r.URL.Query().Get("end_date"); value != "" {
		end, err = time.Parse("2006-01-02", value)
		if err != nil {
			return Filter{}, false
		}
	} else if !needEnd {
		end = start.AddDate(0, 0, 30)
	}
	if start.After(end) {
		return Filter{}, false
	}
	return Filter{Start: start, End: end.Add(24*time.Hour - time.Nanosecond)}, true
}

func trailingID(path, prefix string) (int64, bool) {
	position := strings.Index(path, prefix)
	if position < 0 {
		return 0, false
	}
	value := strings.Trim(path[position+len(prefix):], "/")
	if value == "" || strings.Contains(value, "/") {
		return 0, false
	}
	id, err := strconv.ParseInt(value, 10, 64)
	return id, err == nil && id > 0
}
func write(w http.ResponseWriter, code int, message string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": message, "data": data})
}
