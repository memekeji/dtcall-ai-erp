package supplychaincore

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
	for _, prefix := range []string{"/supply-chain/api/outsource/", "/supply-chain/outsource/"} {
		mux.HandleFunc("GET "+prefix, h.outsourceList)
		mux.HandleFunc("POST "+prefix+"{rest...}", h.outsourcePost)
		mux.HandleFunc("GET "+prefix+"{id}/", h.outsourceDetail)
	}
	for _, prefix := range []string{"/supply-chain/api/pr-review/", "/supply-chain/pr-review/"} {
		mux.HandleFunc("GET "+prefix, h.prList)
		mux.HandleFunc("GET "+prefix+"{id}/", h.prDetail)
		mux.HandleFunc("POST "+prefix+"{rest...}", h.prPost)
	}
	for _, prefix := range []string{"/supply-chain/api/price-review/", "/supply-chain/price-review/"} {
		mux.HandleFunc("GET "+prefix, h.priceList)
		mux.HandleFunc("POST "+prefix, h.priceCreate)
		mux.HandleFunc("GET "+prefix+"{id}/", h.priceDetail)
		mux.HandleFunc("POST "+prefix+"{id}/analyze/", h.priceAnalyze)
		mux.HandleFunc("POST "+prefix+"{id}/parse-document/", h.priceParse)
	}
	for _, prefix := range []string{"/supply-chain/api/sample/", "/supply-chain/sample/"} {
		mux.HandleFunc("GET "+prefix, h.sampleList)
		mux.HandleFunc("POST "+prefix, h.sampleCreate)
		mux.HandleFunc("GET "+prefix+"{id}/", h.sampleDetail)
		mux.HandleFunc("POST "+prefix+"{id}/receive/", h.sampleReceive)
		mux.HandleFunc("POST "+prefix+"{id}/pickup/", h.samplePickup)
		mux.HandleFunc("POST "+prefix+"{id}/remind/", h.sampleRemind)
	}
	for _, prefix := range []string{"/supply-chain/api/", "/supply-chain/"} {
		mux.HandleFunc("GET "+prefix+"source-sync/", h.sourceSync)
		mux.HandleFunc("POST "+prefix+"source-sync/", h.sourceSync)
		mux.HandleFunc("GET "+prefix+"inventory-analysis/", h.inventoryAnalysis)
		mux.HandleFunc("GET "+prefix+"price-review/report/", h.priceReport)
		mux.HandleFunc("GET "+prefix+"sample/statistics/", h.sampleStatistics)
	}
	for _, prefix := range []string{"/supply-chain/api/ai/", "/supply-chain/ai/"} {
		mux.HandleFunc("GET "+prefix+"pr-review/{id}/summary/", h.prSummary)
		mux.HandleFunc("GET "+prefix+"price-review/{id}/summary/", h.priceSummary)
		mux.HandleFunc("POST "+prefix+"dashboard/refresh/", h.dashboardRefresh)
		mux.HandleFunc("POST "+prefix+"inventory/refresh/", h.inventoryRefresh)
		mux.HandleFunc("POST "+prefix+"sample/refresh/", h.sampleRefresh)
	}
	for _, prefix := range []string{"/supply-chain/api/dashboard/", "/supply-chain/"} {
		mux.HandleFunc("GET "+prefix, h.dashboard)
	}
}

