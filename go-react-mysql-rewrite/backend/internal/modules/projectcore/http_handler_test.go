package projectcore

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type fakeStore struct {
	items             []Project
	detail            Project
	members           []Member
	filter            Filter
	userID, deletedID int64
	created, updated  Input
}

func (s *fakeStore) Detail(_ context.Context, userID, id int64) (Project, []Member, error) {
	s.userID = userID
	s.deletedID = id
	return s.detail, s.members, nil
}

func (s *fakeStore) List(_ context.Context, userID int64, filter Filter) ([]Project, int, error) {
	s.userID, s.filter = userID, filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Create(_ context.Context, userID int64, input Input) (Project, error) {
	s.userID, s.created = userID, input
	return Project{ID: 5, Name: input.Name, Code: input.Code}, nil
}
func (s *fakeStore) Update(_ context.Context, userID, id int64, input Input) error {
	s.userID, s.updated = userID, input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, userID, id int64) error {
	s.userID, s.deletedID = userID, id
	return nil
}
func (s *fakeStore) ListSteps(context.Context, int64, int64) ([]ProjectStep, error) {
	return []ProjectStep{}, nil
}
func (s *fakeStore) CreateStep(_ context.Context, _ int64, projectID int64, input StepInput) (ProjectStep, error) {
	return ProjectStep{ID: 3, ProjectID: projectID, Name: input.Name}, nil
}
func (s *fakeStore) UpdateStep(_ context.Context, _ int64, id int64, input StepInput) (ProjectStep, error) {
	return ProjectStep{ID: id, Name: input.Name}, nil
}
func (s *fakeStore) DeleteStep(context.Context, int64, int64) error { return nil }
func (s *fakeStore) ListDocuments(context.Context, int64, int64) ([]ProjectDocument, error) {
	return []ProjectDocument{}, nil
}
func (s *fakeStore) CreateDocument(_ context.Context, _ int64, projectID int64, input DocumentInput) (ProjectDocument, error) {
	return ProjectDocument{ID: 5, ProjectID: projectID, Title: input.Title}, nil
}
func (s *fakeStore) UpdateDocument(_ context.Context, _ int64, id int64, input DocumentInput) (ProjectDocument, error) {
	return ProjectDocument{ID: id, Title: input.Title}, nil
}
func (s *fakeStore) DeleteDocument(context.Context, int64, int64) error { return nil }
func (s *fakeStore) GetDocument(context.Context, int64, int64) (ProjectDocument, error) {
	return ProjectDocument{ID: 5, Title: "方案", FilePath: "documents/plan.docx"}, nil
}
func (s *fakeStore) GetDocumentByID(context.Context, int64) (ProjectDocument, error) {
	return ProjectDocument{ID: 5, Title: "方案", FilePath: "documents/plan.docx"}, nil
}

func TestProjectDetailResourcesUseProjectAccessScope(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	for _, request := range []struct{ method, path, body string }{
		{http.MethodGet, "/project/api/4/steps/", ""},
		{http.MethodPost, "/project/api/4/steps/", `{"name":"实施准备","progress":20}`},
		{http.MethodPut, "/project/api/steps/3/", `{"name":"实施完成","progress":100}`},
		{http.MethodDelete, "/project/api/steps/3/", ""},
		{http.MethodGet, "/project/api/4/documents/", ""},
		{http.MethodPost, "/project/api/4/documents/", `{"title":"实施方案","content":"正文","file_path":"documents/plan.docx"}`},
		{http.MethodPut, "/project/api/documents/5/", `{"title":"更新方案","content":"新版"}`},
		{http.MethodDelete, "/project/api/documents/5/", ""},
	} {
		recorder := httptest.NewRecorder()
		httpRequest := httptest.NewRequest(request.method, request.path, strings.NewReader(request.body))
		httpRequest.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(recorder, httpRequest)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", request.method, request.path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestProjectRoutesListCreateEditAndDelete(t *testing.T) {
	store := &fakeStore{items: []Project{{ID: 4, Name: "华东交付", Code: "PRJ20260729001", Status: 2, StatusDisplay: "进行中", Priority: 3, PriorityDisplay: "高", Progress: 45, CategoryName: "软件实施", CustomerName: "杭州数科", ManagerName: "张三", StartDate: "2026-07-01", EndDate: "2026-08-31", Budget: "120000.00", ActualCost: "34000.00", TaskTotal: 3, TaskCompleted: 1}}, detail: Project{ID: 4, Name: "华东交付", TaskTotal: 3, TaskCompleted: 1}, members: []Member{{ID: 9, Name: "张三", Username: "zhangsan"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/project/datalist/?keywords=%E4%BA%A4%E4%BB%98&status=2&category_id=3&manager_id=9&customer_id=11&page=2&limit=10", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "华东交付") || !strings.Contains(listed.Body.String(), `"customer_name":"杭州数科"`) || store.userID != 8 || store.filter.Search != "交付" || store.filter.Status != 2 || store.filter.CategoryID != 3 || store.filter.ManagerID != 9 || store.filter.CustomerID != 11 || store.filter.Page != 2 || store.filter.Limit != 10 {
		t.Fatalf("unexpected list: %d %s %#v", listed.Code, listed.Body.String(), store.filter)
	}
	detailed := httptest.NewRecorder()
	mux.ServeHTTP(detailed, httptest.NewRequest(http.MethodGet, "/project/detail/4/", nil))
	if detailed.Code != http.StatusOK || !strings.Contains(detailed.Body.String(), `"project"`) || !strings.Contains(detailed.Body.String(), `"username":"zhangsan"`) || store.deletedID != 4 {
		t.Fatalf("unexpected detail: %d %s", detailed.Code, detailed.Body.String())
	}

	form := validProjectForm()
	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/project/add/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusOK || store.created.Name != "华东交付" || store.created.CustomerID != 11 || store.created.ManagerID != 9 || len(store.created.MemberIDs) != 2 || !strings.Contains(created.Body.String(), `"id":5`) {
		t.Fatalf("unexpected create: %d %s %#v", created.Code, created.Body.String(), store.created)
	}

	edited := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/project/4/edit/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edited, request)
	if edited.Code != http.StatusOK || store.updated.Status != 2 || store.updated.Progress != 45 || store.updated.ActualCost != "34000.00" {
		t.Fatalf("unexpected edit: %d %#v", edited.Code, store.updated)
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/project/4/delete/", nil))
	if deleted.Code != http.StatusOK || store.deletedID != 4 || !strings.Contains(deleted.Body.String(), "项目删除成功") {
		t.Fatalf("unexpected delete: %d %s", deleted.Code, deleted.Body.String())
	}

	invalidPath := httptest.NewRecorder()
	mux.ServeHTTP(invalidPath, httptest.NewRequest(http.MethodPost, "/project/4/delete/extra/", nil))
	if invalidPath.Code != http.StatusNotFound {
		t.Fatalf("expected exact route failure, got: %d %s", invalidPath.Code, invalidPath.Body.String())
	}
}

func TestProjectRequiresUserAndMandatoryFields(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	unauthenticated := httptest.NewRecorder()
	mux.ServeHTTP(unauthenticated, httptest.NewRequest(http.MethodGet, "/project/datalist/", nil))
	if unauthenticated.Code != http.StatusOK || !strings.Contains(unauthenticated.Body.String(), `"code":401`) {
		t.Fatalf("unexpected unauthenticated response: %d %s", unauthenticated.Code, unauthenticated.Body.String())
	}

	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	invalid := httptest.NewRecorder()
	mux.ServeHTTP(invalid, httptest.NewRequest(http.MethodPost, "/project/add/", nil))
	if invalid.Code != http.StatusOK || !strings.Contains(invalid.Body.String(), `"code":1`) || !strings.Contains(invalid.Body.String(), "请填写所有必填字段") {
		t.Fatalf("unexpected validation: %d %s", invalid.Code, invalid.Body.String())
	}
}

func TestProjectScopeIncludesUsersInTheProjectDepartment(t *testing.T) {
	where, args := projectScope(8, Filter{})
	if !strings.Contains(where, "scope_member.did=p.department_id") {
		t.Fatalf("department visibility missing from scope: %s", where)
	}
	if len(args) != 4 || args[3] != int64(8) {
		t.Fatalf("unexpected scope arguments: %#v", args)
	}
}

func TestProjectDocumentUploadRoute(t *testing.T) {
	root := t.TempDir()
	var body bytes.Buffer
	mw := multipart.NewWriter(&body)
	part, _ := mw.CreateFormFile("file", "plan.docx")
	_, _ = part.Write([]byte("hello"))
	_ = mw.Close()
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true }), WithMediaRoot(root)).Register(mux)
	req := httptest.NewRequest(http.MethodPost, "/project/document/upload/", &body)
	req.Header.Set("Content-Type", mw.FormDataContentType())
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, req)
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "文件上传成功") {
		t.Fatalf("unexpected upload response: %d %s", recorder.Code, recorder.Body.String())
	}
	var payload struct {
		Data struct {
			FilePath string `json:"file_path"`
		} `json:"data"`
	}
	_ = json.Unmarshal(recorder.Body.Bytes(), &payload)
	if payload.Data.FilePath == "" {
		t.Fatal("missing file path")
	}
	if got, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(payload.Data.FilePath))); err != nil || string(got) != "hello" {
		t.Fatalf("file not persisted: %v %q", err, got)
	}
}

