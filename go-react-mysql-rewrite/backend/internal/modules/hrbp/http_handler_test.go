package hrbp

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	position  PositionInput
	candidate CandidateInput
	reviewed  string
}

func (s *fakeStore) Dashboard(context.Context) (Dashboard, error) {
	return Dashboard{OpenPositions: 1, PendingReviews: 1}, nil
}
func (s *fakeStore) ListPositions(context.Context) ([]Position, error) {
	return []Position{{ID: 1, Title: "Go 工程师", Status: PositionPublished}}, nil
}
func (s *fakeStore) CreatePosition(_ context.Context, input PositionInput, _ int64) (Position, error) {
	s.position = input
	return Position{ID: 1, Title: input.Title, Status: PositionDraft}, nil
}
func (s *fakeStore) ListPipelines(context.Context, string) ([]Pipeline, error) {
	return []Pipeline{{ID: 2, CandidateName: "李四", CurrentStage: StageHRReview, Active: true}}, nil
}
func (s *fakeStore) CreateCandidate(_ context.Context, input CandidateInput, _ int64) (Pipeline, error) {
	s.candidate = input
	return Pipeline{ID: 2, CandidateName: input.CandidateName, CurrentStage: StageHRReview, Active: true}, nil
}
func (s *fakeStore) ReviewPipeline(_ context.Context, id int64, action, comment string, reviewerID int64) (Pipeline, error) {
	s.reviewed = action
	return ApplyReview(Pipeline{ID: id, CurrentStage: StageHRReview, Active: true}, action, comment, reviewerID)
}
func (s *fakeStore) AdvancePipeline(_ context.Context, id int64, stage string, _ int64) (Pipeline, error) {
	return Pipeline{ID: id, CurrentStage: stage, Active: true}, nil
}
func (s *fakeStore) ListInterviews(context.Context) ([]Interview, error) { return []Interview{}, nil }
func (s *fakeStore) CreateInterview(_ context.Context, input InterviewInput, _ int64) (Interview, error) {
	return Interview{ID: 3, PipelineID: input.PipelineID, Status: InterviewPending}, nil
}
func (s *fakeStore) MarkInterviewSent(_ context.Context, id int64, externalID string) (Interview, error) {
	return Interview{ID: id, Status: InterviewSent, NotificationType: "email", ContactInfo: "candidate@example.com", ExternalID: externalID}, nil
}
func (s *fakeStore) ListExams(context.Context) ([]Exam, error) { return []Exam{}, nil }
func (s *fakeStore) CreateExam(_ context.Context, input ExamInput, _ int64) (Exam, error) {
	return Exam{ID: 4, Title: input.Title}, nil
}
func (s *fakeStore) AssignExam(_ context.Context, examID, pipelineID, _ int64) (CandidateExam, error) {
	return CandidateExam{ID: 5, ExamID: examID, PipelineID: pipelineID, Status: ExamAssigned}, nil
}
func (s *fakeStore) ReviewCandidateExam(_ context.Context, id int64, action, score, feedback string, _ int64) (CandidateExam, error) {
	return CandidateExam{ID: id, Status: ExamPassed, HRScore: score, HRFeedback: feedback}, nil
}
func (s *fakeStore) ListOnboarding(context.Context) ([]Onboarding, error) { return []Onboarding{}, nil }
func (s *fakeStore) SaveOnboarding(_ context.Context, input OnboardingInput, _ int64) (Onboarding, error) {
	return Onboarding{PipelineID: input.PipelineID, Status: input.Status}, nil
}

type fakeNotifier struct {
	err      error
	received Notification
}

func (n *fakeNotifier) Send(_ context.Context, notification Notification) (string, error) {
	n.received = notification
	if n.err != nil {
		return "", n.err
	}
	return "provider-42", nil
}

func TestHandlerCreatesCandidateReviewsAndRequiresRealNotifier(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	request := httptest.NewRequest(http.MethodPost, "/hrbp/api/candidates/", strings.NewReader(`{"position_id":1,"candidate_name":"李四","file_name":"resume.pdf"}`))
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.candidate.CandidateName != "李四" {
		t.Fatal(response.Body.String())
	}
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/pipelines/2/review/", strings.NewReader(`{"action":"approve","comment":"通过"}`)))
	if store.reviewed != "approve" || !strings.Contains(response.Body.String(), StageContactInterview) {
		t.Fatal(response.Body.String())
	}
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/interviews/3/notify/", nil))
	if !strings.Contains(response.Body.String(), "通知发送服务未配置") {
		t.Fatal(response.Body.String())
	}
}

func TestHandlerSendsInterviewOnlyThroughConfiguredNotifier(t *testing.T) {
	mux := http.NewServeMux()
	notifier := &fakeNotifier{}
	NewHandler(&fakeStore{}, WithNotifier(notifier), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/interviews/3/notify/", nil))
	if !strings.Contains(response.Body.String(), "provider-42") {
		t.Fatal(response.Body.String())
	}
	if notifier.received.Channel != "email" || notifier.received.Recipient != "candidate@example.com" {
		t.Fatalf("unexpected notification payload: %#v", notifier.received)
	}
	mux = http.NewServeMux()
	NewHandler(&fakeStore{}, WithNotifier(&fakeNotifier{err: errors.New("provider unavailable")}), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/interviews/3/notify/", nil))
	if !strings.Contains(response.Body.String(), "provider unavailable") {
		t.Fatal(response.Body.String())
	}
}

func TestHandlerRejectsUnauthenticatedAPIAccess(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)

	for _, request := range []*http.Request{
		httptest.NewRequest(http.MethodGet, "/hrbp/api/dashboard/", nil),
		httptest.NewRequest(http.MethodPost, "/hrbp/api/candidates/", strings.NewReader(`{"position_id":1,"candidate_name":"李四","file_name":"resume.pdf"}`)),
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusUnauthorized || !strings.Contains(response.Body.String(), `"code":401`) {
			t.Fatalf("unauthenticated %s %s: %d %s", request.Method, request.URL.Path, response.Code, response.Body.String())
		}
	}
}

func TestHandlerRedirectsLegacyPage(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/", nil))
	if response.Code != http.StatusTemporaryRedirect || response.Header().Get("Location") != "/#hrbp" {
		t.Fatal(response.Result())
	}
}

func TestHandlerDoesNotPretendAIAnalysisOrGradingIsAvailable(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	for _, path := range []string{"/hrbp/api/resumes/1/analyze/", "/hrbp/api/candidate-exams/1/ai-grade/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, path, nil))
		if !strings.Contains(response.Body.String(), "AI服务未配置") {
			t.Fatalf("%s: %s", path, response.Body.String())
		}
	}
}