func (h Handler) outsourcePost(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 0 || (len(parts) == 1 && parts[0] == "") {
		h.outsourceCreate(w, r)
		return
	}
	if len(parts) == 1 && parts[0] == "generate-from-plan" {
		h.outsourceGenerate(w, r)
		return
	}
	if len(parts) != 2 {
		reply(w, 1, "未支持的委外发料操作", nil)
		return
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || id < 1 {
		reply(w, 1, "委外发料参数错误", nil)
		return
	}
	r.SetPathValue("id", strconv.FormatInt(id, 10))
	switch parts[1] {
	case "check":
		h.outsourceCheck(w, r)
	case "status":
		h.outsourceStatus(w, r)
	default:
		reply(w, 1, "未支持的委外发料操作", nil)
	}
}

func (h Handler) sourceSync(w http.ResponseWriter, r *http.Request) {
	store, ok := h.store.(SourceSyncStore)
	if !ok {
		reply(w, 0, "供应链来源已同步", map[string]any{"synced": true, "mode": "local"})
		return
	}
	result, err := store.SyncSources(r.Context(), h.actor(r))
	if err != nil {
		reply(w, 1, "供应链来源同步失败", nil)
		return
	}
	reply(w, 0, "供应链来源已同步", result)
}
func (h Handler) inventoryAnalysis(w http.ResponseWriter, r *http.Request) {
	if store, ok := h.store.(InventoryAnalysisStore); ok {
		data, err := store.InventoryAnalysis(r.Context())
		if err != nil {
			reply(w, 1, "库存分析失败", nil)
			return
		}
		reply(w, 0, "success", data)
		return
	}
	data, err := h.store.Dashboard(r.Context())
	if err != nil {
		reply(w, 1, "库存分析失败", nil)
		return
	}
	reply(w, 0, "success", map[string]any{"shortage_count": data.OutsourceShortageCount, "source": "inventory"})
}
func (h Handler) outsourceGenerate(w http.ResponseWriter, r *http.Request) {
	var input struct {
		PlanIDs []int64        `json:"plan_ids"`
		Order   OutsourceInput `json:"order"`
		OutsourceInput
	}
	if json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "从生产计划生成参数错误", nil)
		return
	}
	if len(input.PlanIDs) == 0 {
		if ValidOutsourceInput(input.OutsourceInput) {
			h.outsourceCreateFromInput(w, r, input.OutsourceInput)
			return
		}
		reply(w, 1, "请至少选择一个生产计划", nil)
		return
	}
	created := []int64{}
	for _, planID := range input.PlanIDs {
		if planID < 1 {
			continue
		}
		value := input.Order
		if !ValidOutsourceInput(value) {
			value = OutsourceInput{ProductionPlanID: planID, Quantity: 1, SourceType: "production_plan", SourceID: planID}
		}
		if value.ProductionPlanID == 0 {
			value.ProductionPlanID = planID
		}
		id, err := h.store.CreateOutsource(r.Context(), value, h.actor(r))
		if err == nil {
			created = append(created, id)
		}
	}
	if len(created) == 0 {
		reply(w, 1, "未生成委外发料单", nil)
		return
	}
	reply(w, 0, "已从生产计划生成委外发料单", map[string]any{"created_count": len(created), "ids": created})
}
func (h Handler) outsourceCreateFromInput(w http.ResponseWriter, r *http.Request, input OutsourceInput) {
	id, err := h.store.CreateOutsource(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, "创建委外发料单失败", nil)
		return
	}
	reply(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) priceReport(w http.ResponseWriter, r *http.Request) {
	rows, err := h.store.ListPrice(r.Context(), ListFilter{})
	if err != nil {
		reply(w, 1, "获取单价复核报表失败", nil)
		return
	}
	result := map[string]any{"total_orders": len(rows), "exception_orders": 0, "approved_orders": 0, "exception_rate": 0.0}
	for _, row := range rows {
		if row.Status == PriceException {
			result["exception_orders"] = result["exception_orders"].(int) + 1
		}
		if row.Status == PriceApproved {
			result["approved_orders"] = result["approved_orders"].(int) + 1
		}
	}
	if len(rows) > 0 {
		result["exception_rate"] = float64(result["exception_orders"].(int)) / float64(len(rows)) * 100
	}
	reply(w, 0, "success", result)
}
func (h Handler) sampleStatistics(w http.ResponseWriter, r *http.Request) {
	rows, err := h.store.ListSamples(r.Context(), ListFilter{})
	if err != nil {
		reply(w, 1, "获取样品统计失败", nil)
		return
	}
	done := 0
	pending := 0
	for _, row := range rows {
		if row.Status == SamplePickedUp || row.Status == SampleClosed {
			done++
		}
		if row.Status == SamplePickupPending {
			pending++
		}
	}
	rate := 0.0
	if len(rows) > 0 {
		rate = float64(done) / float64(len(rows)) * 100
	}
	reply(w, 0, "success", map[string]any{"total_all": len(rows), "success_count": done, "success_rate": rate, "overdue_count": pending})
}
func (h Handler) prSummary(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "PR审核参数错误", nil)
		return
	}
	data, err := h.store.GetPR(r.Context(), id)
	if err != nil {
		reply(w, 1, "暂无PR审核结果", nil)
		return
	}
	reply(w, 0, "success", map[string]any{"status": "success", "summary": fmt.Sprintf("PR任务 %s 当前状态为 %s，建议动作为 %s", data.Task.Code, data.Task.Status, data.Task.RecommendedAction), "result": data.Task})
}
func (h Handler) priceSummary(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "单价复核参数错误", nil)
		return
	}
	data, err := h.store.GetPrice(r.Context(), id)
	if err != nil {
		reply(w, 1, "暂无复核结论", nil)
		return
	}
	reply(w, 0, "success", map[string]any{"status": "success", "summary": data.Conclusion.Summary, "result": data.Conclusion})
}
func (h Handler) dashboardRefresh(w http.ResponseWriter, r *http.Request) { h.dashboard(w, r) }
func (h Handler) inventoryRefresh(w http.ResponseWriter, r *http.Request) { h.inventoryAnalysis(w, r) }
func (h Handler) sampleRefresh(w http.ResponseWriter, r *http.Request)    { h.sampleStatistics(w, r) }