func TestProjectOnlyOfficeConfigRoute(t *testing.T) {
	root := t.TempDir()
	_ = os.MkdirAll(filepath.Join(root, "documents"), 0755)
	_ = os.WriteFile(filepath.Join(root, "documents", "plan.docx"), []byte("doc"), 0600)
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true }), WithMediaRoot(root)).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/config/5/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"fileType":"docx"`) {
		t.Fatalf("unexpected onlyoffice config: %d %s", recorder.Code, recorder.Body.String())
	}
}

func TestProjectOnlyOfficeFileRequiresSignedToken(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "documents", "plan.docx")
	_ = os.MkdirAll(filepath.Dir(path), 0755)
	_ = os.WriteFile(path, []byte("doc"), 0600)
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true }), WithMediaRoot(root), WithOnlyOfficeConfig(OnlyOfficeConfig{Enabled: true, TokenSecret: "secret"})).Register(mux)
	bad := httptest.NewRecorder()
	mux.ServeHTTP(bad, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/file/", nil))
	if bad.Code != http.StatusForbidden {
		t.Fatalf("expected forbidden: %d", bad.Code)
	}
	config := httptest.NewRecorder()
	mux.ServeHTTP(config, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/config/5/", nil))
	var v struct {
		Data struct {
			Document struct {
				URL string `json:"url"`
			} `json:"document"`
		} `json:"data"`
	}
	_ = json.Unmarshal(config.Body.Bytes(), &v)
	u, _ := url.Parse(v.Data.Document.URL)
	file := httptest.NewRecorder()
	mux.ServeHTTP(file, httptest.NewRequest(http.MethodGet, u.RequestURI(), nil))
	if file.Code != http.StatusOK || file.Body.String() != "doc" {
		t.Fatalf("file response: %d %s", file.Code, file.Body.String())
	}
}

func TestProjectOnlyOfficeFileAllowsSignedTokenWithoutSession(t *testing.T) {
	root := t.TempDir()
	_ = os.MkdirAll(filepath.Join(root, "documents"), 0755)
	_ = os.WriteFile(filepath.Join(root, "documents", "plan.docx"), []byte("doc"), 0600)
	h := NewHandler(&fakeStore{}, WithMediaRoot(root), WithOnlyOfficeConfig(OnlyOfficeConfig{Enabled: true, TokenSecret: "secret"}))
	token := h.signToken("doc-5")
	mux := http.NewServeMux()
	h.Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/file/?token="+url.QueryEscape(token), nil))
	if rec.Code != http.StatusOK || rec.Body.String() != "doc" {
		t.Fatalf("token file: %d %s", rec.Code, rec.Body.String())
	}
}

func TestProjectTempOnlyOfficeConfigRequiresUploadCredential(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "documents", "plan.docx")
	_ = os.MkdirAll(filepath.Dir(path), 0755)
	_ = os.WriteFile(path, []byte("doc"), 0600)
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true }), WithMediaRoot(root), WithOnlyOfficeConfig(OnlyOfficeConfig{Enabled: true, TokenSecret: "secret"})).Register(mux)
	forbidden := httptest.NewRecorder()
	mux.ServeHTTP(forbidden, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/temp/config/", nil))
	if forbidden.Code != http.StatusForbidden {
		t.Fatalf("expected forbidden: %d", forbidden.Code)
	}
	allowed := httptest.NewRecorder()
	token := NewHandler(&fakeStore{}, WithOnlyOfficeConfig(OnlyOfficeConfig{TokenSecret: "secret"})).signToken("temp-" + base64.RawURLEncoding.EncodeToString([]byte("documents/plan.docx")))
	mux.ServeHTTP(allowed, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/temp/config/?token="+url.QueryEscape(token), nil))
	if allowed.Code != http.StatusOK || !strings.Contains(allowed.Body.String(), `"mode":"view"`) {
		t.Fatalf("temp config: %d %s", allowed.Code, allowed.Body.String())
	}
}

func TestProjectOnlyOfficeCallbackPersistsAtomically(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "documents", "plan.docx")
	_ = os.MkdirAll(filepath.Dir(target), 0755)
	_ = os.WriteFile(target, []byte("old"), 0600)
	source := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write([]byte("new")) }))
	defer source.Close()
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true }), WithMediaRoot(root), WithOnlyOfficeConfig(OnlyOfficeConfig{Enabled: true, TokenSecret: "secret"})).Register(mux)
	config := httptest.NewRecorder()
	mux.ServeHTTP(config, httptest.NewRequest(http.MethodGet, "/project/document/onlyoffice/config/5/", nil))
	var v struct {
		Data struct {
			CallbackURL string `json:"callbackUrl"`
		} `json:"data"`
	}
	_ = json.Unmarshal(config.Body.Bytes(), &v)
	req := httptest.NewRequest(http.MethodPost, v.Data.CallbackURL, strings.NewReader(`{"status":2,"url":"`+source.URL+`"}`))
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"error":0`) {
		t.Fatalf("callback: %d %s", rec.Code, rec.Body.String())
	}
	got, _ := os.ReadFile(target)
	if string(got) != "new" {
		t.Fatalf("not saved: %s", got)
	}
}

func validProjectForm() url.Values {
	return url.Values{"name": {"华东交付"}, "code": {"PRJ20260729001"}, "description": {"实施与验收"}, "category_id": {"3"}, "customer_id": {"11"}, "manager_id": {"9"}, "department_id": {"2"}, "start_date": {"2026-07-01"}, "end_date": {"2026-08-31"}, "budget": {"120000.00"}, "actual_cost": {"34000.00"}, "priority": {"3"}, "status": {"2"}, "progress": {"45"}, "participant_ids": {"9,12"}}
}
