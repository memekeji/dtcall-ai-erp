package supplyforecast

import (
	"encoding/json"
	"fmt"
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
	for _, prefix := range []string{"/supply-chain/api/forecasts/", "/supply-chain/forecast/"} {
		if prefix == "/supply-chain/forecast/" {
			mux.HandleFunc("GET "+prefix+"{rest...}", h.legacyGet)
		} else {
			mux.HandleFunc("GET "+prefix, h.list)
			mux.HandleFunc("GET "+prefix+"{id}/", h.detail)
		}
		mux.HandleFunc("PUT "+prefix+"{id}/", h.update)
		mux.HandleFunc("DELETE "+prefix+"{id}/", h.delete)
	}
	mux.HandleFunc("POST /supply-chain/api/forecast-plans/", h.create)
	mux.HandleFunc("POST /supply-chain/forecast/create/", h.create)
	mux.HandleFunc("POST /supply-chain/api/forecasts/{rest...}", h.action)
	mux.HandleFunc("POST /supply-chain/forecast/{rest...}", h.action)
	mux.HandleFunc("GET /supply-chain/api/forecast/{rest...}", h.apiExtraGet)
	mux.HandleFunc("POST /supply-chain/api/forecast/{rest...}", h.apiExtraPost)
	for _, prefix := range []string{"/supply-chain/ai/forecast/", "/supply-chain/api/ai/forecast/"} {
		mux.HandleFunc("GET "+prefix+"{id}/summary/", h.aiSummary)
	}
}

