package hrbp

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
)

const (
	PositionDraft         = "draft"
	PositionPublished     = "published"
	StageResumeReceived   = "resume_received"
	StageHRReview         = "hr_review"
	StageContactInterview = "contact_interview"
	StageInterview        = "interview"
	StageInterviewResult  = "interview_result"
	StageOnlineExam       = "online_exam"
	StageExamReview       = "exam_review"
	StageOffer            = "offer"
	StageOnboarding       = "onboarding"
	StageCompleted        = "completed"
	StageRejected         = "rejected"
	ResultPending         = "pending"
	ResultPassed          = "passed"
	ResultRejected        = "rejected"
	InterviewPending      = "pending"
	InterviewSent         = "sent"
	ExamAssigned          = "assigned"
	ExamPassed            = "passed"
	ExamFailed            = "failed"
)

type Dashboard struct {
	OpenPositions      int `json:"open_positions"`
	TotalCandidates    int `json:"total_candidates"`
	PendingReviews     int `json:"pending_reviews"`
	Interviews         int `json:"interviews"`
	PendingExamReviews int `json:"pending_exam_reviews"`
	OnboardingCount    int `json:"onboarding_count"`
}
type Position struct {
	ID             int64  `json:"id"`
	Title          string `json:"title"`
	DepartmentID   int64  `json:"department_id"`
	DepartmentName string `json:"department_name"`
	WorkType       string `json:"work_type"`
	Location       string `json:"location"`
	Headcount      int    `json:"headcount"`
	Description    string `json:"description"`
	Requirements   string `json:"requirements"`
	Status         string `json:"status"`
}
type PositionInput struct {
	Title        string `json:"title"`
	DepartmentID int64  `json:"department_id"`
	WorkType     string `json:"work_type"`
	Location     string `json:"location"`
	Headcount    int    `json:"headcount"`
	Description  string `json:"description"`
	Requirements string `json:"requirements"`
}
type PositionDetail struct {
	Position
	ResumeCount    int `json:"resume_count"`
	PendingCount   int `json:"pending_count"`
	CompletedCount int `json:"completed_count"`
}
type CandidateInput struct {
	PositionID    int64  `json:"position_id"`
	CandidateName string `json:"candidate_name"`
	Phone         string `json:"phone"`
	Email         string `json:"email"`
	FileName      string `json:"file_name"`
	FilePath      string `json:"file_path"`
	FileType      string `json:"file_type"`
	FileSize      int64  `json:"file_size"`
}
type Resume struct {
	ID            int64  `json:"id"`
	PositionID    int64  `json:"position_id"`
	CandidateName string `json:"candidate_name"`
	Phone         string `json:"candidate_phone"`
	Email         string `json:"candidate_email"`
	FileType      string `json:"file_type"`
	FilePath      string `json:"file_path"`
	FileName      string `json:"file_name"`
	FileSize      int64  `json:"file_size"`
	Status        string `json:"status"`
	SubmittedAt   string `json:"submitted_at"`
	ErrorMessage  string `json:"error_message"`
}
type ResumeReport struct {
	Resume
	MatchScore              string `json:"match_score"`
	MatchLevel              string `json:"match_level"`
	ExtractedName           string `json:"extracted_name"`
	ExtractedPhone          string `json:"extracted_phone"`
	ExtractedEmail          string `json:"extracted_email"`
	ExtractedEducation      string `json:"extracted_education"`
	ExtractedExperience     int    `json:"extracted_experience_years"`
	ExtractedSkills         string `json:"extracted_skills"`
	ExtractedWorkExperience string `json:"extracted_work_experience"`
	StrengthAnalysis        string `json:"strength_analysis"`
	WeaknessAnalysis        string `json:"weakness_analysis"`
	SkillMatchDetail        string `json:"skill_match_detail"`
	ExperienceMatchDetail   string `json:"experience_match_detail"`
	EducationMatchDetail    string `json:"education_match_detail"`
	ComprehensiveEvaluation string `json:"comprehensive_evaluation"`
	Recommendation          string `json:"recommendation"`
}
type Pipeline struct {
	ID             int64  `json:"id"`
	ResumeID       int64  `json:"resume_id"`
	PositionID     int64  `json:"position_id"`
	PositionTitle  string `json:"position_title"`
	CandidateName  string `json:"candidate_name"`
	CandidatePhone string `json:"candidate_phone"`
	CandidateEmail string `json:"candidate_email"`
	CurrentStage   string `json:"current_stage"`
	StageResult    string `json:"stage_result"`
	ReviewerID     int64  `json:"reviewer_id"`
	HRComment      string `json:"hr_comment"`
	OverallScore   string `json:"overall_score"`
	Active         bool   `json:"active"`
	CreatedAt      string `json:"created_at"`
}
type Interview struct {
	ID               int64  `json:"id"`
	PipelineID       int64  `json:"pipeline_id"`
	CandidateName    string `json:"candidate_name"`
	ContactInfo      string `json:"contact_info"`
	NotificationType string `json:"notification_type"`
	InterviewType    string `json:"interview_type"`
	InterviewTime    string `json:"interview_time"`
	Location         string `json:"location"`
	Message          string `json:"message"`
	Status           string `json:"status"`
	ExternalID       string `json:"external_id"`
}
type InterviewInput struct {
	PipelineID       int64  `json:"pipeline_id"`
	NotificationType string `json:"notification_type"`
	InterviewType    string `json:"interview_type"`
	InterviewTime    string `json:"interview_time"`
	Location         string `json:"location"`
	Message          string `json:"message"`
}
type Notification struct {
	InterviewID, PipelineID           int64
	Recipient, Channel, Subject, Body string
}
type Exam struct {
	ID              int64  `json:"id"`
	Title           string `json:"title"`
	ExamType        string `json:"exam_type"`
	Difficulty      string `json:"difficulty"`
	Description     string `json:"description"`
	DurationMinutes int    `json:"duration_minutes"`
	PassingScore    string `json:"passing_score"`
	Active          bool   `json:"active"`
	CandidateCount  int    `json:"candidate_count"`
}
type ExamInput struct {
	Title           string `json:"title"`
	ExamType        string `json:"exam_type"`
	Difficulty      string `json:"difficulty"`
	Description     string `json:"description"`
	DurationMinutes int    `json:"duration_minutes"`
	PassingScore    string `json:"passing_score"`
	Active          *bool  `json:"active"`
}
type ExamQuestion struct {
	ID            int64           `json:"id"`
	ExamID        int64           `json:"exam_id"`
	BankGroupID   int64           `json:"bank_group_id"`
	QuestionType  string          `json:"question_type"`
	Content       string          `json:"content"`
	Options       json.RawMessage `json:"options"`
	CorrectAnswer string          `json:"correct_answer"`
	Score         string          `json:"score"`
	SortOrder     int             `json:"sort_order"`
	Tags          json.RawMessage `json:"tags"`
}
type ExamQuestionInput struct {
	ExamID        int64           `json:"exam_id"`
	BankGroupID   int64           `json:"bank_group_id"`
	QuestionType  string          `json:"question_type"`
	Content       string          `json:"content"`
	Options       json.RawMessage `json:"options"`
	CorrectAnswer string          `json:"correct_answer"`
	Score         string          `json:"score"`
	SortOrder     int             `json:"sort_order"`
	Tags          json.RawMessage `json:"tags"`
}
type ExamDetail struct {
	Exam
	Questions []ExamQuestion `json:"questions"`
}
type QuestionBankGroup struct {
	ID            int64    `json:"id"`
	Name          string   `json:"name"`
	PositionID    int64    `json:"position_id"`
	PositionTitle string   `json:"position_title"`
	FunctionTags  []string `json:"function_tags"`
	Difficulty    string   `json:"difficulty"`
	Tags          []string `json:"tags"`
	Description   string   `json:"description"`
	Active        bool     `json:"is_active"`
	QuestionCount int      `json:"question_count"`
}
type QuestionBankInput struct {
	Name         string   `json:"name"`
	PositionID   int64    `json:"position_id"`
	FunctionTags []string `json:"function_tags"`
	Difficulty   string   `json:"difficulty"`
	Tags         []string `json:"tags"`
	Description  string   `json:"description"`
	Active       *bool    `json:"is_active"`
}
type AutoGenerationRule struct {
	ID                       int64           `json:"id"`
	Name                     string          `json:"name"`
	Description              string          `json:"description"`
	BankGroupIDs             []int64         `json:"bank_group_ids"`
	TotalQuestions           int             `json:"total_questions"`
	TotalScore               string          `json:"total_score"`
	DifficultyDistribution   json.RawMessage `json:"difficulty_distribution"`
	QuestionTypeDistribution json.RawMessage `json:"question_type_distribution"`
	TagRequirements          json.RawMessage `json:"tag_requirements"`
	PositionFilterID         int64           `json:"position_filter_id"`
	Status                   string          `json:"status"`
}
type AutoGenerationRuleInput struct {
	Name                     string          `json:"name"`
	Description              string          `json:"description"`
	BankGroupIDs             []int64         `json:"bank_group_ids"`
	TotalQuestions           int             `json:"total_questions"`
	TotalScore               string          `json:"total_score"`
	DifficultyDistribution   json.RawMessage `json:"difficulty_distribution"`
	QuestionTypeDistribution json.RawMessage `json:"question_type_distribution"`
	TagRequirements          json.RawMessage `json:"tag_requirements"`
	PositionFilterID         int64           `json:"position_filter_id"`
	Status                   string          `json:"status"`
}
type GenerationPreview struct {
	RuleID             int64          `json:"rule_id"`
	AvailableQuestions int            `json:"available_questions"`
	SelectedQuestions  []ExamQuestion `json:"selected_questions"`
	Shortage           int            `json:"shortage"`
}
type GeneratedExam struct {
	ExamID        int64 `json:"exam_id"`
	QuestionCount int   `json:"question_count"`
}
type PipelineConfig struct {
	Stage       string `json:"stage"`
	StageName   string `json:"stage_name"`
	ExecMode    string `json:"exec_mode"`
	SortOrder   int    `json:"sort_order"`
	Enabled     bool   `json:"is_enabled"`
	Description string `json:"description"`
}
type CandidateExam struct {
	ID            int64  `json:"id"`
	PipelineID    int64  `json:"pipeline_id"`
	ExamID        int64  `json:"exam_id"`
	CandidateName string `json:"candidate_name"`
	ExamTitle     string `json:"exam_title"`
	Status        string `json:"status"`
	HRScore       string `json:"hr_score"`
	HRFeedback    string `json:"hr_feedback"`
	ExamLink      string `json:"exam_link"`
}
type Onboarding struct {
	ID            int64  `json:"id"`
	PipelineID    int64  `json:"pipeline_id"`
	CandidateName string `json:"candidate_name"`
	PositionTitle string `json:"position_title"`
	Status        string `json:"status"`
	ExpectedDate  string `json:"expected_date"`
	ActualDate    string `json:"actual_date"`
	SalaryOffered string `json:"salary_offered"`
	Remarks       string `json:"remarks"`
}
type OnboardingInput struct {
	PipelineID    int64  `json:"pipeline_id"`
	Status        string `json:"status"`
	ExpectedDate  string `json:"expected_date"`
	ActualDate    string `json:"actual_date"`
	SalaryOffered string `json:"salary_offered"`
	Remarks       string `json:"remarks"`
	Complete      bool   `json:"complete"`
}

