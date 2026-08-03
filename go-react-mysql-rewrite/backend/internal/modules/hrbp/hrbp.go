package hrbp

import (
	"context"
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
type CandidateInput struct {
	PositionID    int64  `json:"position_id"`
	CandidateName string `json:"candidate_name"`
	Phone         string `json:"phone"`
	Email         string `json:"email"`
	FileName      string `json:"file_name"`
	FilePath      string `json:"file_path"`
	FileType      string `json:"file_type"`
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
	CreatePosition(context.Context, PositionInput, int64) (Position, error)
	ListPipelines(context.Context, string) ([]Pipeline, error)
	CreateCandidate(context.Context, CandidateInput, int64) (Pipeline, error)
	ReviewPipeline(context.Context, int64, string, string, int64) (Pipeline, error)
	AdvancePipeline(context.Context, int64, string, int64) (Pipeline, error)
	ListInterviews(context.Context) ([]Interview, error)
	CreateInterview(context.Context, InterviewInput, int64) (Interview, error)
	MarkInterviewSent(context.Context, int64, string) (Interview, error)
	ListExams(context.Context) ([]Exam, error)
	CreateExam(context.Context, ExamInput, int64) (Exam, error)
	AssignExam(context.Context, int64, int64, int64) (CandidateExam, error)
	ReviewCandidateExam(context.Context, int64, string, string, string, int64) (CandidateExam, error)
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
