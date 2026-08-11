package projectcore

import (
	"context"
	"errors"
	"net/http"
)

var (
	errCommentNotFound  = errors.New("comment or project not found")
	errCommentForbidden = errors.New("comment forbidden")
)

type Project struct {
	ID              int64  `json:"id"`
	Name            string `json:"name"`
	Code            string `json:"code"`
	Description     string `json:"description"`
	CategoryID      int64  `json:"category_id"`
	CategoryName    string `json:"category_name"`
	CustomerID      int64  `json:"customer_id"`
	CustomerName    string `json:"customer_name"`
	ManagerID       int64  `json:"manager_id"`
	ManagerName     string `json:"manager_name"`
	DepartmentID    int64  `json:"department_id"`
	DepartmentName  string `json:"department_name"`
	StartDate       string `json:"start_date"`
	EndDate         string `json:"end_date"`
	Budget          string `json:"budget"`
	ActualCost      string `json:"actual_cost"`
	Status          int    `json:"status"`
	Priority        int    `json:"priority"`
	Progress        int    `json:"progress"`
	StatusDisplay   string `json:"status_display"`
	PriorityDisplay string `json:"priority_display"`
	IsOverdue       bool   `json:"is_overdue"`
	DaysRemaining   int    `json:"days_remaining"`
	TaskTotal       int    `json:"task_total"`
	TaskCompleted   int    `json:"task_completed"`
	TaskProgress    int    `json:"task_in_progress"`
	CreateTime      string `json:"create_time"`
}

type Input struct {
	Name, Code, Description, StartDate, EndDate, Budget, ActualCost string
	CategoryID, CustomerID, ManagerID, DepartmentID                 int64
	Priority, Status, Progress                                      int
	MemberIDs                                                       []int64
}

type Filter struct {
	Search                            string
	Status                            int
	CategoryID, ManagerID, CustomerID int64
	Page, Limit                       int
}

