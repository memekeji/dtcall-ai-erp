package crmcommercial

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"reflect"
	"strconv"
	"strings"
)

type Store interface {
	ListOpportunities(context.Context) ([]Opportunity, error)
	GetOpportunity(context.Context, int64) (Opportunity, error)
	CreateOpportunity(context.Context, OpportunityInput) (Opportunity, error)
	MoveOpportunity(context.Context, int64, string, int64) (Opportunity, error)
	ListQuotes(context.Context) ([]Quote, error)
	GetQuote(context.Context, int64) (Quote, []QuoteLine, error)
	CreateQuote(context.Context, QuoteInput) (Quote, error)
	SaveQuoteLine(context.Context, int64, QuoteLineInput) (QuoteLine, error)
	QuoteAction(context.Context, int64, string, int64, string) (Quote, Conversion, error)
	ActivityTaskCenter(context.Context, TaskFilter) (ActivityTaskCenter, error)
	CreateActivity(context.Context, ActivityInput) (SalesActivity, error)
	CreateTask(context.Context, TaskInput) (SalesTask, error)
	CompleteTask(context.Context, int64, string) (SalesTask, error)
}
type Handler struct{ store Store }

func NewHandler(store Store) Handler { return Handler{store} }
func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /customer/crm/activities-tasks/", h.activityTaskCenter)
	mux.HandleFunc("POST /customer/crm/activities/", h.createActivity)
	mux.HandleFunc("POST /customer/crm/tasks/", h.createTask)
	mux.HandleFunc("POST /customer/crm/tasks/{id}/complete/", h.completeTask)
	mux.HandleFunc("/customer/crm/opportunities/", h.opportunityRoutes)
	mux.HandleFunc("/customer/crm/quotes/", h.quoteRoutes)
}
func (h Handler) activityTaskCenter(w http.ResponseWriter, r *http.Request) {
	filter := TaskFilter{Status: strings.TrimSpace(r.URL.Query().Get("status")), Overdue: r.URL.Query().Get("overdue") == "1"}
	if filter.Status != "" && !contains(taskStatuses(), filter.Status) {
		fail(w, "任务状态无效")
		return
	}
	center, err := h.store.ActivityTaskCenter(r.Context(), filter)
	if err != nil {
		fail(w, err.Error())
		return
	}
	center.TaskStatuses, center.ActivityTypes = taskStatuses(), activityTypeList()
	respond(w, center, nil)
}
func (h Handler) createActivity(w http.ResponseWriter, r *http.Request) {
	var input ActivityInput
	if err := decode(r, &input); err != nil {
		fail(w, "活动数据格式不正确")
		return
	}
	input.Subject, input.ActivityType = strings.TrimSpace(input.Subject), strings.TrimSpace(input.ActivityType)
	if err := ValidateActivityInput(input); err != nil {
		fail(w, err.Error())
		return
	}
	if _, err := parseOptionalTime(input.OccurredAt); err != nil {
		fail(w, "发生时间格式不正确")
		return
	}
	item, err := h.store.CreateActivity(r.Context(), input)
	if err != nil {
		fail(w, err.Error())
		return
	}
	w.WriteHeader(http.StatusCreated)
	output(w, map[string]any{"code": 0, "message": "活动已记录", "data": map[string]int64{"id": item.ID}})
}
func (h Handler) createTask(w http.ResponseWriter, r *http.Request) {
	var input TaskInput
	if err := decode(r, &input); err != nil {
		fail(w, "任务数据格式不正确")
		return
	}
	input.Title, input.Priority = strings.TrimSpace(input.Title), strings.TrimSpace(input.Priority)
	if input.Priority == "" {
		input.Priority = "normal"
	}
	if err := ValidateTaskInput(input); err != nil {
		fail(w, err.Error())
		return
	}
	if _, err := parseOptionalTime(input.DueAt); err != nil {
		fail(w, "截止时间格式不正确")
		return
	}
	item, err := h.store.CreateTask(r.Context(), input)
	if err != nil {
		fail(w, err.Error())
		return
	}
	w.WriteHeader(http.StatusCreated)
	output(w, map[string]any{"code": 0, "message": "任务已创建", "data": map[string]int64{"id": item.ID}})
}
func (h Handler) completeTask(w http.ResponseWriter, r *http.Request) {
	var input struct {
		Result string `json:"result"`
	}
	if err := decode(r, &input); err != nil {
		fail(w, "任务数据格式不正确")
		return
	}
	item, err := h.store.CompleteTask(r.Context(), id(r), strings.TrimSpace(input.Result))
	if err != nil {
		fail(w, err.Error())
		return
	}
	output(w, map[string]any{"code": 0, "message": "任务已完成", "data": map[string]any{"id": item.ID, "status": item.Status}})
}
func (h Handler) opportunityRoutes(w http.ResponseWriter, r *http.Request) {
	tail := strings.Trim(strings.TrimPrefix(r.URL.Path, "/customer/crm/opportunities/"), "/")
	if (tail == "" || tail == "data") && r.Method == http.MethodGet {
		h.opportunities(w, r)
		return
	}
	if tail == "create" && r.Method == http.MethodPost {
		h.createOpportunity(w, r)
		return
	}
	parts := strings.Split(tail, "/")
	if len(parts) == 1 && r.Method == http.MethodGet {
		r.SetPathValue("id", parts[0])
		h.opportunity(w, r)
		return
	}
	if len(parts) == 2 && parts[1] == "stage" && r.Method == http.MethodPost {
		r.SetPathValue("id", parts[0])
		h.moveOpportunity(w, r)
		return
	}
	http.NotFound(w, r)
}
func (h Handler) quoteRoutes(w http.ResponseWriter, r *http.Request) {
	tail := strings.Trim(strings.TrimPrefix(r.URL.Path, "/customer/crm/quotes/"), "/")
	if tail == "" && r.Method == http.MethodGet {
		h.quotes(w, r)
		return
	}
	if tail == "create" && r.Method == http.MethodPost {
		h.createQuote(w, r)
		return
	}
	parts := strings.Split(tail, "/")
	if len(parts) == 1 && r.Method == http.MethodGet {
		r.SetPathValue("id", parts[0])
		h.quote(w, r)
		return
	}
	if len(parts) == 2 && r.Method == http.MethodPost {
		r.SetPathValue("id", parts[0])
		if parts[1] == "lines" {
			h.line(w, r)
			return
		}
		for _, action := range []string{"submit", "approve", "reject", "revise", "accept", "convert"} {
			if parts[1] == action {
				h.quoteAction(action)(w, r)
				return
			}
		}
	}
	http.NotFound(w, r)
}
func (h Handler) opportunities(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListOpportunities(r.Context())
	respond(w, items, err)
}
func (h Handler) opportunity(w http.ResponseWriter, r *http.Request) {
	item, err := h.store.GetOpportunity(r.Context(), id(r))
	respond(w, item, err)
}
func (h Handler) createOpportunity(w http.ResponseWriter, r *http.Request) {
	var input OpportunityInput
	if err := decode(r, &input); err != nil || strings.TrimSpace(input.Name) == "" || input.CustomerID < 1 {
		fail(w, "商机名称和客户必填")
		return
	}
	item, err := h.store.CreateOpportunity(r.Context(), input)
	respond(w, item, err)
}
func (h Handler) moveOpportunity(w http.ResponseWriter, r *http.Request) {
	var input struct {
		Stage   string `json:"stage"`
		Version int64  `json:"version"`
	}
	if decode(r, &input) != nil || input.Stage == "" {
		fail(w, "阶段必填")
		return
	}
	item, err := h.store.MoveOpportunity(r.Context(), id(r), input.Stage, input.Version)
	respond(w, item, err)
}
func (h Handler) quotes(w http.ResponseWriter, r *http.Request) {
	items, err := h.store.ListQuotes(r.Context())
	respond(w, items, err)
}
func (h Handler) quote(w http.ResponseWriter, r *http.Request) {
	quote, lines, err := h.store.GetQuote(r.Context(), id(r))
	if err != nil {
		fail(w, err.Error())
		return
	}
	output(w, map[string]any{"code": 0, "data": map[string]any{"quote": quote, "lines": lines}})
}
func (h Handler) createQuote(w http.ResponseWriter, r *http.Request) {
	var input QuoteInput
	if decode(r, &input) != nil || input.OpportunityID < 1 || input.CustomerID < 1 {
		fail(w, "商机和客户必填")
		return
	}
	item, err := h.store.CreateQuote(r.Context(), input)
	respond(w, item, err)
}
func (h Handler) line(w http.ResponseWriter, r *http.Request) {
	var input QuoteLineInput
	if decode(r, &input) != nil {
		fail(w, "报价明细格式不正确")
		return
	}
	if _, err := NewQuoteLine(input); err != nil {
		fail(w, err.Error())
		return
	}
	item, err := h.store.SaveQuoteLine(r.Context(), id(r), input)
	respond(w, item, err)
}
func (h Handler) quoteAction(action string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var input struct {
			Version int64  `json:"version"`
			Reason  string `json:"reason"`
		}
		if decode(r, &input) != nil || input.Version < 1 {
			fail(w, "版本号必填")
			return
		}
		item, conversion, err := h.store.QuoteAction(r.Context(), id(r), action, input.Version, input.Reason)
		if err != nil {
			fail(w, err.Error())
			return
		}
		output(w, map[string]any{"code": 0, "data": item, "conversion": conversion})
	}
}
func id(r *http.Request) int64 { value, _ := strconv.ParseInt(r.PathValue("id"), 10, 64); return value }
func contains(values []string, wanted string) bool {
	for _, value := range values {
		if value == wanted {
			return true
		}
	}
	return false
}
func decode(r *http.Request, target any) error {
	if strings.Contains(r.Header.Get("Content-Type"), "application/json") {
		return json.NewDecoder(r.Body).Decode(target)
	}
	if err := r.ParseForm(); err != nil {
		return err
	}
	if payload := r.FormValue("payload"); payload != "" {
		return json.Unmarshal([]byte(payload), target)
	}
	value := reflect.ValueOf(target)
	if value.Kind() != reflect.Pointer || value.Elem().Kind() != reflect.Struct {
		return errors.New("表单目标必须是结构体指针")
	}
	item := value.Elem()
	for index := 0; index < item.NumField(); index++ {
		field := item.Type().Field(index)
		name := strings.Split(field.Tag.Get("json"), ",")[0]
		if name == "" || name == "-" {
			continue
		}
		raw, present := r.Form[name]
		if !present || len(raw) == 0 {
			continue
		}
		current := item.Field(index)
		switch current.Kind() {
		case reflect.String:
			current.SetString(raw[0])
		case reflect.Int, reflect.Int8, reflect.Int16, reflect.Int32, reflect.Int64:
			n, err := strconv.ParseInt(raw[0], 10, 64)
			if err != nil {
				return err
			}
			current.SetInt(n)
		case reflect.Uint, reflect.Uint8, reflect.Uint16, reflect.Uint32, reflect.Uint64:
			n, err := strconv.ParseUint(raw[0], 10, 64)
			if err != nil {
				return err
			}
			current.SetUint(n)
		default:
			return errors.New("不支持的表单字段类型")
		}
	}
	return nil
}
func respond(w http.ResponseWriter, value any, err error) {
	if err != nil {
		fail(w, err.Error())
		return
	}
	output(w, map[string]any{"code": 0, "data": value})
}
func fail(w http.ResponseWriter, message string) {
	output(w, map[string]any{"code": 1, "msg": message})
}
func output(w http.ResponseWriter, value any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(w).Encode(value)
}
