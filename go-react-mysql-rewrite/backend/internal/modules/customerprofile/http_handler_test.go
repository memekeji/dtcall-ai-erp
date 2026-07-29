package customerprofile

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items             []Customer
	filter            Filter
	userID, deletedID int64
	created, updated  Input
}

func (s *fakeStore) List(_ context.Context, userID int64, filter Filter) ([]Customer, int, error) {
	s.userID, s.filter = userID, filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, userID int64, input Input) (Customer, error) {
	s.userID, s.created = userID, input
	return Customer{ID: 5, Name: input.Name}, nil
}
func (s *fakeStore) Update(_ context.Context, userID, id int64, input Input) error {
	s.userID, s.updated = userID, input
	return nil
}
func (s *fakeStore) MoveToPublic(_ context.Context, userID, id int64) error {
	s.userID, s.deletedID = userID, id
	return nil
}

func TestCustomerProfileRoutesListCreateEditAndMoveToPublic(t *testing.T) {
	store := &fakeStore{items: []Customer{{ID: 4, Name: "杭州数科", SourceName: "展会", GradeName: "A类", IntentName: "高意向", Province: "浙江", City: "杭州", Address: "西湖区", CreatedAt: "2026-07-29 09:00:00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/customer/list/data/?customer_name=%E6%95%B0%E7%A7%91&customer_source=3&page=2&limit=10", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "杭州数科") || !strings.Contains(listed.Body.String(), `"grade_name":"A类"`) || !strings.Contains(listed.Body.String(), `"intent_name":"高意向"`) || store.userID != 8 || store.filter.Search != "数科" || store.filter.SourceID != 3 || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", listed.Code, listed.Body.String(), store.filter)
	}

	form := url.Values{"name": {"上海智造"}, "customer_source": {"3"}, "grade_id": {"2"}, "industry_id": {"7"}, "services_id": {"4"}, "province": {"上海"}, "city": {"上海"}, "district": {"浦东"}, "town": {"张江"}, "address": {"科苑路"}, "content": {"制造业客户"}, "market": {"工业软件"}, "remark": {"重点跟进"}, "tax_bank": {"工商银行"}, "tax_banksn": {"6222"}, "tax_num": {"91310000"}, "tax_mobile": {"13800000000"}, "tax_address": {"浦东新区"}}
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/customer/create/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Name != "上海智造" || store.created.SourceID != 3 || store.created.ServicesID != 4 || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/customer/edit/4/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updated.TaxNum != "91310000" || store.updated.City != "上海" {
		t.Fatalf("unexpected edit: %d %#v", edited.Code, store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/customer/delete/4/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), "客户已成功移入公海") {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}

	invalidPath := httptest.NewRecorder()
	mux.ServeHTTP(invalidPath, httptest.NewRequest(http.MethodPost, "/customer/delete/4/extra/", nil))
	if invalidPath.Code != http.StatusNotFound {
		t.Fatalf("expected exact delete route, got: %d %s", invalidPath.Code, invalidPath.Body.String())
	}
}

func TestCustomerProfileRequiresCurrentUserAndName(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/customer/list/data/", nil))
	if unauthenticated.Code != http.StatusOK || !strings.Contains(unauthenticated.Body.String(), `"code":401`) {
		t.Fatalf("unexpected unauthenticated response: %d %s", unauthenticated.Code, unauthenticated.Body.String())
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodPost, "/customer/create/", nil))
	if invalid.Code != http.StatusOK || !strings.Contains(invalid.Body.String(), `"code":1`) {
		t.Fatalf("unexpected validation: %d %s", invalid.Code, invalid.Body.String())
	}
}
