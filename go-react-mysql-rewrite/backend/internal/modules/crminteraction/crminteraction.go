package crminteraction

import (
	"context"
	"net/http"
	"time"
)

type Contact struct {
	ID            int64  `json:"id"`
	CustomerID    int64  `json:"customer_id"`
	ContactPerson string `json:"contact_person"`
	Phone         string `json:"phone"`
	IsPrimary     bool   `json:"is_primary"`
	Position      string `json:"position"`
	Email         string `json:"email"`
	CreateTime    string `json:"create_time"`
}
type ContactInput struct {
	CustomerID                            int64
	ContactPerson, Phone, Position, Email string
	IsPrimary                             bool
}
type FollowRecord struct {
	ID             int64  `json:"id"`
	CustomerID     int64  `json:"customer_id"`
	FollowUserID   int64  `json:"follow_user_id"`
	CustomerName   string `json:"customer_name"`
	FollowType     string `json:"follow_type"`
	Content        string `json:"content"`
	FollowUserName string `json:"follow_user_name"`
	FollowTime     string `json:"follow_time"`
	NextFollowTime string `json:"next_follow_time"`
	CreateTime     string `json:"create_time"`
}
type FollowInput struct {
	CustomerID          int64
	FollowType, Content string
	FollowUserID        int64
	NextFollowTime      *time.Time
}
type CallRecord struct {
	ID           int64  `json:"id"`
	CustomerID   int64  `json:"customer_id"`
	CustomerName string `json:"customer_name"`
	Phone        string `json:"phone"`
	CallTime     string `json:"call_time"`
	Duration     int    `json:"duration"`
	Status       int    `json:"status"`
	CallCount    int    `json:"call_count"`
	FlowID       string `json:"flow_id"`
	Remark       string `json:"remark"`
	UpdateTime   string `json:"update_time"`
}
type CallInput struct {
	CustomerID                          int64
	Phone, CustomerName, FlowID, Remark string
	Duration, Status, CallCount         int
}

type Store interface {
	ListContacts(context.Context, int64, int64) ([]Contact, error)
	SaveContact(context.Context, int64, int64, ContactInput) (Contact, error)
	DeleteContact(context.Context, int64, int64) error
	ListFollowRecords(context.Context, int64, int64) ([]FollowRecord, error)
	SaveFollowRecord(context.Context, int64, int64, FollowInput) (FollowRecord, error)
	DeleteFollowRecord(context.Context, int64, int64) error
	ListCallRecords(context.Context, int64, int64) ([]CallRecord, error)
	SaveCallRecord(context.Context, int64, int64, CallInput) (CallRecord, error)
	UpdateCallStatus(context.Context, int64, int64, int, int) error
	DeleteCallRecord(context.Context, int64, int64) error
}
type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	currentUser CurrentUser
}
type Option func(*Handler)

func WithCurrentUser(current CurrentUser) Option {
	return func(handler *Handler) { handler.currentUser = current }
}
func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store}
	for _, option := range options {
		option(&handler)
	}
	return handler
}
