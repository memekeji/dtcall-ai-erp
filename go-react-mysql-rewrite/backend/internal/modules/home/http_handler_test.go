package home

import (
	"bytes"
	"context"
	"dtcall-rewrite/backend/internal/auth"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

type fakeSessions struct{}

func (fakeSessions) Read(context.Context, string) (auth.LegacySession, error) {
	return auth.LegacySession{AdminID: 7}, nil
}
func (fakeSessions) Delete(context.Context, string) error { return nil }

type fakePermissions struct{}

func (fakePermissions) ListCodes(context.Context, int64) ([]string, error) {
	return []string{"user.view_employee"}, nil
}

type fakeStore struct {
	items            []QuickMenu
	usedID, pinnedID int64
	pinned           bool
}

func (s *fakeStore) List(context.Context, int64) ([]QuickMenu, error) { return s.items, nil }
func (s *fakeStore) GetMenu(_ context.Context, id int64) (QuickMenu, error) {
	for _, item := range s.items {
		if item.ID == id {
			return item, nil
		}
	}
	return QuickMenu{}, ErrNotFound
}
func (s *fakeStore) RecordUsage(_ context.Context, _ int64, id int64) (QuickMenu, error) {
	s.usedID = id
	return s.GetMenu(context.Background(), id)
}
func (s *fakeStore) SetPinned(_ context.Context, _ int64, id int64, pinned bool) (QuickMenu, error) {
	s.pinnedID, s.pinned = id, pinned
	item, err := s.GetMenu(context.Background(), id)
	item.Pinned = pinned
	return item, err
}

func TestQuickMenusOnlyReturnsAuthorizedEntries(t *testing.T) {
	store := authorizedStore()
	mux := homeMux(store)
	rr := httptest.NewRecorder()
	req := authenticatedRequest(http.MethodGet, "/home/quick-menus/", nil)
	mux.ServeHTTP(rr, req)
	var payload map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &payload)
	pinned := payload["pinned_menus"].([]any)
	frequent := payload["frequent_menus"].([]any)
	if payload["success"] != true || len(pinned) != 1 || len(frequent) != 0 || pinned[0].(map[string]any)["id"] != float64(1) {
		t.Fatalf("unexpected quick menus: %#v", payload)
	}
}

func TestMenuUsageRequiresAnAccessibleMenu(t *testing.T) {
	store := authorizedStore()
	mux := homeMux(store)

	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, authenticatedRequest(http.MethodPost, "/home/menu-usage/", bytes.NewBufferString(`{"menu_id":1}`)))
	if rr.Code != http.StatusOK || store.usedID != 1 {
		t.Fatalf("authorized menu usage was not recorded: status=%d id=%d", rr.Code, store.usedID)
	}

	rr = httptest.NewRecorder()
	mux.ServeHTTP(rr, authenticatedRequest(http.MethodPost, "/home/menu-usage/", bytes.NewBufferString(`{"menu_id":2}`)))
	if rr.Code != http.StatusNotFound || store.usedID != 1 {
		t.Fatalf("inaccessible menu usage was accepted: status=%d id=%d", rr.Code, store.usedID)
	}
}

func TestQuickMenuPinRequiresAnAccessibleMenu(t *testing.T) {
	store := authorizedStore()
	mux := homeMux(store)

	rr := httptest.NewRecorder()
	mux.ServeHTTP(rr, authenticatedRequest(http.MethodPost, "/home/quick-menus/pin/", bytes.NewBufferString(`{"menu_id":1,"is_pinned":true}`)))
	if rr.Code != http.StatusOK || store.pinnedID != 1 || !store.pinned {
		t.Fatalf("authorized menu pin was not recorded: status=%d id=%d pinned=%t", rr.Code, store.pinnedID, store.pinned)
	}

	rr = httptest.NewRecorder()
	mux.ServeHTTP(rr, authenticatedRequest(http.MethodPost, "/home/quick-menus/pin/", bytes.NewBufferString(`{"menu_id":2,"is_pinned":true}`)))
	if rr.Code != http.StatusNotFound || store.pinnedID != 1 {
		t.Fatalf("inaccessible menu pin was accepted: status=%d id=%d", rr.Code, store.pinnedID)
	}
}

func authorizedStore() *fakeStore {
	return &fakeStore{items: []QuickMenu{
		{ID: 1, Title: "员工管理", Src: "/user/employee/", Pinned: true},
		{ID: 2, Title: "合同", Src: "/contract/sales/", UseCount: 9},
	}}
}

func homeMux(store Store) *http.ServeMux {
	mux := http.NewServeMux()
	NewHandler(store, fakeSessions{}, fakePermissions{}, map[string]string{
		"/user/employee/":  "view_employee",
		"/contract/sales/": "view_contract",
	}).Register(mux)
	return mux
}

func authenticatedRequest(method, target string, body *bytes.Buffer) *http.Request {
	var requestBody *bytes.Buffer
	if body == nil {
		requestBody = bytes.NewBuffer(nil)
	} else {
		requestBody = body
	}
	req := httptest.NewRequest(method, target, requestBody)
	req.AddCookie(&http.Cookie{Name: auth.LegacySessionCookieName, Value: "session"})
	return req
}
