package hrbp

import (
	"bytes"
	"context"
	"errors"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type fakeStore struct {
	position    PositionInput
	updated     PositionInput
	updatedExam ExamInput
	candidate   CandidateInput
	report      ResumeReport
	reviewed    string
	advanced    string
}

func (s *fakeStore) Dashboard(context.Context) (Dashboard, error) {
	return Dashboard{OpenPositions: 1, PendingReviews: 1}, nil
}
func (s *fakeStore) ListPositions(context.Context) ([]Position, error) {
	return []Position{{ID: 1, Title: "Go 工程师", Status: PositionPublished}}, nil
}
func (s *fakeStore) GetPosition(_ context.Context, id int64) (PositionDetail, error) {
	return PositionDetail{Position: Position{ID: id, Title: "Go 工程师", Status: PositionPublished}, ResumeCount: 2, PendingCount: 1, CompletedCount: 1}, nil
}
func (s *fakeStore) CreatePosition(_ context.Context, input PositionInput, _ int64) (Position, error) {
	s.position = input
	return Position{ID: 1, Title: input.Title, Status: PositionDraft}, nil
}
func (s *fakeStore) UpdatePosition(_ context.Context, id int64, input PositionInput) (PositionDetail, error) {
	s.updated = input
	return PositionDetail{Position: Position{ID: id, Title: input.Title, DepartmentID: input.DepartmentID, Location: input.Location, Description: input.Description, Requirements: input.Requirements}}, nil
}
func (s *fakeStore) ListPipelines(context.Context, string) ([]Pipeline, error) {
	return []Pipeline{{ID: 2, CandidateName: "李四", CurrentStage: StageHRReview, Active: true}}, nil
}
func (s *fakeStore) CreateCandidate(_ context.Context, input CandidateInput, _ int64) (Pipeline, error) {
	s.candidate = input
	return Pipeline{ID: 2, CandidateName: input.CandidateName, CurrentStage: StageHRReview, Active: true}, nil
}
func (s *fakeStore) ListResumes(context.Context, int64, string) ([]Resume, error) {
	return []Resume{{ID: 2, CandidateName: "李四", FileName: "resume.pdf", Status: "completed"}}, nil
}
func (s *fakeStore) GetResumeReport(_ context.Context, id int64) (ResumeReport, error) {
	if s.report.FilePath != "" {
		s.report.ID = id
		return s.report, nil
	}
	return ResumeReport{Resume: Resume{ID: id, CandidateName: "李四", FileName: "resume.pdf", Status: "completed"}, MatchScore: "85", MatchLevel: "good", Recommendation: "建议进入面试"}, nil
}
func (s *fakeStore) ReviewPipeline(_ context.Context, id int64, action, comment string, reviewerID int64) (Pipeline, error) {
	s.reviewed = action
	return ApplyReview(Pipeline{ID: id, CurrentStage: StageHRReview, Active: true}, action, comment, reviewerID)
}
func (s *fakeStore) AdvancePipeline(_ context.Context, id int64, stage string, _ int64) (Pipeline, error) {
	s.advanced = stage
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
func (s *fakeStore) GetExamDetail(_ context.Context, id int64) (ExamDetail, error) {
	return ExamDetail{Exam: Exam{ID: id, Title: "Go 基础考核"}, Questions: []ExamQuestion{{ID: 1, ExamID: id, Content: "Go 的并发原语是什么？"}}}, nil
}
func (s *fakeStore) CreateExam(_ context.Context, input ExamInput, _ int64) (Exam, error) {
	return Exam{ID: 4, Title: input.Title}, nil
}
func (s *fakeStore) UpdateExam(_ context.Context, id int64, input ExamInput) (ExamDetail, error) {
	s.updatedExam = input
	return ExamDetail{Exam: Exam{ID: id, Title: input.Title}}, nil
}
func (s *fakeStore) CreateQuestion(_ context.Context, input ExamQuestionInput) (ExamQuestion, error) {
	return ExamQuestion{ID: 9, ExamID: input.ExamID, QuestionType: input.QuestionType, Content: input.Content}, nil
}
func (s *fakeStore) UpdateQuestion(_ context.Context, id int64, input ExamQuestionInput) (ExamQuestion, error) {
	return ExamQuestion{ID: id, ExamID: input.ExamID, QuestionType: input.QuestionType, Content: input.Content}, nil
}
func (s *fakeStore) DeleteQuestion(context.Context, int64) error { return nil }
func (s *fakeStore) ListPipelineConfigs(context.Context) ([]PipelineConfig, error) {
	return []PipelineConfig{{Stage: StageHRReview, StageName: "HR审批筛选", ExecMode: "manual", Enabled: true}}, nil
}
func (s *fakeStore) UpdatePipelineConfig(_ context.Context, stage, mode string, enabled bool) (PipelineConfig, error) {
	return PipelineConfig{Stage: stage, ExecMode: mode, Enabled: enabled}, nil
}
func (s *fakeStore) ListQuestionBanks(context.Context) ([]QuestionBankGroup, error) {
	return []QuestionBankGroup{{ID: 6, Name: "Go 基础题库", Difficulty: "medium", QuestionCount: 12}}, nil
}
func (s *fakeStore) CreateQuestionBank(_ context.Context, input QuestionBankInput, _ int64) (QuestionBankGroup, error) {
	return QuestionBankGroup{ID: 6, Name: input.Name}, nil
}
func (s *fakeStore) UpdateQuestionBank(_ context.Context, id int64, input QuestionBankInput) (QuestionBankGroup, error) {
	return QuestionBankGroup{ID: id, Name: input.Name}, nil
}
func (s *fakeStore) DeleteQuestionBank(context.Context, int64) error { return nil }
func (s *fakeStore) ListAutoGenerationRules(context.Context) ([]AutoGenerationRule, error) {
	return []AutoGenerationRule{}, nil
}
func (s *fakeStore) CreateAutoGenerationRule(_ context.Context, input AutoGenerationRuleInput, _ int64) (AutoGenerationRule, error) {
	return AutoGenerationRule{ID: 7, Name: input.Name}, nil
}
func (s *fakeStore) UpdateAutoGenerationRule(_ context.Context, id int64, input AutoGenerationRuleInput) (AutoGenerationRule, error) {
	return AutoGenerationRule{ID: id, Name: input.Name}, nil
}
func (s *fakeStore) PreviewAutoGeneration(_ context.Context, id int64) (GenerationPreview, error) {
	return GenerationPreview{RuleID: id, AvailableQuestions: 12, SelectedQuestions: []ExamQuestion{{ID: 1, Content: "Go 并发"}}}, nil
}
func (s *fakeStore) ExecuteAutoGeneration(context.Context, int64, string, int64) (GeneratedExam, error) {
	return GeneratedExam{ExamID: 10, QuestionCount: 1}, nil
}
func (s *fakeStore) AssignExam(_ context.Context, examID, pipelineID, _ int64) (CandidateExam, error) {
	return CandidateExam{ID: 5, ExamID: examID, PipelineID: pipelineID, Status: ExamAssigned}, nil
}
func (s *fakeStore) ReviewCandidateExam(_ context.Context, id int64, action, score, feedback string, _ int64) (CandidateExam, error) {
	return CandidateExam{ID: id, Status: ExamPassed, HRScore: score, HRFeedback: feedback}, nil
}
func (s *fakeStore) ListCandidateExams(context.Context, int64, string) ([]CandidateExam, error) {
	return []CandidateExam{{ID: 5, CandidateName: "李四", ExamTitle: "Go 基础考核", Status: "submitted"}}, nil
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

func TestHandlerUploadsResumeFilesToConfiguredRoot(t *testing.T) {
	root := t.TempDir()
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	_ = writer.WriteField("candidate_name", "李四")
	resume, err := writer.CreateFormFile("resume_files", "resume.pdf")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = resume.Write([]byte("resume content")); err != nil {
		t.Fatal(err)
	}
	if err = writer.Close(); err != nil {
		t.Fatal(err)
	}

	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	req := httptest.NewRequest(http.MethodPost, "/hrbp/api/positions/1/resumes/upload/", &body)
	req.Header.Set("Content-Type", writer.FormDataContentType())
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, req)

	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "简历上传成功") {
		t.Fatalf("unexpected upload response: %d %s", response.Code, response.Body.String())
	}
	if store.candidate.PositionID != 1 || store.candidate.FileType != "pdf" || store.candidate.FileSize != int64(len("resume content")) || store.candidate.FilePath == "" {
		t.Fatalf("unexpected stored candidate: %#v", store.candidate)
	}
	if strings.Contains(store.candidate.FilePath, "resume.pdf") {
		t.Fatalf("stored path must use a generated name: %q", store.candidate.FilePath)
	}
	if got, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(store.candidate.FilePath))); err != nil || string(got) != "resume content" {
		t.Fatalf("resume was not stored securely: %v %q", err, got)
	}
}

