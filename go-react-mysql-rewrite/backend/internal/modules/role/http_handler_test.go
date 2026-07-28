package role

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	roles     []Role
	created   RoleInput
	toggledID int64
	toggled   bool
}

func (s *fakeStore) List(context.Context, ListFilter) ([]Role, int64, error) {
	return s.roles, int64(len(s.roles)), nil
}
func (s *fakeStore) Get(_ context.Context, id int64) (Role, error) {
	for _, v := range s.roles {
		if v.ID == id {
			return v, nil
		}
	}
	return Role{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, v RoleInput) (Role, error) {
	s.created = v
	return Role{ID: 9, Name: v.Name}, nil
}
func (s *fakeStore) Update(context.Context, int64, RoleInput) error { return nil }
func (s *fakeStore) Delete(context.Context, int64) error            { return nil }
func (s *fakeStore) SetStatus(_ context.Context, id int64, active bool) error {
	s.toggledID = id
	s.toggled = active
	return nil
}

func TestRoleRoutesPreserveLegacyPayloads(t *testing.T) {
	store := &fakeStore{roles: []Role{{ID: 7, Name: "销售", Description: "销售角色", Active: true, Departments: []string{"市场部"}}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/user/group/api/?page=1&limit=20", nil))
	var p map[string]any
	_ = json.Unmarshal(list.Body.Bytes(), &p)
	if p["code"] != float64(200) || p["data"].(map[string]any)["total"] != float64(1) {
		t.Fatalf("unexpected list payload: %#v", p)
	}
	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/user/group/7/", nil))
	_ = json.Unmarshal(detail.Body.Bytes(), &p)
	if p["data"].(map[string]any)["description"] != "销售角色" {
		t.Fatalf("unexpected detail: %#v", p)
	}
	create := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/user/group/create/", strings.NewReader("name=%E9%94%80%E5%94%AE&description=x&status=true"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(create, req)
	if store.created.Name != "销售" || !strings.Contains(create.Body.String(), "创建成功") {
		t.Fatalf("unexpected create: %#v %s", store.created, create.Body.String())
	}
	toggle := httptest.NewRecorder()
	mux.ServeHTTP(toggle, httptest.NewRequest(http.MethodPost, "/user/group/7/toggle-status/", nil))
	if store.toggledID != 7 || store.toggled {
		t.Fatalf("toggle must invert enabled role: %#v", store)
	}
}
