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
	createdDocument   DocumentInput
	updatedDocument   DocumentInput
	documentProjectID int64
	documentDeletedID int64
	documents         []ProjectDocument
	documentFilter    DocumentFilter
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
func (s *fakeStore) ListDocumentDatalist(_ context.Context, userID int64, filter DocumentFilter) ([]ProjectDocument, int, error) {
	s.userID, s.documentFilter = userID, filter
	return s.documents, len(s.documents), nil
}
func (s *fakeStore) CreateDocument(_ context.Context, userID int64, projectID int64, input DocumentInput) (ProjectDocument, error) {
	s.userID, s.documentProjectID, s.createdDocument = userID, projectID, input
	return ProjectDocument{ID: 5, ProjectID: projectID, Title: input.Title}, nil
}
func (s *fakeStore) UpdateDocument(_ context.Context, userID int64, id int64, input DocumentInput) (ProjectDocument, error) {
	s.userID, s.documentDeletedID, s.updatedDocument = userID, id, input
	return ProjectDocument{ID: id, Title: input.Title}, nil
}
func (s *fakeStore) DeleteDocument(_ context.Context, userID, id int64) error {
	s.userID, s.documentDeletedID = userID, id
	return nil
}
func (s *fakeStore) GetDocument(context.Context, int64, int64) (ProjectDocument, error) {
	return ProjectDocument{ID: 5, Title: "方案", FilePath: "documents/plan.docx"}, nil
}
func (s *fakeStore) GetDocumentByID(context.Context, int64) (ProjectDocument, error) {
	return ProjectDocument{ID: 5, Title: "方案", FilePath: "documents/plan.docx"}, nil
}
func (s *fakeStore) GetMemberHours(_ context.Context, userID, projectID int64) (MemberHoursReport, error) {
	s.userID = userID
	return MemberHoursReport{ProjectID: projectID, ProjectName: "华东交付", MemberHours: []MemberHours{{ID: 9, Username: "zhangsan", TotalHours: 12.5, CompletedTasks: 2, TotalTasks: 3}}}, nil
}
func (s *fakeStore) PredictRisk(_ context.Context, userID, projectID int64) (map[string]any, error) {
	s.userID = userID
	return map[string]any{"project_id": projectID, "risk_level": "medium", "risk_score": 63, "summary": "存在逾期任务", "key_risks": []string{"进度偏慢"}}, nil
}
func (s *fakeStore) ProjectStats(_ context.Context, userID, projectID int64) (map[string]any, error) {
	s.userID = userID
	return map[string]any{"project_id": projectID, "task_stats": map[string]int{"total": 4, "completed": 2}, "budget_stats": map[string]float64{"percentage": 50}}, nil
}

type commentFakeStore struct {
	*fakeStore
	comments       []Comment
	mentions       []Member
	notifications  []CommentNotification
	deletedComment int64
}