func TestHandlerDownloadsStoredResumeOnlyForAuthenticatedUser(t *testing.T) {
	root := t.TempDir()
	relativePath := "resumes/1/20260811/9be4f6a9.pdf"
	absPath := filepath.Join(root, filepath.FromSlash(relativePath))
	if err := os.MkdirAll(filepath.Dir(absPath), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(absPath, []byte("private resume"), 0600); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{report: ResumeReport{Resume: Resume{FilePath: relativePath, FileName: "李四.pdf", FileType: "pdf"}}}

	unauthenticated := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root)).Register(unauthenticated)
	denied := httptest.NewRecorder()
	unauthenticated.ServeHTTP(denied, httptest.NewRequest(http.MethodGet, "/hrbp/api/resumes/3/download/", nil))
	if denied.Code != http.StatusUnauthorized {
		t.Fatalf("unauthenticated download must be rejected: %d %s", denied.Code, denied.Body.String())
	}

	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/resumes/3/download/", nil))
	if response.Code != http.StatusOK || response.Body.String() != "private resume" {
		t.Fatalf("unexpected download: %d %s", response.Code, response.Body.String())
	}
	if !strings.Contains(response.Header().Get("Content-Disposition"), "attachment") || !strings.Contains(response.Header().Get("Content-Type"), "application/pdf") {
		t.Fatalf("download headers missing: %#v", response.Header())
	}
}

