package meetingminutes

import (
	"context"
	"net/http"
)

type Minute struct {
	ID            int64  `json:"id"`
	Title         string `json:"title"`
	MeetingType   string `json:"meeting_type"`
	MeetingDate   string `json:"meeting_date"`
	Location      string `json:"location"`
	Host          string `json:"host"`
	Attendees     string `json:"attendees"`
	Content       string `json:"content"`
	Decisions     string `json:"decisions"`
	ActionItems   string `json:"action_items"`
	Attachments   string `json:"attachments"`
	Public        bool   `json:"is_public"`
	OwnerID       int64  `json:"user_id"`
	RecorderName  string `json:"recorder_name"`
	MeetingRecord int64  `json:"meeting_record_id"`
}

type Input struct {
	Title, MeetingType, MeetingDate, Location, Host, Attendees, Content, Decisions, ActionItems, Attachments string
	Public                                                                                                   bool
	MeetingRecord                                                                                            int64
}
type Filter struct{ Search, MeetingType, DateFrom, DateTo string }
type Store interface {
	List(context.Context, int64, Filter) ([]Minute, int, error)
	Detail(context.Context, int64, int64) (Minute, error)
	Document(context.Context, int64) (Minute, error)
	Create(context.Context, int64, Input) (Minute, error)
	Update(context.Context, int64, int64, Input) error
	Delete(context.Context, int64, int64) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	authorizer  Authorizer
	currentUser CurrentUser
	preview     PreviewConfig
}
type Option func(*Handler)

func WithAuthorizer(value Authorizer) Option       { return func(h *Handler) { h.authorizer = value } }
func WithCurrentUser(value CurrentUser) Option     { return func(h *Handler) { h.currentUser = value } }
func WithPreviewConfig(value PreviewConfig) Option { return func(h *Handler) { h.preview = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
