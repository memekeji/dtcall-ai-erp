package crmleads

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type handlerStore struct {
	items       []Lead
	created     Input
	updated     Input
	assigned    []int64
	invalidated []int64
	converted   int64
}

func (s *handlerStore) List(context.Context, int64, Filter) ([]Lead, int, error) {
	return s.items, len(s.items), nil
}
func (s *handlerStore) Get(_ context.Context, _ int64, id int64) (Lead, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return Lead{}, ErrNotFound
}
func (s *handlerStore) Create(_ context.Context, _ int64, input Input) (Lead, error) {
	s.created = input
	return Lead{ID: 12, CompanyName: input.CompanyName}, nil
}
func (s *handlerStore) Update(_ context.Context, _ int64, _ int64, input Input) (Lead, error) {
	s.updated = input
	return Lead{ID: 4, Email: input.Email}, nil
}
func (s *handlerStore) Duplicates(context.Context, int64, int64) ([]Lead, error) {
	return []Lead{{ID: 8, CompanyName: "上海同业"}}, nil
}
func (s *handlerStore) Assign(_ context.Context, _ int64, ids []int64, _ int64, _ int64) ([]ActionResult, error) {
	s.assigned = ids
	return results(ids, "已分配"), nil
}
func (s *handlerStore) Invalidate(_ context.Context, _ int64, ids []int64, _ string) ([]ActionResult, error) {
	s.invalidated = ids
	return results(ids, "已作废"), nil
}
func (s *handlerStore) Convert(_ context.Context, _ int64, id int64) (Conversion, error) {
	s.converted = id
	return Conversion{LeadID: id, CustomerID: 21, ContactID: 22}, nil
}
func results(ids []int64, message string) []ActionResult {
	out := make([]ActionResult, 0, len(ids))
	for _, id := range ids {
		out = append(out, ActionResult{ID: id, OK: true, Message: message})
	}
	return out
}

func TestLegacyLeadRoutesCoverLifecycle(t *testing.T) {
	store := &handlerStore{items: []Lead{{ID: 4, CompanyName: "杭州数科", ContactName: "王经理", Status: StatusQualified, StatusLabel: "已确认"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/customer/crm/leads/data/?q=%E6%95%B0%E7%A7%91&status=qualified&page=1&limit=20", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "杭州数科") || !strings.Contains(listed.Body.String(), `"count":1`) {
		t.Fatalf("list: %d %s", listed.Code, listed.Body.String())
	}

	created := postLeadForm(mux, "/customer/crm/leads/create/", url.Values{"company_name": {"上海智造"}, "phone": {"13800000000"}, "score": {"80"}})
	if created.Code != http.StatusCreated || store.created.CompanyName != "上海智造" || !strings.Contains(created.Body.String(), `"id":12`) {
		t.Fatalf("create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	updated := postLeadForm(mux, "/customer/crm/leads/4/edit/", url.Values{"company_name": {"杭州数科"}, "email": {"sales@example.com"}, "score": {"90"}})
	if updated.Code != http.StatusOK || store.updated.Email != "sales@example.com" {
		t.Fatalf("update: %d %s %#v", updated.Code, updated.Body.String(), store.updated)
	}

	duplicates := httptest.NewRecorder()
	mux.ServeHTTP(duplicates, httptest.NewRequest(http.MethodGet, "/customer/crm/leads/duplicate-preview/?lead_id=4", nil))
	if duplicates.Code != http.StatusOK || !strings.Contains(duplicates.Body.String(), "上海同业") {
		t.Fatalf("duplicates: %d %s", duplicates.Code, duplicates.Body.String())
	}

	assigned := postLeadJSON(mux, "/customer/crm/leads/actions/assign/", `{"ids":[4,5],"owner_id":9,"department_id":3}`)
	if assigned.Code != http.StatusOK || len(store.assigned) != 2 || !strings.Contains(assigned.Body.String(), `"success":2`) {
		t.Fatalf("assign: %d %s %#v", assigned.Code, assigned.Body.String(), store.assigned)
	}

	invalidated := postLeadJSON(mux, "/customer/crm/leads/actions/invalidate/", `{"ids":[4],"reason":"无采购计划"}`)
	if invalidated.Code != http.StatusOK || len(store.invalidated) != 1 {
		t.Fatalf("invalidate: %d %s", invalidated.Code, invalidated.Body.String())
	}

	converted := postLeadForm(mux, "/customer/crm/leads/4/convert/", nil)
	if converted.Code != http.StatusOK || store.converted != 4 || !strings.Contains(converted.Body.String(), `"customer_id":21`) {
		t.Fatalf("convert: %d %s", converted.Code, converted.Body.String())
	}
}

func TestLeadRoutesValidateIdentityAndBatchPayload(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&handlerStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	missingIdentity := postLeadForm(mux, "/customer/crm/leads/create/", url.Values{"score": {"0"}})
	if missingIdentity.Code != http.StatusBadRequest || !strings.Contains(missingIdentity.Body.String(), "至少填写") {
		t.Fatalf("identity: %d %s", missingIdentity.Code, missingIdentity.Body.String())
	}
	missingReason := postLeadJSON(mux, "/customer/crm/leads/actions/invalidate/", `{"ids":[4],"reason":""}`)
	if missingReason.Code != http.StatusBadRequest || !strings.Contains(missingReason.Body.String(), "无效原因") {
		t.Fatalf("reason: %d %s", missingReason.Code, missingReason.Body.String())
	}
	malformed := postLeadJSON(mux, "/customer/crm/leads/actions/assign/", "{bad")
	if malformed.Code != http.StatusBadRequest || !strings.Contains(malformed.Body.String(), "有效的 JSON") {
		t.Fatalf("json: %d %s", malformed.Code, malformed.Body.String())
	}
}

func postLeadForm(mux *http.ServeMux, path string, values url.Values) *httptest.ResponseRecorder {
	body := ""
	if values != nil {
		body = values.Encode()
	}
	request := httptest.NewRequest(http.MethodPost, path, strings.NewReader(body))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, request)
	return recorder
}
func postLeadJSON(mux *http.ServeMux, path, body string) *httptest.ResponseRecorder {
	request := httptest.NewRequest(http.MethodPost, path, strings.NewReader(body))
	request.Header.Set("Content-Type", "application/json")
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, request)
	return recorder
}
