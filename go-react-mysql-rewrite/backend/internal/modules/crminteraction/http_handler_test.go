package crminteraction

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	contacts []Contact
	follows  []FollowRecord
	calls    []CallRecord
	userID   int64
	contact  ContactInput
	follow   FollowInput
	call     CallInput
}

func (s *fakeStore) ListContacts(_ context.Context, userID, customerID int64) ([]Contact, error) {
	s.userID = userID
	return s.contacts, nil
}
func (s *fakeStore) SaveContact(_ context.Context, userID, id int64, input ContactInput) (Contact, error) {
	s.userID, s.contact = userID, input
	return Contact{ID: 5, CustomerID: input.CustomerID, ContactPerson: input.ContactPerson}, nil
}
func (s *fakeStore) DeleteContact(_ context.Context, userID, id int64) error {
	s.userID = userID
	return nil
}
func (s *fakeStore) ListFollowRecords(_ context.Context, userID, customerID int64) ([]FollowRecord, error) {
	s.userID = userID
	return s.follows, nil
}
func (s *fakeStore) SaveFollowRecord(_ context.Context, userID, id int64, input FollowInput) (FollowRecord, error) {
	s.userID, s.follow = userID, input
	return FollowRecord{ID: 6, CustomerID: input.CustomerID}, nil
}
func (s *fakeStore) DeleteFollowRecord(_ context.Context, userID, id int64) error {
	s.userID = userID
	return nil
}
func (s *fakeStore) ListCallRecords(_ context.Context, userID, customerID int64) ([]CallRecord, error) {
	s.userID = userID
	return s.calls, nil
}
func (s *fakeStore) SaveCallRecord(_ context.Context, userID, id int64, input CallInput) (CallRecord, error) {
	s.userID, s.call = userID, input
	return CallRecord{ID: 7, Phone: input.Phone}, nil
}
func (s *fakeStore) UpdateCallStatus(_ context.Context, userID, id int64, status, duration int) error {
	s.userID, s.call.Status, s.call.Duration = userID, status, duration
	return nil
}
func (s *fakeStore) DeleteCallRecord(_ context.Context, userID, id int64) error {
	s.userID = userID
	return nil
}

func TestCRMInteractionsRoutesScopeAndPersistRecords(t *testing.T) {
	store := &fakeStore{contacts: []Contact{{ID: 2, CustomerID: 9, ContactPerson: "李工", Phone: "13800000000", IsPrimary: true}}, follows: []FollowRecord{{ID: 3, CustomerID: 9, FollowType: "phone", Content: "已沟通"}}, calls: []CallRecord{{ID: 4, CustomerID: 9, Phone: "13800000000", Status: 1, Duration: 120}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	contactList := httptest.NewRecorder()
	mux.ServeHTTP(contactList, httptest.NewRequest(http.MethodGet, "/customer/contact/list/data/?customer_id=9", nil))
	if contactList.Code != http.StatusOK || !strings.Contains(contactList.Body.String(), "李工") || store.userID != 8 {
		t.Fatalf("unexpected contact list: %d %s", contactList.Code, contactList.Body.String())
	}

	contact := url.Values{"customer_id": {"9"}, "contact_person": {"王经理"}, "phone": {"13900000000"}, "is_primary": {"1"}, "position": {"采购"}}
	recorder := postForm(mux, "/customer/contact/create/", contact)
	if !strings.Contains(recorder.Body.String(), `"code":0`) || store.contact.CustomerID != 9 || !store.contact.IsPrimary {
		t.Fatalf("unexpected contact save: %s %#v", recorder.Body.String(), store.contact)
	}

	follow := url.Values{"customer_id": {"9"}, "follow_type": {"visit"}, "content": {"完成现场拜访"}, "next_follow_time": {"2026-08-10T09:00"}}
	recorder = postForm(mux, "/customer/followup/create/", follow)
	if !strings.Contains(recorder.Body.String(), `"code":0`) || store.follow.FollowType != "visit" || store.follow.FollowUserID != 8 {
		t.Fatalf("unexpected follow save: %s %#v", recorder.Body.String(), store.follow)
	}

	call := url.Values{"customer_id": {"9"}, "phone": {"13900000000"}, "status": {"1"}, "duration": {"60"}, "call_count": {"1"}}
	recorder = postForm(mux, "/customer/callrecord/create/", call)
	if !strings.Contains(recorder.Body.String(), `"code":0`) || store.call.Status != 1 || store.call.Duration != 60 {
		t.Fatalf("unexpected call save: %s %#v", recorder.Body.String(), store.call)
	}
	status := postForm(mux, "/customer/call/status/update/", url.Values{"id": {"7"}, "status": {"3"}, "duration": {"61"}})
	if !strings.Contains(status.Body.String(), `"code":0`) {
		t.Fatalf("unexpected call status update: %s", status.Body.String())
	}
}

func TestCRMInteractionsValidationAndAuthentication(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/customer/callrecord/data/", nil))
	if !strings.Contains(unauthenticated.Body.String(), `"code":401`) {
		t.Fatalf("expected authentication response: %s", unauthenticated.Body.String())
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	noChannel := postForm(mux, "/customer/contact/create/", url.Values{"customer_id": {"9"}, "contact_person": {"无联系方式"}})
	if !strings.Contains(noChannel.Body.String(), "电话或邮箱") {
		t.Fatalf("expected contact channel validation: %s", noChannel.Body.String())
	}
	invalidCall := postForm(mux, "/customer/callrecord/create/", url.Values{"phone": {"13800000000"}, "status": {"1"}, "duration": {"-1"}})
	if !strings.Contains(invalidCall.Body.String(), "通话时长") {
		t.Fatalf("expected duration validation: %s", invalidCall.Body.String())
	}
}

func TestCRMInteractionsLegacyCallPageRedirectsToReactConsole(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/customer/callrecord/", nil))
	if response.Code != http.StatusTemporaryRedirect || response.Header().Get("Location") != "/#crm-interactions" {
		t.Fatalf("unexpected call page redirect: %d %q", response.Code, response.Header().Get("Location"))
	}
}

func postForm(mux *http.ServeMux, path string, values url.Values) *httptest.ResponseRecorder {
	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, path, strings.NewReader(values.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(recorder, request)
	return recorder
}
