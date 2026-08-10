package spidercore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct{ task Task }

func (s *fakeStore) List(context.Context) ([]Task, error) { return []Task{s.task}, nil }
func (s *fakeStore) Get(_ context.Context, id int64) (Task, error) {
	s.task.ID = id
	return s.task, nil
}
func (s *fakeStore) Create(_ context.Context, input TaskInput, actor int64) (Task, error) {
	return Task{ID: 2, Name: input.Name, TargetDescription: input.TargetDescription, TargetCount: input.TargetCount, Status: StatusDraft, CreatedByID: actor}, nil
}
func (s *fakeStore) Action(_ context.Context, id int64, action string, _ int64) (Task, error) {
	s.task.ID, s.task.Status = id, StatusQueued
	if action == "cancel" {
		s.task.Status = StatusCancelled
	}
	return s.task, nil
}
func (s *fakeStore) ListProfiles(context.Context) ([]EnterpriseProfile, error) {
	return []EnterpriseProfile{{ID: 9, Name: "华东制造"}}, nil
}
func (s *fakeStore) CreateProfile(_ context.Context, input EnterpriseProfileInput) (EnterpriseProfile, error) {
	return EnterpriseProfile{ID: 9, Name: input.Name}, nil
}
func (s *fakeStore) ListDocuments(context.Context) ([]SourceDocument, error) {
	return []SourceDocument{}, nil
}
func (s *fakeStore) CreateDocument(_ context.Context, input SourceDocumentInput) (SourceDocument, error) {
	return SourceDocument{ID: 3, SourceKey: input.SourceKey, SourceURL: input.SourceURL}, nil
}
func (s *fakeStore) Resolve(_ context.Context, input ResolutionInput, _ int64) (ResolutionResult, error) {
	return ResolutionResult{Status: ResolutionMatched, Profile: &EnterpriseProfile{ID: 9, Name: input.Name}}, nil
}
func (s *fakeStore) ListReviews(context.Context) ([]ResolutionReview, error) {
	return []ResolutionReview{}, nil
}
func (s *fakeStore) ReviewAction(_ context.Context, id int64, input ReviewActionInput, _ int64) (ResolutionReview, error) {
	return ResolutionReview{ID: id, Status: input.Action}, nil
}
func (s *fakeStore) ListPublicRecords(context.Context, int64) ([]PublicRecord, error) {
	return []PublicRecord{{ID: 4, ProfileID: 9, Category: "patent", Title: "智能检测装置"}}, nil
}
func (s *fakeStore) CreatePublicRecord(_ context.Context, input PublicRecordInput) (PublicRecord, error) {
	return PublicRecord{ID: 4, ProfileID: input.ProfileID, Category: input.Category, Title: input.Title}, nil
}
func (s *fakeStore) ListDossierRecords(context.Context, int64, string) (DossierRecords, error) {
	return DossierRecords{}, nil
}
func (s *fakeStore) CreateDossierRecord(_ context.Context, input DossierRecordInput) (DossierRecord, error) {
	return DossierRecord{ID: 5, ProfileID: input.ProfileID, Section: input.Section, Fields: input.Fields}, nil
}
func (s *fakeStore) UpdateDossierRecord(_ context.Context, section string, id int64, input DossierRecordInput) (DossierRecord, error) {
	return DossierRecord{ID: id, ProfileID: input.ProfileID, Section: section, Fields: input.Fields}, nil
}
func (s *fakeStore) DeleteDossierRecord(context.Context, string, int64) error { return nil }

func TestHandlerServesSpiderTaskLifecycle(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{task: Task{ID: 1, Name: "华东企业", Status: StatusDraft}}).Register(mux)
	for _, item := range []struct{ method, path, body string }{
		{http.MethodGet, "/spider/api/tasks/", ""},
		{http.MethodPost, "/spider/api/tasks/", `{"name":"华东企业","target_description":"华东地区制造企业","target_count":50}`},
		{http.MethodPost, "/spider/api/tasks/1/action/", `{"action":"queue"}`},
		{http.MethodGet, "/spider/api/profiles/", ""},
		{http.MethodPost, "/spider/api/profiles/", `{"name":"华东制造"}`},
		{http.MethodGet, "/spider/api/documents/", ""},
		{http.MethodPost, "/spider/api/documents/", `{"source_key":"registry","source_url":"https://example.com/company"}`},
		{http.MethodPost, "/spider/api/resolve/", `{"name":"华东制造"}`},
		{http.MethodGet, "/spider/api/reviews/", ""},
		{http.MethodPost, "/spider/api/reviews/1/action/", `{"action":"approve"}`},
		{http.MethodGet, "/spider/api/public-records/?profile_id=9", ""},
		{http.MethodPost, "/spider/api/public-records/", `{"profile_id":9,"category":"patent","title":"智能检测装置"}`},
		{http.MethodGet, "/spider/api/dossier-records/?profile_id=9&section=tenders", ""},
		{http.MethodPost, "/spider/api/dossier-records/", `{"profile_id":9,"section":"tenders","fields":{"project_name":"智能检测项目"}}`},
		{http.MethodGet, "/spider/", ""},
	} {
		recorder := httptest.NewRecorder()
		request := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		request.Header.Set("Content-Type", "application/json")
		mux.ServeHTTP(recorder, request)
		if item.path == "/spider/" {
			if recorder.Code != http.StatusTemporaryRedirect || recorder.Header().Get("Location") != "/#spider" {
				t.Fatalf("redirect: %d %q", recorder.Code, recorder.Header().Get("Location"))
			}
			continue
		}
		wantStatus := http.StatusOK
		if item.method == http.MethodPost && item.path == "/spider/api/dossier-records/" {
			wantStatus = http.StatusCreated
		}
		if recorder.Code != wantStatus || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, recorder.Code, recorder.Body.String())
		}
	}
}

func TestHandlerServesLegacySpiderTaskRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{task: Task{ID: 1, Name: "华东企业", TargetDescription: "华东地区制造企业", TargetCount: 50, Status: StatusDraft}}).Register(mux)
	for _, item := range []struct {
		method, path, body, contentType, want string
		status                                int
	}{
		{http.MethodGet, "/spider/data/?page=1&limit=20", "", "", `"count":1`, http.StatusOK},
		{http.MethodPost, "/spider/preview/", "target_description=华东地区制造企业&target_count=50", "application/x-www-form-urlencoded", `"target_count":50`, http.StatusOK},
		{http.MethodPost, "/spider/create/", "target_description=华东地区制造企业&target_count=50", "application/x-www-form-urlencoded", `"status":"queued"`, http.StatusCreated},
		{http.MethodGet, "/spider/1/", "", "", `"id":1`, http.StatusOK},
		{http.MethodGet, "/spider/1/status/", "", "", `"id":1`, http.StatusOK},
		{http.MethodPost, "/spider/1/cancel/", "", "", `"status":"cancelled"`, http.StatusOK},
		{http.MethodPost, "/spider/1/retry/", "", "", `"status":"queued"`, http.StatusOK},
	} {
		recorder := httptest.NewRecorder()
		request := httptest.NewRequest(item.method, item.path, strings.NewReader(item.body))
		if item.contentType != "" {
			request.Header.Set("Content-Type", item.contentType)
		}
		mux.ServeHTTP(recorder, request)
		if recorder.Code != item.status || !strings.Contains(recorder.Body.String(), item.want) {
			t.Fatalf("%s %s: %d %s", item.method, item.path, recorder.Code, recorder.Body.String())
		}
	}
}