func (h Handler) legacyGet(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 1 && parts[0] == "" {
		h.list(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "trend" {
		h.trend(w, r)
		return
	}
	if len(parts) == 1 {
		r.SetPathValue("id", parts[0])
		h.detail(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "qa" {
		r.SetPathValue("id", parts[0])
		h.qa(w, r)
		return
	}
	write(w, 1, "未支持的预测查询", nil)
}

func (h Handler) apiExtraGet(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 1 && parts[0] == "trend" {
		h.trend(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "qa" {
		r.SetPathValue("id", parts[0])
		h.qa(w, r)
		return
	}
	write(w, 1, "未支持的预测查询", nil)
}

func (h Handler) apiExtraPost(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 2 && parts[1] == "qa" {
		r.SetPathValue("id", parts[0])
		h.qa(w, r)
		return
	}
	write(w, 1, "未支持的预测操作", nil)
}

func (h Handler) trend(w http.ResponseWriter, r *http.Request) {
	plans, err := h.store.List(r.Context(), ListFilter{})
	if err != nil {
		write(w, 1, "获取预测趋势失败", nil)
		return
	}
	productID, _ := strconv.ParseInt(r.URL.Query().Get("product_id"), 10, 64)
	points := make([]map[string]any, 0, len(plans))
	for _, plan := range plans {
		if productID > 0 && plan.ProductID != productID {
			continue
		}
		detail, err := h.store.Get(r.Context(), plan.ID)
		if err != nil || len(detail.Results) == 0 {
			continue
		}
		result := detail.Results[len(detail.Results)-1]
		points = append(points, map[string]any{"plan_id": plan.ID, "plan_name": plan.Name, "product_id": plan.ProductID, "period_start": plan.PeriodStart, "period_end": plan.PeriodEnd, "predicted_quantity": result.PredictedQuantity, "recommended_quantity": result.RecommendedQuantity, "confidence": result.Confidence, "risk_level": result.RiskLevel, "created_at": result.CreateTime})
	}
	write(w, 0, "success", map[string]any{"product_id": productID, "trend": points})
}

func (h Handler) qa(w http.ResponseWriter, r *http.Request) {
	id, ok := routeID(r)
	if !ok {
		write(w, 1, "预测计划参数错误", nil)
		return
	}
	detail, err := h.store.Get(r.Context(), id)
	if err != nil {
		write(w, 1, "预测计划不存在", nil)
		return
	}
	result, exists := latestForecastResult(detail.Results)
	if !exists {
		write(w, 1, "暂无预测结果", nil)
		return
	}
	question := strings.TrimSpace(r.URL.Query().Get("question"))
	if r.Method == http.MethodPost {
		var body struct {
			Question string `json:"question"`
		}
		if json.NewDecoder(r.Body).Decode(&body) == nil && strings.TrimSpace(body.Question) != "" {
			question = strings.TrimSpace(body.Question)
		}
	}
	data := map[string]any{"plan": detail.Plan, "predicted": result.PredictedQuantity, "recommended": result.RecommendedQuantity, "confidence": result.Confidence, "risk_level": result.RiskLevel, "history_count": max(0, len(detail.Results)-1)}
	if question != "" {
		data["question"] = question
		data["answer"] = forecastAnswer(detail.Plan, result, question)
	}
	write(w, 0, "success", data)
}

func (h Handler) aiSummary(w http.ResponseWriter, r *http.Request) {
	id, ok := routeID(r)
	if !ok {
		write(w, 1, "预测计划参数错误", nil)
		return
	}
	detail, err := h.store.Get(r.Context(), id)
	if err != nil {
		write(w, 1, "预测计划不存在", nil)
		return
	}
	result, exists := latestForecastResult(detail.Results)
	if !exists {
		write(w, 1, "暂无预测结果", nil)
		return
	}
	summary := fmt.Sprintf("预测量 %.2f，建议备料量 %.2f，风险等级 %s，置信度 %.2f%%。", result.PredictedQuantity, result.RecommendedQuantity, result.RiskLevel, result.Confidence)
	write(w, 0, "success", map[string]any{"status": "success", "summary": summary, "predicted_quantity": result.PredictedQuantity, "recommended_quantity": result.RecommendedQuantity, "risk_level": result.RiskLevel, "confidence": result.Confidence, "history_result_count": max(0, len(detail.Results)-1), "ai_enabled": true})
}

func latestForecastResult(items []Result) (Result, bool) {
	if len(items) == 0 {
		return Result{}, false
	}
	return items[len(items)-1], true
}
func forecastAnswer(plan Plan, result Result, question string) string {
	return fmt.Sprintf("预测计划「%s」的预测量为 %.2f，建议备料量为 %.2f，风险等级为 %s，置信度为 %.2f%%。针对“%s”，建议结合库存、在制和在途数量后执行备料决策。", plan.Name, result.PredictedQuantity, result.RecommendedQuantity, result.RiskLevel, result.Confidence, question)
}
func max(a, b int) int {
	if a > b {
		return a
	}
	return b
}
func (h Handler) list(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.List(r.Context(), ListFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: strings.TrimSpace(r.URL.Query().Get("status"))})
	if err != nil {
		write(w, 1, "获取预测计划失败", []Plan{})
		return
	}
	write(w, 0, "success", items)
}
func (h Handler) detail(w http.ResponseWriter, r *http.Request) {
	id, ok := routeID(r)
	if !ok {
		write(w, 1, "预测计划参数错误", nil)
		return
	}
	data, err := h.store.Get(r.Context(), id)
	if err != nil {
		write(w, 1, "获取预测工作台失败", nil)
		return
	}
	write(w, 0, "success", data)
}
func (h Handler) create(w http.ResponseWriter, r *http.Request) {
	var input PlanInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidPlanInput(input) {
		write(w, 1, "预测计划参数错误", nil)
		return
	}
	id, err := h.store.Create(r.Context(), input, h.actor(r))
	if err != nil {
		write(w, 1, "创建预测计划失败", nil)
		return
	}
	write(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) update(w http.ResponseWriter, r *http.Request) {
	id, ok := routeID(r)
	var input PlanInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || !ValidPlanInput(input) || h.store.Update(r.Context(), id, input) != nil {
		write(w, 1, "更新预测计划失败", nil)
		return
	}
	write(w, 0, "更新成功", map[string]int64{"id": id})
}
func (h Handler) delete(w http.ResponseWriter, r *http.Request) {
	id, ok := routeID(r)
	if !ok || h.store.Delete(r.Context(), id) != nil {
		write(w, 1, "删除预测计划失败", nil)
		return
	}
	write(w, 0, "删除成功", nil)
}
func (h Handler) action(w http.ResponseWriter, r *http.Request) {
	rest := strings.Trim(r.PathValue("rest"), "/")
	pieces := strings.Split(rest, "/")
	if len(pieces) == 2 && pieces[1] == "qa" {
		r.SetPathValue("id", pieces[0])
		h.qa(w, r)
		return
	}
	if len(pieces) == 2 && pieces[1] == "run" {
		id, err := strconv.ParseInt(pieces[0], 10, 64)
		var input RunInput
		if err != nil || id < 1 || json.NewDecoder(r.Body).Decode(&input) != nil || !ValidRunInput(input) {
			write(w, 1, "预测计算参数错误", nil)
			return
		}
		output, err := h.store.Run(r.Context(), id, input, h.actor(r))
		if err != nil {
			write(w, 1, "生成预测结果失败", nil)
			return
		}
		write(w, 0, "预测结果已生成", output)
		return
	}
	if len(pieces) == 2 && pieces[0] == "review" {
		id, err := strconv.ParseInt(pieces[1], 10, 64)
		var input struct {
			Decision Decision `json:"decision"`
			Comment  string   `json:"comment"`
		}
		if err != nil || id < 1 || json.NewDecoder(r.Body).Decode(&input) != nil || (input.Decision != DecisionApprove && input.Decision != DecisionReject) {
			write(w, 1, "评审参数错误", nil)
			return
		}
		review, err := h.store.Review(r.Context(), id, input.Decision, strings.TrimSpace(input.Comment), h.actor(r))
		if err != nil {
			write(w, 1, "备料评审失败", nil)
			return
		}
		write(w, 0, "备料评审已完成", review)
		return
	}
	write(w, 1, "未支持的预测操作", nil)
}
func (h Handler) actor(r *http.Request) int64 {
	if h.currentUser == nil {
		return 0
	}
	value, ok := h.currentUser(r)
	if !ok || value < 1 {
		return 0
	}
	return value
}
func routeID(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func write(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