func TestHandlerRejectsUnsupportedResumeUpload(t *testing.T) {
	root := t.TempDir()
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	resume, err := writer.CreateFormFile("resume_files", "resume.exe")
	if err != nil {
		t.Fatal(err)
	}
	if _, err = resume.Write([]byte("not a resume")); err != nil {
		t.Fatal(err)
	}
	if err = writer.Close(); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	req := httptest.NewRequest(http.MethodPost, "/hrbp/position/1/upload/", &body)
	req.Header.Set("Content-Type", writer.FormDataContentType())
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, req)
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "仅支持PDF、Word或图片简历") || store.candidate.FilePath != "" {
		t.Fatalf("unsupported file must not be persisted: %d %s %#v", response.Code, response.Body.String(), store.candidate)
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
	for _, path := range []string{
		"/hrbp/", "/hrbp/dashboard/", "/hrbp/positions/", "/hrbp/position/1/",
		"/hrbp/position/1/batch-reports/", "/hrbp/screening/", "/hrbp/pipeline/1/",
		"/hrbp/interviews/", "/hrbp/exams/", "/hrbp/question-banks/", "/hrbp/onboarding/",
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusTemporaryRedirect || response.Header().Get("Location") != "/#hrbp" {
			t.Fatalf("legacy page %s: %#v", path, response.Result())
		}
	}
}