type Store interface {
	List(context.Context, int64, Filter) ([]Project, int, error)
	Detail(context.Context, int64, int64) (Project, []Member, error)
	Create(context.Context, int64, Input) (Project, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
	ListSteps(context.Context, int64, int64) ([]ProjectStep, error)
	CreateStep(context.Context, int64, int64, StepInput) (ProjectStep, error)
	UpdateStep(context.Context, int64, int64, StepInput) (ProjectStep, error)
	DeleteStep(context.Context, int64, int64) error
	ListDocuments(context.Context, int64, int64) ([]ProjectDocument, error)
	ListDocumentDatalist(context.Context, int64, DocumentFilter) ([]ProjectDocument, int, error)
	CreateDocument(context.Context, int64, int64, DocumentInput) (ProjectDocument, error)
	UpdateDocument(context.Context, int64, int64, DocumentInput) (ProjectDocument, error)
	DeleteDocument(context.Context, int64, int64) error
	GetDocument(context.Context, int64, int64) (ProjectDocument, error)
	GetDocumentByID(context.Context, int64) (ProjectDocument, error)
	GetMemberHours(context.Context, int64, int64) (MemberHoursReport, error)
	PredictRisk(context.Context, int64, int64) (map[string]any, error)
}

type Member struct {
	ID       int64  `json:"id"`
	Name     string `json:"name"`
	Username string `json:"username"`
}

type Comment struct {
	ID                 int64     `json:"id"`
	UserID             int64     `json:"user_id"`
	Username           string    `json:"username"`
	ContentType        string    `json:"content_type"`
	ContentTypeDisplay string    `json:"content_type_display"`
	ObjectID           int64     `json:"object_id"`
	Content            string    `json:"content"`
	Parent             *int64    `json:"parent"`
	ParentID           *int64    `json:"parent_id"`
	CreateTime         string    `json:"create_time"`
	UpdateTime         string    `json:"update_time"`
	Replies            []Comment `json:"replies"`
}

type CommentInput struct {
	ContentType      string  `json:"content_type"`
	ContentTypeID    int64   `json:"content_type_id"`
	ObjectID         int64   `json:"object_id"`
	Content          string  `json:"content"`
	ParentID         *int64  `json:"parent_id"`
	MentionedUserIDs []int64 `json:"mentioned_user_ids"`
}

type CommentNotification struct {
	MessageID       int64  `json:"message_id"`
	RelatedObjectID int64  `json:"related_object_id"`
	Title           string `json:"title"`
	ActionURL       string `json:"action_url"`
}

type CommentNotificationState struct {
	HasUnread   bool                 `json:"has_unread"`
	UnreadCount int                  `json:"unread_count"`
	Latest      *CommentNotification `json:"latest"`
}

type commentStore interface {
	ListComments(context.Context, int64, int64, string) ([]Comment, error)
	CreateComment(context.Context, int64, CommentInput) (Comment, error)
	UpdateComment(context.Context, int64, int64, string) (Comment, error)
	DeleteComment(context.Context, int64, int64) error
	CommentMentionCandidates(context.Context, int64, int64) ([]Member, error)
	CommentNotificationState(context.Context, int64, int64) (CommentNotificationState, error)
}

type ProjectStep struct {
	ID          int64  `json:"id"`
	ProjectID   int64  `json:"project_id"`
	Name        string `json:"name"`
	Description string `json:"description"`
	ManagerID   int64  `json:"manager_id"`
	StartDate   string `json:"start_date"`
	EndDate     string `json:"end_date"`
	Sort        int    `json:"sort"`
	IsCurrent   bool   `json:"is_current"`
	Progress    int    `json:"progress"`
	CreateTime  string `json:"create_time"`
	UpdateTime  string `json:"update_time"`
}
type StepInput struct {
	Name        string `json:"name"`
	Description string `json:"description"`
	ManagerID   int64  `json:"manager_id"`
	StartDate   string `json:"start_date"`
	EndDate     string `json:"end_date"`
	Sort        int    `json:"sort"`
	IsCurrent   bool   `json:"is_current"`
	Progress    int    `json:"progress"`
}
type ProjectDocument struct {
	ID          int64  `json:"id"`
	ProjectID   int64  `json:"project_id"`
	Title       string `json:"title"`
	Content     string `json:"content"`
	FilePath    string `json:"file_path"`
	CreatorID   int64  `json:"creator_id"`
	CreateTime  string `json:"create_time"`
	UpdateTime  string `json:"update_time"`
	ProjectName string `json:"project_name"`
	CreatorName string `json:"creator_name"`
}
type DocumentInput struct {
	Title    string `json:"title"`
	Content  string `json:"content"`
	FilePath string `json:"file_path"`
}
type DocumentFilter struct {
	ProjectID   int64
	Search      string
	Page, Limit int
}
type MemberHours struct {
	ID             int64   `json:"id"`
	Username       string  `json:"username"`
	TotalHours     float64 `json:"total_hours"`
	CompletedTasks int     `json:"completed_tasks"`
	TotalTasks     int     `json:"total_tasks"`
}
type MemberHoursReport struct {
	MemberHours []MemberHours `json:"member_hours"`
	ProjectID   int64         `json:"project_id"`
	ProjectName string        `json:"project_name"`
}

type CurrentUser func(*http.Request) (int64, bool)
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type Handler struct {
	store       Store
	currentUser CurrentUser
	authorizer  Authorizer
	mediaRoot   string
	onlyOffice  OnlyOfficeConfig
}
type OnlyOfficeConfig struct {
	Enabled                 bool
	PublicPath, TokenSecret string
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithAuthorizer(value Authorizer) Option   { return func(h *Handler) { h.authorizer = value } }
func WithMediaRoot(value string) Option        { return func(h *Handler) { h.mediaRoot = value } }
func WithOnlyOfficeConfig(value OnlyOfficeConfig) Option {
	return func(h *Handler) { h.onlyOffice = value }
}
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store, mediaRoot: "media", onlyOffice: OnlyOfficeConfig{Enabled: true}}
	for _, option := range options {
		option(&h)
	}
	return h
}