func (s *commentFakeStore) ListComments(_ context.Context, userID, objectID int64, contentType string) ([]Comment, error) {
	s.userID = userID
	if contentType != "project" || objectID != 4 {
		return nil, errCommentNotFound
	}
	return s.comments, nil
}
func (s *commentFakeStore) CreateComment(_ context.Context, userID int64, input CommentInput) (Comment, error) {
	s.userID = userID
	comment := Comment{ID: int64(len(s.comments) + 1), UserID: userID, Username: "author", ContentType: "project", ContentTypeDisplay: "项目", ObjectID: input.ObjectID, Content: input.Content, ParentID: input.ParentID, Replies: []Comment{}}
	comment.Parent = input.ParentID
	s.comments = append(s.comments, comment)
	return comment, nil
}
func (s *commentFakeStore) UpdateComment(_ context.Context, userID, id int64, content string) (Comment, error) {
	for i := range s.comments {
		if s.comments[i].ID == id && s.comments[i].UserID == userID {
			s.comments[i].Content = content
			return s.comments[i], nil
		}
	}
	return Comment{}, errCommentForbidden
}
func (s *commentFakeStore) DeleteComment(_ context.Context, userID, id int64) error {
	for _, comment := range s.comments {
		if comment.ID == id && comment.UserID == userID {
			s.deletedComment = id
			return nil
		}
	}
	return errCommentForbidden
}
func (s *commentFakeStore) CommentMentionCandidates(_ context.Context, userID, projectID int64) ([]Member, error) {
	s.userID = userID
	if projectID != 4 {
		return nil, errCommentNotFound
	}
	return s.mentions, nil
}
func (s *commentFakeStore) CommentNotificationState(_ context.Context, userID, projectID int64) (CommentNotificationState, error) {
	s.userID = userID
	if projectID != 4 {
		return CommentNotificationState{}, errCommentNotFound
	}
	state := CommentNotificationState{UnreadCount: len(s.notifications), HasUnread: len(s.notifications) > 0}
	if len(s.notifications) > 0 {
		state.Latest = &s.notifications[0]
	}
	return state, nil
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

func TestProjectRiskPredictionPersistsAndReturnsSnapshot(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/project/api/ai/risk-prediction/4/", nil))
	if response.Code != http.StatusOK || store.userID != 8 || !strings.Contains(response.Body.String(), `"risk_level":"medium"`) || !strings.Contains(response.Body.String(), "进度偏慢") {
		t.Fatalf("risk prediction response=%d %s", response.Code, response.Body.String())
	}
}

func TestLegacyProjectProgressAnalysisForwardsToRiskPrediction(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/project/api/ai/progress-analysis/4/", nil))
	if response.Code != http.StatusOK || store.userID != 8 || !strings.Contains(response.Body.String(), `"risk_level":"medium"`) {
		t.Fatalf("legacy progress analysis response=%d %s", response.Code, response.Body.String())
	}
}

func TestProjectRiskPredictionLegacyPagesRedirectToReactWorkbench(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	for _, route := range []struct{ path, location string }{
		{"/project/ai/progress-analysis/", "/#projects"},
		{"/project/ai/progress-analysis/4/", "/#projects?project_id=4"},
		{"/project/ai/risk-prediction/", "/#projects"},
		{"/project/ai/risk-prediction/4/", "/#projects?project_id=4"},
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, route.path, nil))
		if response.Code != http.StatusFound || response.Header().Get("Location") != route.location {
			t.Fatalf("%s: %d %q", route.path, response.Code, response.Header().Get("Location"))
		}
	}
}

func TestProjectStatsActionReturnsProjectAggregates(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/project/api/projects/4/stats/", nil))
	if response.Code != http.StatusOK || store.userID != 8 || !strings.Contains(response.Body.String(), `"completed":2`) || !strings.Contains(response.Body.String(), `"percentage":50`) {
		t.Fatalf("stats response=%d %s", response.Code, response.Body.String())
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

func TestAdminProjectDocumentLegacyCRUDAndUploadRoutes(t *testing.T) {
	root := t.TempDir()
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true }), WithMediaRoot(root)).Register(mux)

	add := httptest.NewRecorder()
	addForm := url.Values{"title": {"实施方案"}, "project_id": {"4"}, "content": {"正文"}, "file_path": {"documents/plan.docx"}}
	addRequest := httptest.NewRequest(http.MethodPost, "/adm/project/document/add/", strings.NewReader(addForm.Encode()))
	addRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(add, addRequest)
	if add.Code != http.StatusOK || !strings.Contains(add.Body.String(), "文档创建成功") || store.documentProjectID != 4 || store.createdDocument.Title != "实施方案" || store.userID != 8 {
		t.Fatalf("unexpected legacy create: %d %s %#v", add.Code, add.Body.String(), store)
	}

	edit := httptest.NewRecorder()
	editForm := url.Values{"title": {"更新方案"}, "project_id": {"4"}, "content": {"新版"}, "file_path": {"documents/updated.docx"}}
	editRequest := httptest.NewRequest(http.MethodPost, "/adm/project/document/edit/5/", strings.NewReader(editForm.Encode()))
	editRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(edit, editRequest)
	if edit.Code != http.StatusOK || !strings.Contains(edit.Body.String(), "文档更新成功") || store.documentDeletedID != 5 || store.updatedDocument.Title != "更新方案" {
		t.Fatalf("unexpected legacy edit: %d %s %#v", edit.Code, edit.Body.String(), store)
	}

	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/adm/project/document/detail/5/", nil))
	if detail.Code != http.StatusOK || !strings.Contains(detail.Body.String(), "方案") {
		t.Fatalf("unexpected legacy detail: %d %s", detail.Code, detail.Body.String())
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/adm/project/document/delete/5/", nil))
	if deleted.Code != http.StatusOK || !strings.Contains(deleted.Body.String(), "文档删除成功") || store.documentDeletedID != 5 {
		t.Fatalf("unexpected legacy delete: %d %s %#v", deleted.Code, deleted.Body.String(), store)
	}

	var body bytes.Buffer
	mw := multipart.NewWriter(&body)
	part, _ := mw.CreateFormFile("file", "legacy.docx")
	_, _ = part.Write([]byte("legacy"))
	_ = mw.Close()
	upload := httptest.NewRecorder()
	uploadRequest := httptest.NewRequest(http.MethodPost, "/adm/project/document/upload/", &body)
	uploadRequest.Header.Set("Content-Type", mw.FormDataContentType())
	mux.ServeHTTP(upload, uploadRequest)
	if upload.Code != http.StatusOK || !strings.Contains(upload.Body.String(), "文件上传成功") {
		t.Fatalf("unexpected legacy upload: %d %s", upload.Code, upload.Body.String())
	}
}

