package workreport

import (
	"context"
	"net/http"
)

type Report struct {
	ID                                                                                     int64 `json:"id"`
	Title, ReportType, ReportDate, Summary, CompletedWork, NextWork, Problems, Suggestions string
	Submitted                                                                              bool    `json:"is_submitted"`
	RecipientCount                                                                         int     `json:"recipient_count"`
	RecipientIDs                                                                           []int64 `json:"recipient_ids"`
}
type Input struct {
	Title, ReportType, ReportDate, Summary, CompletedWork, NextWork, Problems, Suggestions string
	Submitted                                                                              bool
	RecipientIDs                                                                           []int64
}
type Filter struct{ Search, ReportType string }
type Store interface {
	List(context.Context, int64, Filter) ([]Report, int, error)
	Detail(context.Context, int64, int64) (Report, error)
	Create(context.Context, int64, Input) (Report, error)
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
}
type Option func(*Handler)

func WithAuthorizer(v Authorizer) Option   { return func(h *Handler) { h.authorizer = v } }
func WithCurrentUser(v CurrentUser) Option { return func(h *Handler) { h.currentUser = v } }
func NewHandler(s Store, o ...Option) Handler {
	h := Handler{store: s}
	for _, f := range o {
		f(&h)
	}
	return h
}
