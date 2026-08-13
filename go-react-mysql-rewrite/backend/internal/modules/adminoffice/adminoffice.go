// Package adminoffice preserves the legacy /system/admin_office/ workflow APIs.
package adminoffice

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var (
	ErrNotFound = errors.New("admin office record not found")
	ErrConflict = errors.New("meeting room reservation conflicts")
)

type Room struct {
	ID            int64  `json:"id"`
	Name          string `json:"name"`
	Code          string `json:"code"`
	Location      string `json:"location"`
	Capacity      int    `json:"capacity"`
	HasProjector  bool   `json:"has_projector"`
	HasWhiteboard bool   `json:"has_whiteboard"`
	HasTV         bool   `json:"has_tv"`
	HasPhone      bool   `json:"has_phone"`
	HasWiFi       bool   `json:"has_wifi"`
	Equipment     string `json:"equipment_list"`
	Description   string `json:"description"`
	Status        string `json:"status"`
}
type Reservation struct {
	ID            int64     `json:"id"`
	RoomID        int64     `json:"meeting_room_id"`
	RoomName      string    `json:"meeting_room_name"`
	OrganizerID   int64     `json:"organizer_id"`
	OrganizerName string    `json:"organizer_name"`
	Title         string    `json:"title"`
	StartTime     time.Time `json:"start_time"`
	EndTime       time.Time `json:"end_time"`
	AttendeeIDs   []int64   `json:"attendee_ids"`
	Description   string    `json:"description"`
	Status        string    `json:"status"`
	ApproverID    int64     `json:"approver_id"`
}
type ReservationInput struct {
	ID, RoomID         int64
	Title              string
	StartTime, EndTime time.Time
	AttendeeIDs        []int64
	Description        string
}
type Seal struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	SealType    string `json:"seal_type"`
	KeeperID    int64  `json:"keeper_id"`
	KeeperName  string `json:"keeper_name"`
	Location    string `json:"location"`
	Description string `json:"description"`
	Active      bool   `json:"is_active"`
}
type SealApplication struct {
	ID, SealID     int64
	SealName       string `json:"seal_name"`
	ApplicantID    int64  `json:"applicant_id"`
	ApplicantName  string `json:"applicant_name"`
	Purpose        string `json:"purpose"`
	DocumentTitle  string `json:"document_title"`
	UseDate        string `json:"use_date"`
	Copies         int    `json:"copies"`
	Status         string `json:"status"`
	ApproverID     int64  `json:"approver_id"`
	ApproveComment string `json:"approve_comment"`
}
type SealApplicationInput struct {
	ID, SealID                      int64
	Purpose, DocumentTitle, UseDate string
	Copies                          int
}
type DocumentCategory struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	Code        string `json:"code"`
	Description string `json:"description"`
	Active      bool   `json:"is_active"`
}
type Document struct {
	ID            int64  `json:"id"`
	Title         string `json:"title"`
	Number        string `json:"document_number"`
	CategoryID    int64  `json:"category_id"`
	CategoryName  string `json:"category_name"`
	Content       string `json:"content"`
	Summary       string `json:"summary"`
	AuthorID      int64  `json:"author_id"`
	Status        string `json:"status"`
	Urgency       string `json:"urgency"`
	SecurityLevel string `json:"security_level"`
	Attachments   string `json:"attachments"`
	ReviewerID    int64  `json:"current_reviewer_id"`
	ReviewComment string `json:"review_comment"`
}
type DocumentInput struct {
	ID, CategoryID, ReviewerID                                           int64
	Title, Number, Content, Summary, Urgency, SecurityLevel, Attachments string
}

type Store interface {
	ListRooms(context.Context) ([]Room, error)
	SaveRoom(context.Context, Room) (Room, error)
	DeleteRoom(context.Context, int64) error
	ListReservations(context.Context, int64, bool) ([]Reservation, error)
	SaveReservation(context.Context, int64, ReservationInput) (Reservation, error)
	DeleteReservation(context.Context, int64, int64, bool) error
	DecideReservation(context.Context, int64, int64, string) (Reservation, error)
	ListSeals(context.Context) ([]Seal, error)
	SaveSeal(context.Context, Seal) (Seal, error)
	DeleteSeal(context.Context, int64) error
	ListSealApplications(context.Context, int64, bool) ([]SealApplication, error)
	SaveSealApplication(context.Context, int64, SealApplicationInput) (SealApplication, error)
	DeleteSealApplication(context.Context, int64, int64, bool) error
	DecideSealApplication(context.Context, int64, int64, string, string) (SealApplication, error)
	ListCategories(context.Context) ([]DocumentCategory, error)
	SaveCategory(context.Context, DocumentCategory) (DocumentCategory, error)
	DeleteCategory(context.Context, int64) error
	ListDocuments(context.Context, int64, bool) ([]Document, error)
	GetDocument(context.Context, int64, int64, bool) (Document, error)
	SaveDocument(context.Context, int64, DocumentInput) (Document, error)
	DeleteDocument(context.Context, int64, int64, bool) error
	DecideDocument(context.Context, int64, int64, string, string) (Document, error)
}
type CurrentUser func(*http.Request) (int64, bool)
type IsAdmin func(*http.Request) bool
type Handler struct {
	store       Store
	currentUser CurrentUser
	isAdmin     IsAdmin
}
type Option func(*Handler)

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func WithIsAdmin(value IsAdmin) Option         { return func(h *Handler) { h.isAdmin = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