func TestAdminProjectDocumentDatalistUsesDocumentScopeAndFilters(t *testing.T) {
	store := &fakeStore{documents: []ProjectDocument{{ID: 5, ProjectID: 4, Title: "实施方案", ProjectName: "华东交付", CreatorName: "张三"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/adm/project/document/datalist/?project_id=4&keywords=%E6%96%B9%E6%A1%88&page=2&limit=10", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "实施方案") || !strings.Contains(recorder.Body.String(), "华东交付") || store.documentFilter.ProjectID != 4 || store.documentFilter.Search != "方案" || store.documentFilter.Page != 2 || store.documentFilter.Limit != 10 || store.userID != 8 {
		t.Fatalf("unexpected document datalist: %d %s %#v", recorder.Code, recorder.Body.String(), store)
	}
}

func TestProjectDocumentDatalistReturnsArrayWhenEmpty(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/project/document/datalist/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"data":[]`) {
		t.Fatalf("unexpected empty document datalist: %d %s", recorder.Code, recorder.Body.String())
	}
}

func TestProjectDocumentLegacyRoutesMatchAdminAliases(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	for _, request := range []struct {
		method, path, body string
	}{
		{http.MethodGet, "/project/document/datalist/", ""},
		{http.MethodGet, "/project/document/detail/5/", ""},
		{http.MethodPost, "/project/document/add/", "title=%E5%AE%9E%E6%96%BD%E6%96%B9%E6%A1%88&project_id=4"},
		{http.MethodPost, "/project/document/edit/5/", "title=%E6%9B%B4%E6%96%B0%E6%96%B9%E6%A1%88&project_id=4"},
		{http.MethodPost, "/project/document/delete/5/", ""},
	} {
		recorder := httptest.NewRecorder()
		httpRequest := httptest.NewRequest(request.method, request.path, strings.NewReader(request.body))
		httpRequest.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(recorder, httpRequest)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", request.method, request.path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestProjectDocumentLegacyFormGetRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	for _, request := range []struct{ path, expected string }{
		{"/project/document/add/?project_id=4", `"selected_project_id":4`},
		{"/project/document/edit/5/", `"title":"方案"`},
		{"/adm/project/document/add/?project_id=4", `"selected_project_id":4`},
		{"/adm/project/document/edit/5/", `"title":"方案"`},
	} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, request.path, nil))
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) || !strings.Contains(recorder.Body.String(), request.expected) {
			t.Fatalf("%s: %d %s", request.path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestProjectMemberHoursActionRoute(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/project/api/projects/4/member_hours/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"project_id":4`) || !strings.Contains(recorder.Body.String(), `"member_hours"`) {
		t.Fatalf("unexpected member-hours response: %d %s", recorder.Code, recorder.Body.String())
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

func TestProjectCommentRoutesMatchLegacyRESTContract(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&commentFakeStore{fakeStore: &fakeStore{}}, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	missing := httptest.NewRecorder()
	mux.ServeHTTP(missing, httptest.NewRequest(http.MethodGet, "/api/project/comments/by_object/", nil))
	if missing.Code != http.StatusBadRequest || !strings.Contains(missing.Body.String(), "Missing required parameters") {
		t.Fatalf("missing comment parameters: %d %s", missing.Code, missing.Body.String())
	}

	created := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/api/project/comments/", strings.NewReader(`{"content":"请关注交付风险","content_type":"project","object_id":4}`))
	request.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(created, request)
	if created.Code != http.StatusCreated {
		t.Fatalf("create project comment: %d %s", created.Code, created.Body.String())
	}
}

func TestProjectCommentCollaborationRoutesReturnRepliesMentionsAndUnreadState(t *testing.T) {
	parentID := int64(1)
	store := &commentFakeStore{
		fakeStore:     &fakeStore{},
		comments:      []Comment{{ID: parentID, UserID: 8, Username: "author", ContentType: "project", ContentTypeDisplay: "项目", ObjectID: 4, Content: "父级评论", Replies: []Comment{{ID: 2, UserID: 9, Username: "member", ContentType: "project", ContentTypeDisplay: "项目", ObjectID: 4, Content: "这是一个回复", Parent: &parentID, ParentID: &parentID, Replies: []Comment{}}}}},
		mentions:      []Member{{ID: 8, Username: "author", Name: "发起人"}, {ID: 9, Username: "member", Name: "成员"}},
		notifications: []CommentNotification{{MessageID: 7, RelatedObjectID: 2, Title: "项目评论提及通知", ActionURL: "/project/detail/4/#comment-2"}},
	}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/api/project/comments/by_object/?content_type=project&object_id=4", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), `"replies":[{"id":2`) || !strings.Contains(listed.Body.String(), "这是一个回复") {
		t.Fatalf("comment reply tree: %d %s", listed.Code, listed.Body.String())
	}

	candidates := httptest.NewRecorder()
	mux.ServeHTTP(candidates, httptest.NewRequest(http.MethodGet, "/api/project/comments/mention_candidates/?content_type=project&object_id=4", nil))
	if candidates.Code != http.StatusOK || !strings.Contains(candidates.Body.String(), `"display_name":"成员"`) {
		t.Fatalf("mention candidates: %d %s", candidates.Code, candidates.Body.String())
	}

	state := httptest.NewRecorder()
	mux.ServeHTTP(state, httptest.NewRequest(http.MethodGet, "/api/project/comments/notification_state/?object_id=4", nil))
	if state.Code != http.StatusOK || !strings.Contains(state.Body.String(), `"unread_count":1`) || !strings.Contains(state.Body.String(), `"related_object_id":2`) {
		t.Fatalf("comment notification state: %d %s", state.Code, state.Body.String())
	}

	updated := httptest.NewRecorder()
	update := httptest.NewRequest(http.MethodPut, "/api/project/comments/1/", strings.NewReader(`{"content":"已更新评论"}`))
	update.Header.Set("Content-Type", "application/json")
	mux.ServeHTTP(updated, update)
	if updated.Code != http.StatusOK || !strings.Contains(updated.Body.String(), "已更新评论") {
		t.Fatalf("comment update: %d %s", updated.Code, updated.Body.String())
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodDelete, "/api/project/comments/1/", nil))
	if deleted.Code != http.StatusOK || store.deletedComment != 1 || !strings.Contains(deleted.Body.String(), "评论已删除") {
		t.Fatalf("comment delete: %d %s", deleted.Code, deleted.Body.String())
	}
}

func TestProjectCommentRejectsDeletionByAnotherAuthor(t *testing.T) {
	store := &commentFakeStore{fakeStore: &fakeStore{}, comments: []Comment{{ID: 1, UserID: 8, ContentType: "project", ObjectID: 4, Content: "仅作者可删"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodDelete, "/api/project/comments/1/", nil))
	if recorder.Code != http.StatusForbidden || store.deletedComment != 0 {
		t.Fatalf("non-author deletion: %d %s", recorder.Code, recorder.Body.String())
	}
}
