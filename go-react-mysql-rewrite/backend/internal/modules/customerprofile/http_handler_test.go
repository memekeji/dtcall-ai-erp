package customerprofile

import (
	"context"
	"errors"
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
	publicItems       []Customer
	abandonedItems    []Customer
	sharedIDs         []int64
	setSharedIDs      []int64
	claimedID         int64
	discardedID       int64
	restoredID        int64
	cleanedDays       int
	autoMovedDays     int
	progress          ImportProgress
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

func (s *fakeStore) ListPublic(_ context.Context, filter Filter) ([]Customer, int, error) {
	s.filter = filter
	return s.publicItems, len(s.publicItems), nil
}
func (s *fakeStore) ListAbandoned(_ context.Context, filter Filter) ([]Customer, int, error) {
	s.filter = filter
	return s.abandonedItems, len(s.abandonedItems), nil
}
func (s *fakeStore) SharedEmployees(_ context.Context, _ int64, _ int64) ([]int64, error) {
	return s.sharedIDs, nil
}
func (s *fakeStore) SetSharedEmployees(_ context.Context, userID, _ int64, ids []int64) error {
	s.userID, s.setSharedIDs = userID, ids
	return nil
}
func (s *fakeStore) ClaimPublic(_ context.Context, userID, id int64) error {
	s.userID, s.claimedID = userID, id
	return nil
}
func (s *fakeStore) Discard(_ context.Context, userID, id int64) error {
	s.userID, s.discardedID = userID, id
	return nil
}
func (s *fakeStore) Restore(_ context.Context, userID, id int64) error {
	s.userID, s.restoredID = userID, id
	return nil
}
func (s *fakeStore) CleanAbandoned(_ context.Context, days int) (int, error) {
	s.cleanedDays = days
	return 3, nil
}
func (s *fakeStore) AutoMoveToPublic(_ context.Context, days int) (int, error) {
	s.autoMovedDays = days
	return 2, nil
}
func (s *fakeStore) ImportProgress(_ context.Context, taskID string) (ImportProgress, error) {
	if taskID != "task-1" {
		return ImportProgress{}, errors.New("not found")
	}
	return s.progress, nil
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

func TestCustomerProfilePublicPoolSharingAndLifecycleRoutes(t *testing.T) {
	store := &fakeStore{
		publicItems:    []Customer{{ID: 7, Name: "公海客户", Grade: "A类", Source: "展会", ContactName: "李经理", ContactPhone: "13800138000"}},
		abandonedItems: []Customer{{ID: 8, Name: "废弃客户", DiscardTime: "2026-07-29 09:00:00"}},
		sharedIDs:      []int64{3, 9},
		progress:       ImportProgress{TaskID: "task-1", Status: "completed", Percent: 100, Message: "导入完成", Total: 2, Success: 2},
	}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	public := httptest.NewRecorder()
	mux.ServeHTTP(public, httptest.NewRequest(http.MethodGet, "/customer/public/list/data/?search=%E5%85%AC%E6%B5%B7&page=2&limit=10", nil))
	if public.Code != http.StatusOK || !strings.Contains(public.Body.String(), "公海客户") || !strings.Contains(public.Body.String(), `"grade":"A类"`) || !strings.Contains(public.Body.String(), `"source":"展会"`) || store.filter.Search != "公海" || store.filter.Page != 2 {
		t.Fatalf("unexpected public list: %d %s %#v", public.Code, public.Body.String(), store.filter)
	}

	abandoned := httptest.NewRecorder()
	mux.ServeHTTP(abandoned, httptest.NewRequest(http.MethodGet, "/customer/abandoned/list/data/?search=%E5%BA%9F%E5%BC%83", nil))
	if abandoned.Code != http.StatusOK || !strings.Contains(abandoned.Body.String(), "废弃客户") {
		t.Fatalf("unexpected abandoned list: %d %s", abandoned.Code, abandoned.Body.String())
	}

	shared := httptest.NewRecorder()
	mux.ServeHTTP(shared, httptest.NewRequest(http.MethodGet, "/customer/get_shared_employees/7/", nil))
	if shared.Code != http.StatusOK || shared.Body.String() != "[3,9]\n" {
		t.Fatalf("unexpected shared users: %d %s", shared.Code, shared.Body.String())
	}

	setShare := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/customer/set_customer_share/7/", strings.NewReader("user_ids%5B%5D=3&user_ids%5B%5D=9&user_ids%5B%5D=bad"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(setShare, request)
	if setShare.Code != http.StatusOK || len(store.setSharedIDs) != 2 || store.setSharedIDs[1] != 9 {
		t.Fatalf("unexpected share mutation: %d %s %#v", setShare.Code, setShare.Body.String(), store.setSharedIDs)
	}

	for _, requestPath := range []string{"/customer/public/claim/7/", "/customer/discard/7/", "/customer/restore/8/", "/customer/clean_abandoned/?days=45", "/customer/auto_move_to_public/?days=31"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, requestPath, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":0`) {
			t.Fatalf("unexpected lifecycle route %s: %d %s", requestPath, response.Code, response.Body.String())
		}
	}
	if store.claimedID != 7 || store.discardedID != 7 || store.restoredID != 8 || store.cleanedDays != 45 || store.autoMovedDays != 31 {
		t.Fatalf("lifecycle calls missing: %#v", store)
	}

	progress := httptest.NewRecorder()
	mux.ServeHTTP(progress, httptest.NewRequest(http.MethodGet, "/customer/import/progress/?task_id=task-1", nil))
	if progress.Code != http.StatusOK || !strings.Contains(progress.Body.String(), `"percent":100`) || !strings.Contains(progress.Body.String(), `"success":2`) {
		t.Fatalf("unexpected import progress: %d %s", progress.Code, progress.Body.String())
	}
}

func TestCustomerProfilePublicAndAbandonedListsRequireCurrentUser(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	for _, requestPath := range []string{"/customer/public/list/data/", "/customer/abandoned/list/data/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, requestPath, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":401`) {
			t.Fatalf("expected authentication for %s: %d %s", requestPath, response.Code, response.Body.String())
		}
	}
}