type Store interface {
	Dashboard(context.Context) (Dashboard, error)
	ListPositions(context.Context) ([]Position, error)
	GetPosition(context.Context, int64) (PositionDetail, error)
	CreatePosition(context.Context, PositionInput, int64) (Position, error)
	UpdatePosition(context.Context, int64, PositionInput) (PositionDetail, error)
	ListPipelines(context.Context, string) ([]Pipeline, error)
	CreateCandidate(context.Context, CandidateInput, int64) (Pipeline, error)
	ListResumes(context.Context, int64, string) ([]Resume, error)
	GetResumeReport(context.Context, int64) (ResumeReport, error)
	ReviewPipeline(context.Context, int64, string, string, int64) (Pipeline, error)
	AdvancePipeline(context.Context, int64, string, int64) (Pipeline, error)
	ListInterviews(context.Context) ([]Interview, error)
	CreateInterview(context.Context, InterviewInput, int64) (Interview, error)
	MarkInterviewSent(context.Context, int64, string) (Interview, error)
	ListExams(context.Context) ([]Exam, error)
	GetExamDetail(context.Context, int64) (ExamDetail, error)
	CreateExam(context.Context, ExamInput, int64) (Exam, error)
	UpdateExam(context.Context, int64, ExamInput) (ExamDetail, error)
	CreateQuestion(context.Context, ExamQuestionInput) (ExamQuestion, error)
	UpdateQuestion(context.Context, int64, ExamQuestionInput) (ExamQuestion, error)
	DeleteQuestion(context.Context, int64) error
	ListQuestionBanks(context.Context) ([]QuestionBankGroup, error)
	CreateQuestionBank(context.Context, QuestionBankInput, int64) (QuestionBankGroup, error)
	UpdateQuestionBank(context.Context, int64, QuestionBankInput) (QuestionBankGroup, error)
	DeleteQuestionBank(context.Context, int64) error
	ListAutoGenerationRules(context.Context) ([]AutoGenerationRule, error)
	CreateAutoGenerationRule(context.Context, AutoGenerationRuleInput, int64) (AutoGenerationRule, error)
	UpdateAutoGenerationRule(context.Context, int64, AutoGenerationRuleInput) (AutoGenerationRule, error)
	PreviewAutoGeneration(context.Context, int64) (GenerationPreview, error)
	ExecuteAutoGeneration(context.Context, int64, string, int64) (GeneratedExam, error)
	ListPipelineConfigs(context.Context) ([]PipelineConfig, error)
	UpdatePipelineConfig(context.Context, string, string, bool) (PipelineConfig, error)
	AssignExam(context.Context, int64, int64, int64) (CandidateExam, error)
	ReviewCandidateExam(context.Context, int64, string, string, string, int64) (CandidateExam, error)
	ListCandidateExams(context.Context, int64, string) ([]CandidateExam, error)
	ListOnboarding(context.Context) ([]Onboarding, error)
	SaveOnboarding(context.Context, OnboardingInput, int64) (Onboarding, error)
}
type Notifier interface {
	Send(context.Context, Notification) (string, error)
}
type AIService interface {
	AnalyzeResume(context.Context, int64) (any, error)
	GradeCandidateExam(context.Context, int64) (any, error)
}

