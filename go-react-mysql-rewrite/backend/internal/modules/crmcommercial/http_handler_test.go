package crmcommercial

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type handlerStore struct {
	quote           Quote
	action          string
	version         int64
	activity        ActivityInput
	task            TaskInput
	completedTaskID int64
	completedResult string
}

func (s *handlerStore) ListOpportunities(context.Context) ([]Opportunity, error) {
	return []Opportunity{{ID: 1, Name: "年度项目", Stage: "qualification"}}, nil
}
func (s *handlerStore) GetOpportunity(context.Context, int64) (Opportunity, error) {
	return Opportunity{ID: 1, Name: "年度项目", Stage: "qualification", Version: 1}, nil
}
func (s *handlerStore) CreateOpportunity(context.Context, OpportunityInput) (Opportunity, error) {
	return Opportunity{ID: 1}, nil
}
func (s *handlerStore) MoveOpportunity(context.Context, int64, string, int64) (Opportunity, error) {
	return Opportunity{ID: 1, Stage: "proposal"}, nil
}
func (s *handlerStore) ListQuotes(context.Context) ([]Quote, error) { return []Quote{s.quote}, nil }
func (s *handlerStore) GetQuote(context.Context, int64) (Quote, []QuoteLine, error) {
	return s.quote, nil, nil
}
func (s *handlerStore) CreateQuote(context.Context, QuoteInput) (Quote, error) {
	return Quote{ID: 9, Status: QuoteDraft}, nil
}
func (s *handlerStore) SaveQuoteLine(context.Context, int64, QuoteLineInput) (QuoteLine, error) {
	return QuoteLine{ID: 3}, nil
}
func (s *handlerStore) QuoteAction(_ context.Context, _ int64, action string, version int64, reason string) (Quote, Conversion, error) {
	s.action, s.version = action, version
	return Quote{ID: 9, Status: QuoteApproved}, Conversion{OrderID: 10, ContractID: 11}, nil
}
func (s *handlerStore) ActivityTaskCenter(_ context.Context, filter TaskFilter) (ActivityTaskCenter, error) {
	return ActivityTaskCenter{
		Tasks:         []SalesTask{{ID: 8, Title: "回访方案", Status: "pending", Priority: "high", OpportunityID: 3}},
		Activities:    []SalesActivity{{ID: 5, Subject: "需求沟通", ActivityType: "meeting", OpportunityID: 3}},
		Opportunities: []Opportunity{{ID: 3, Name: "年度项目"}},
	}, nil
}
func (s *handlerStore) CreateActivity(_ context.Context, input ActivityInput) (SalesActivity, error) {
	s.activity = input
	return SalesActivity{ID: 5, Subject: input.Subject, ActivityType: input.ActivityType}, nil
}
func (s *handlerStore) CreateTask(_ context.Context, input TaskInput) (SalesTask, error) {
	s.task = input
	return SalesTask{ID: 8, Title: input.Title, Status: TaskPending, Priority: input.Priority}, nil
}
func (s *handlerStore) CompleteTask(_ context.Context, taskID int64, result string) (SalesTask, error) {
	s.completedTaskID, s.completedResult = taskID, result
	return SalesTask{ID: taskID, Status: TaskCompleted, Result: result}, nil
}
func TestCommercialRoutesExposeOpportunityAndQuoteLifecycle(t *testing.T) {
	store := &handlerStore{quote: Quote{ID: 9, Status: QuoteDraft}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/customer/crm/opportunities/data/", nil))
	if !strings.Contains(list.Body.String(), "年度项目") {
		t.Fatalf("list: %s", list.Body.String())
	}
	request := httptest.NewRequest(http.MethodPost, "/customer/crm/quotes/9/approve/", strings.NewReader(`{"version":4}`))
	request.Header.Set("Content-Type", "application/json")
	result := httptest.NewRecorder()
	mux.ServeHTTP(result, request)
	if !strings.Contains(result.Body.String(), `"code":0`) || store.action != "approve" || store.version != 4 {
		t.Fatalf("action: %s %#v", result.Body.String(), store)
	}
}

func TestCommercialRoutesAcceptFormPostPayload(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	request := httptest.NewRequest(http.MethodPost, "/customer/crm/quotes/9/approve/", strings.NewReader("version=4"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded;charset=UTF-8")
	result := httptest.NewRecorder()
	mux.ServeHTTP(result, request)
	if !strings.Contains(result.Body.String(), `"code":0`) || store.version != 4 {
		t.Fatalf("form action: %s %#v", result.Body.String(), store)
	}
}

func TestCRMActivityTaskCenterReturnsWorkloadData(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/customer/crm/activities-tasks/?overdue=1", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "回访方案") || !strings.Contains(response.Body.String(), "需求沟通") {
		t.Fatalf("unexpected activity center: %d %s", response.Code, response.Body.String())
	}
}

func TestCRMActivityTaskRoutesCreateAndCompleteRecords(t *testing.T) {
	store := &handlerStore{}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	activity := httptest.NewRequest(http.MethodPost, "/customer/crm/activities/", strings.NewReader(`{"opportunity_id":3,"activity_type":"meeting","subject":"需求沟通","duration_minutes":30}`))
	activity.Header.Set("Content-Type", "application/json")
	activityResponse := httptest.NewRecorder()
	mux.ServeHTTP(activityResponse, activity)
	if activityResponse.Code != http.StatusCreated || store.activity.OpportunityID != 3 || store.activity.ActivityType != "meeting" {
		t.Fatalf("activity: %d %s %#v", activityResponse.Code, activityResponse.Body.String(), store.activity)
	}
	if contentType := activityResponse.Header().Get("Content-Type"); !strings.Contains(contentType, "application/json") {
		t.Fatalf("activity content type: %q", contentType)
	}
	task := httptest.NewRequest(http.MethodPost, "/customer/crm/tasks/", strings.NewReader(`{"opportunity_id":3,"title":"整理报价","priority":"urgent"}`))
	task.Header.Set("Content-Type", "application/json")
	taskResponse := httptest.NewRecorder()
	mux.ServeHTTP(taskResponse, task)
	if taskResponse.Code != http.StatusCreated || store.task.OpportunityID != 3 || store.task.Priority != "urgent" {
		t.Fatalf("task: %d %s %#v", taskResponse.Code, taskResponse.Body.String(), store.task)
	}
	complete := httptest.NewRequest(http.MethodPost, "/customer/crm/tasks/8/complete/", strings.NewReader(`{"result":"已发送"}`))
	complete.Header.Set("Content-Type", "application/json")
	completeResponse := httptest.NewRecorder()
	mux.ServeHTTP(completeResponse, complete)
	if completeResponse.Code != http.StatusOK || store.completedTaskID != 8 || store.completedResult != "已发送" {
		t.Fatalf("complete: %d %s %#v", completeResponse.Code, completeResponse.Body.String(), store)
	}
}

func TestCRMActivityTaskRoutesRejectInvalidInputs(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}).Register(mux)
	invalidActivity := httptest.NewRequest(http.MethodPost, "/customer/crm/activities/", strings.NewReader(`{"opportunity_id":3,"activity_type":"invalid","subject":"需求沟通"}`))
	invalidActivity.Header.Set("Content-Type", "application/json")
	activityResponse := httptest.NewRecorder()
	mux.ServeHTTP(activityResponse, invalidActivity)
	if !strings.Contains(activityResponse.Body.String(), "活动类型无效") {
		t.Fatalf("invalid activity: %s", activityResponse.Body.String())
	}
	invalidTask := httptest.NewRequest(http.MethodPost, "/customer/crm/tasks/", strings.NewReader(`{"opportunity_id":3,"title":"整理报价","priority":"now"}`))
	invalidTask.Header.Set("Content-Type", "application/json")
	taskResponse := httptest.NewRecorder()
	mux.ServeHTTP(taskResponse, invalidTask)
	if !strings.Contains(taskResponse.Body.String(), "任务优先级无效") {
		t.Fatalf("invalid task: %s", taskResponse.Body.String())
	}
}
