package department

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	departments []Department
	employees   []Employee
	created     Input
	deletedID   int64
	statusID    int64
	status      int
	hasChildren bool
}

func (s *fakeStore) List(context.Context) ([]Department, error) { return s.departments, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Department, error) {
	for _, item := range s.departments {
		if item.ID == id {
			return item, nil
		}
	}
	return Department{}, ErrNotFound
}
func (s *fakeStore) Create(_ context.Context, input Input) (Department, error) {
	s.created = input
	return Department{ID: 9, Name: input.Name}, nil
}
func (s *fakeStore) Update(context.Context, int64, Input) error       { return nil }
func (s *fakeStore) HasChildren(context.Context, int64) (bool, error) { return s.hasChildren, nil }
func (s *fakeStore) Delete(_ context.Context, id int64) error         { s.deletedID = id; return nil }
func (s *fakeStore) SetStatus(_ context.Context, id int64, status int) error {
	s.statusID = id
	s.status = status
	return nil
}
func (s *fakeStore) Employees(context.Context, int64) ([]Employee, error) { return s.employees, nil }
func (s *fakeStore) Managers(context.Context, int64) ([]Employee, error)  { return s.employees, nil }
func (s *fakeStore) ManagerPhone(context.Context, int64) (string, error)  { return "13800000000", nil }

func TestDepartmentRoutesPreserveLegacyTreeAndEmployees(t *testing.T) {
	store := &fakeStore{departments: []Department{{ID: 1, Name: "总部", ParentID: 0, Sort: 1, Status: 1, Active: true}, {ID: 2, Name: "销售部", ParentID: 1, Sort: 2, Status: 1, Active: true, LeaderName: "张三", LeaderPhone: "13800000000", RolesCSV: "销售,审批"}}, employees: []Employee{{ID: 7, Name: "张三", Username: "zhang", Mobile: "13800000000", PositionName: "销售", JobNumber: "S001"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/system/department/department-list-api/", nil))
	var payload map[string]any
	_ = json.Unmarshal(list.Body.Bytes(), &payload)
	items := payload["data"].([]any)
	if len(items) != 2 || items[1].(map[string]any)["parent_name"] != "总部" || items[1].(map[string]any)["leader_name"] != "张三" || len(items[1].(map[string]any)["roles"].([]any)) != 2 || items[1].(map[string]any)["level"] != float64(2) {
		t.Fatalf("unexpected department list: %#v", payload)
	}
	tree := httptest.NewRecorder()
	mux.ServeHTTP(tree, httptest.NewRequest(http.MethodGet, "/system/department/department-tree-api/", nil))
	_ = json.Unmarshal(tree.Body.Bytes(), &payload)
	roots := payload["data"].([]any)
	if len(roots) != 1 || len(roots[0].(map[string]any)["children"].([]any)) != 1 {
		t.Fatalf("unexpected tree: %#v", payload)
	}
	employees := httptest.NewRecorder()
	mux.ServeHTTP(employees, httptest.NewRequest(http.MethodGet, "/system/department/2/employees/", nil))
	if !strings.Contains(employees.Body.String(), "S001") {
		t.Fatalf("legacy employee payload missing: %s", employees.Body.String())
	}
}

func TestDepartmentRoutesPreserveCreateStatusAndDeleteGuards(t *testing.T) {
	store := &fakeStore{departments: []Department{{ID: 2, Name: "销售部"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	form := "name=%E5%B8%82%E5%9C%BA%E9%83%A8&pid=2&manager=7&phone=123&sort=3&status=1&remark=x"
	create := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/department/add/", strings.NewReader(form))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(create, req)
	if store.created.Name != "市场部" || store.created.ParentID != 2 || !strings.Contains(create.Body.String(), "保存成功") {
		t.Fatalf("unexpected create: %#v %s", store.created, create.Body.String())
	}
	status := httptest.NewRecorder()
	sreq := httptest.NewRequest(http.MethodPost, "/system/department/2/change_status/", strings.NewReader("status=0"))
	sreq.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(status, sreq)
	if store.statusID != 2 || store.status != 0 {
		t.Fatalf("status not preserved: %#v", store)
	}
	store.hasChildren = true
	blocked := httptest.NewRecorder()
	mux.ServeHTTP(blocked, httptest.NewRequest(http.MethodPost, "/system/department/2/delete/", nil))
	if store.deletedID != 0 || !strings.Contains(blocked.Body.String(), "有子部门") {
		t.Fatalf("child delete guard missing: %s", blocked.Body.String())
	}
}

func TestDepartmentRoutesGenerateLegacyCodesAndManagerData(t *testing.T) {
	store := &fakeStore{departments: []Department{{ID: 1, Name: "总部", Code: "D001", ParentID: 0}, {ID: 2, Name: "销售", Code: "D001001", ParentID: 1}, {ID: 3, Name: "市场", Code: "D001004", ParentID: 1}}, employees: []Employee{{ID: 7, Name: "张三", Username: "zhang"}}}
	mux := http.NewServeMux()
	NewHandler(store).Register(mux)
	code := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/system/department/generate_code/", strings.NewReader(`{"name":"市场","pid":1}`))
	mux.ServeHTTP(code, req)
	if !strings.Contains(code.Body.String(), "D001005") {
		t.Fatalf("legacy child code not generated: %s", code.Body.String())
	}
	managers := httptest.NewRecorder()
	mux.ServeHTTP(managers, httptest.NewRequest(http.MethodGet, "/system/department/get_managers/?pid=1", nil))
	if !strings.Contains(managers.Body.String(), "张三") {
		t.Fatalf("manager list missing: %s", managers.Body.String())
	}
	phone := httptest.NewRecorder()
	mux.ServeHTTP(phone, httptest.NewRequest(http.MethodGet, "/system/department/manager-phone/?manager_id=7", nil))
	if !strings.Contains(phone.Body.String(), "13800000000") {
		t.Fatalf("manager phone missing: %s", phone.Body.String())
	}
}