func ValidPositionInput(input PositionInput) bool {
	return strings.TrimSpace(input.Title) != "" && input.DepartmentID > 0 && strings.TrimSpace(input.Location) != "" && strings.TrimSpace(input.Description) != "" && strings.TrimSpace(input.Requirements) != ""
}
func ValidCandidateInput(input CandidateInput) bool {
	return input.PositionID > 0 && strings.TrimSpace(input.CandidateName) != "" && strings.TrimSpace(input.FileName) != ""
}
func ValidInterviewInput(input InterviewInput) bool {
	return input.PipelineID > 0 && strings.TrimSpace(input.NotificationType) != "" && strings.TrimSpace(input.InterviewType) != "" && strings.TrimSpace(input.Message) != ""
}
func ValidExamInput(input ExamInput) bool {
	return strings.TrimSpace(input.Title) != "" && input.DurationMinutes > 0
}

func ApplyReview(p Pipeline, action, comment string, reviewerID int64) (Pipeline, error) {
	if p.CurrentStage != StageHRReview {
		return Pipeline{}, errors.New("候选人不在HR审批阶段")
	}
	if reviewerID < 1 {
		return Pipeline{}, errors.New("审批人无效")
	}
	p.ReviewerID, p.HRComment = reviewerID, strings.TrimSpace(comment)
	switch action {
	case "approve":
		p.CurrentStage, p.StageResult = StageContactInterview, ResultPassed
	case "reject":
		p.CurrentStage, p.StageResult, p.Active = StageRejected, ResultRejected, false
	default:
		return Pipeline{}, errors.New("审批操作无效")
	}
	return p, nil
}
func AdvancePipeline(p Pipeline, target string) (Pipeline, error) {
	if !p.Active {
		return Pipeline{}, errors.New("候选人流程已结束")
	}
	next := map[string]string{StageResumeReceived: StageHRReview, StageContactInterview: StageInterview, StageInterview: StageInterviewResult, StageInterviewResult: StageOnlineExam, StageOnlineExam: StageExamReview, StageExamReview: StageOffer, StageOffer: StageOnboarding, StageOnboarding: StageCompleted}
	if next[p.CurrentStage] != target {
		return Pipeline{}, errors.New("不允许跨阶段推进候选人流程")
	}
	p.CurrentStage, p.StageResult = target, ResultPending
	if target == StageCompleted {
		p.Active = false
	}
	return p, nil
}