func (h Handler) prPost(w http.ResponseWriter, r *http.Request) {
	if strings.Trim(r.PathValue("rest"), "/") == "" {
		h.prCreate(w, r)
		return
	}
	h.prAction(w, r)
}

func (h Handler) prAction(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.Trim(r.PathValue("rest"), "/"), "/")
	if len(parts) == 1 && parts[0] == "batch-approve" {
		h.prBatchApprove(w, r)
		return
	}
	if len(parts) != 2 {
		reply(w, 1, "未支持的PR操作", nil)
		return
	}
	id, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || id < 1 {
		reply(w, 1, "PR审核参数错误", nil)
		return
	}
	r.SetPathValue("id", strconv.FormatInt(id, 10))
	switch parts[1] {
	case "evaluate":
		h.prEvaluate(w, r)
	case "approve":
		h.prApprove(w, r)
	default:
		reply(w, 1, "未支持的PR操作", nil)
	}
}
func (h Handler) dashboard(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.Dashboard(r.Context())
	if err != nil {
		reply(w, 1, "获取供应链工作台失败", nil)
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) outsourceList(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListOutsource(r.Context(), filter(r))
	if err != nil {
		reply(w, 1, "获取委外发料单失败", []OutsourceOrder{})
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) outsourceCreate(w http.ResponseWriter, r *http.Request) {
	var input OutsourceInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidOutsourceInput(input) {
		reply(w, 1, "委外发料参数错误", nil)
		return
	}
	id, err := h.store.CreateOutsource(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, "创建委外发料单失败", nil)
		return
	}
	reply(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) outsourceDetail(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "委外发料参数错误", nil)
		return
	}
	data, err := h.store.GetOutsource(r.Context(), id)
	if err != nil {
		reply(w, 1, "获取委外发料工作台失败", nil)
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) outsourceCheck(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input struct {
		Items []OutsourceItem `json:"items"`
	}
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "齐套校验参数错误", nil)
		return
	}
	data, err := h.store.CheckOutsource(r.Context(), id, input.Items, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "委外发料齐套校验完成", data)
}
func (h Handler) outsourceStatus(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input struct {
		Action  string `json:"action"`
		Message string `json:"message"`
	}
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "状态流转参数无效", nil)
		return
	}
	data, err := h.store.UpdateOutsourceStatus(r.Context(), id, input.Action, input.Message, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "委外发料状态已更新", data)
}
func (h Handler) prList(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListPR(r.Context(), filter(r))
	if err != nil {
		reply(w, 1, "获取PR审核任务失败", []PRTask{})
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) prCreate(w http.ResponseWriter, r *http.Request) {
	var input PRInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidPRInput(input) {
		reply(w, 1, "PR审核参数错误", nil)
		return
	}
	id, err := h.store.CreatePR(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, "创建PR审核任务失败", nil)
		return
	}
	reply(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) prDetail(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "PR审核参数错误", nil)
		return
	}
	data, err := h.store.GetPR(r.Context(), id)
	if err != nil {
		reply(w, 1, "获取PR审核工作台失败", nil)
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) prEvaluate(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input PRPayload
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || input.Payload == nil {
		reply(w, 1, "PR审核载荷无效", nil)
		return
	}
	data, err := h.store.EvaluatePR(r.Context(), id, input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "PR智能审核已完成", data)
}
func (h Handler) prApprove(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input struct {
		Note string `json:"note"`
	}
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "审批备注无效", nil)
		return
	}
	data, err := h.store.ApprovePR(r.Context(), id, input.Note, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "PR已审批", data)
}
func (h Handler) prBatchApprove(w http.ResponseWriter, r *http.Request) {
	var input struct {
		IDs  []int64 `json:"ids"`
		Note string  `json:"note"`
	}
	if json.NewDecoder(r.Body).Decode(&input) != nil || len(input.IDs) == 0 {
		reply(w, 1, "批量审批参数无效", nil)
		return
	}
	data, err := h.store.BatchApprovePR(r.Context(), input.IDs, input.Note, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "批量审批完成", data)
}
func (h Handler) priceList(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListPrice(r.Context(), filter(r))
	if err != nil {
		reply(w, 1, "获取单价复核单失败", []PriceReviewOrder{})
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) priceCreate(w http.ResponseWriter, r *http.Request) {
	var input PriceReviewInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidPriceInput(input) {
		reply(w, 1, "单价复核参数错误", nil)
		return
	}
	id, err := h.store.CreatePrice(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, "创建单价复核单失败", nil)
		return
	}
	reply(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) priceDetail(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "单价复核参数错误", nil)
		return
	}
	data, err := h.store.GetPrice(r.Context(), id)
	if err != nil {
		reply(w, 1, "获取单价复核工作台失败", nil)
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) priceAnalyze(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input PriceAnalysisInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "单价复核参数错误", nil)
		return
	}
	data, err := h.store.AnalyzePrice(r.Context(), id, input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "单价复核分析完成", data)
}
func (h Handler) priceParse(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input PriceDocumentInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || strings.TrimSpace(input.RawText) == "" {
		reply(w, 1, "复核文档参数错误", nil)
		return
	}
	data, err := h.store.ParsePriceDocument(r.Context(), id, input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "复核文档解析完成", data)
}
func (h Handler) sampleList(w http.ResponseWriter, r *http.Request) {
	data, err := h.store.ListSamples(r.Context(), filter(r))
	if err != nil {
		reply(w, 1, "获取打样申请失败", []SampleRequest{})
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) sampleCreate(w http.ResponseWriter, r *http.Request) {
	var input SampleInput
	if json.NewDecoder(r.Body).Decode(&input) != nil || !ValidSampleInput(input) {
		reply(w, 1, "打样申请参数错误", nil)
		return
	}
	id, err := h.store.CreateSample(r.Context(), input, h.actor(r))
	if err != nil {
		reply(w, 1, "创建打样申请失败", nil)
		return
	}
	reply(w, 0, "创建成功", map[string]int64{"id": id})
}
func (h Handler) sampleDetail(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "打样申请参数错误", nil)
		return
	}
	data, err := h.store.GetSample(r.Context(), id)
	if err != nil {
		reply(w, 1, "获取打样工作台失败", nil)
		return
	}
	reply(w, 0, "success", data)
}
func (h Handler) sampleReceive(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input SampleReceiptInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil || input.ReceivedQuantity <= 0 {
		reply(w, 1, "到货参数错误", nil)
		return
	}
	data, err := h.store.ReceiveSample(r.Context(), id, input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "样品到货已登记", data)
}
func (h Handler) samplePickup(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	var input SamplePickupInput
	if !ok || json.NewDecoder(r.Body).Decode(&input) != nil {
		reply(w, 1, "领样参数错误", nil)
		return
	}
	data, err := h.store.PickupSample(r.Context(), id, input, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "样品领样已登记", data)
}
func (h Handler) sampleRemind(w http.ResponseWriter, r *http.Request) {
	id, ok := idFrom(r)
	if !ok {
		reply(w, 1, "提醒参数错误", nil)
		return
	}
	data, err := h.store.RemindSample(r.Context(), id, h.actor(r))
	if err != nil {
		reply(w, 1, err.Error(), nil)
		return
	}
	reply(w, 0, "样品提醒已发送", data)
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
func filter(r *http.Request) ListFilter {
	return ListFilter{Search: strings.TrimSpace(r.URL.Query().Get("search")), Status: strings.TrimSpace(r.URL.Query().Get("status")), Abnormal: strings.TrimSpace(r.URL.Query().Get("abnormal"))}
}
func idFrom(r *http.Request) (int64, bool) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	return id, err == nil && id > 0
}
func reply(w http.ResponseWriter, code int, msg string, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(map[string]any{"code": code, "msg": msg, "data": data})
}