func TestHandlerMapsLegacyScreeningAndPipelineActions(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, request := range []*http.Request{
		httptest.NewRequest(http.MethodPost, "/hrbp/screening/2/approve/", strings.NewReader(`{"comment":"通过"}`)),
		httptest.NewRequest(http.MethodPost, "/hrbp/screening/2/reject/", strings.NewReader(`{"comment":"不匹配"}`)),
		httptest.NewRequest(http.MethodPost, "/hrbp/pipeline/2/advance/", strings.NewReader(`{"target_stage":"interview"}`)),
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK {
			t.Fatalf("legacy action %s: %d %s", request.URL.Path, response.Code, response.Body.String())
		}
	}
	if store.reviewed != "reject" || store.advanced != "interview" {
		t.Fatalf("legacy actions were not forwarded: review=%q advance=%q", store.reviewed, store.advanced)
	}
}

func TestHandlerMapsLegacyManagementFormActions(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	for _, request := range []*http.Request{
		httptest.NewRequest(http.MethodPost, "/hrbp/position/create/", strings.NewReader(`{"title":"Go工程师","department_id":1,"location":"上海","description":"负责服务端","requirements":"三年经验"}`)),
		httptest.NewRequest(http.MethodPost, "/hrbp/position/1/update/", strings.NewReader(`{"title":"资深Go工程师","department_id":1,"location":"上海","description":"负责服务端","requirements":"五年经验"}`)),
		httptest.NewRequest(http.MethodPost, "/hrbp/exam/create/", strings.NewReader(`{"title":"Go考核","duration_minutes":60}`)),
		httptest.NewRequest(http.MethodPost, "/hrbp/exam/4/edit/", strings.NewReader(`{"title":"高级Go考核","duration_minutes":90}`)),
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, request)
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":0`) {
			t.Fatalf("legacy management action %s: %d %s", request.URL.Path, response.Code, response.Body.String())
		}
	}
	if store.position.Title != "Go工程师" || store.updated.Title != "资深Go工程师" || store.updatedExam.Title != "高级Go考核" {
		t.Fatalf("legacy handlers not delegated: %#v %#v %#v", store.position, store.updated, store.updatedExam)
	}
}

func TestHandlerExposesPositionDetailEndpoint(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/positions/1/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "resume_count") {
		t.Fatalf("position detail endpoint must be available: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerUpdatesPositionAtDetailEndpoint(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/positions/1/", strings.NewReader(`{"title":"资深 Go 工程师","department_id":1,"location":"上海","description":"负责服务端","requirements":"五年经验"}`)))
	if response.Code != http.StatusOK || store.updated.Title != "资深 Go 工程师" {
		t.Fatalf("position update must persist: %d %s %#v", response.Code, response.Body.String(), store.updated)
	}
}

func TestHandlerExposesResumeReportEndpoint(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/resumes/2/report/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "match_score") {
		t.Fatalf("resume report endpoint must be available: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerExposesExamDetailEndpoint(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/exams/4/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "questions") {
		t.Fatalf("exam detail endpoint must include questions: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerUpdatesExamAtDetailEndpoint(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/exams/4/", strings.NewReader(`{"title":"高级 Go 考核","duration_minutes":90}`)))
	if response.Code != http.StatusOK || store.updatedExam.Title != "高级 Go 考核" {
		t.Fatalf("exam update must persist: %d %s %#v", response.Code, response.Body.String(), store.updatedExam)
	}
}

func TestHandlerExposesQuestionBankGroups(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/question-banks/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "question_count") {
		t.Fatalf("question bank endpoint must expose group counts: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerPreviewsAutomaticExamGeneration(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/auto-rules/7/preview/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "available_questions") {
		t.Fatalf("generation preview must show selection capacity: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerCreatesQuestionForExam(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/hrbp/api/questions/", strings.NewReader(`{"exam_id":4,"question_type":"single","content":"Go 的并发模型？","correct_answer":"A"}`)))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "question_type") {
		t.Fatalf("question creation endpoint must return question: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerExposesPipelineConfiguration(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/config/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "exec_mode") {
		t.Fatalf("pipeline configuration endpoint must be available: %d %s", response.Code, response.Body.String())
	}
}

func TestHandlerListsCandidateExamResults(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/hrbp/api/exams/4/results/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), "李四") {
		t.Fatalf("exam results endpoint must list candidates: %d %s", response.Code, response.Body.String())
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
