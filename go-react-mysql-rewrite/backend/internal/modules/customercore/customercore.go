package customercore

import (
	"context"
)

type Source struct {
	ID         int64  `json:"id"`
	Title      string `json:"title"`
	Sort       int    `json:"sort"`
	Status     int    `json:"status"`
	CreateTime string `json:"create_time"`
}

type SourceInput struct {
	Title  string
	Sort   int
	Status int
}

type SourceStore interface {
	List(context.Context, string) ([]Source, int, error)
	Create(context.Context, SourceInput) (Source, error)
	Update(context.Context, int64, SourceInput) error
	Toggle(context.Context, int64) (Source, error)
	Delete(context.Context, int64) error
}

type SourceHandler struct{ store SourceStore }

func NewSourceHandler(store SourceStore) SourceHandler { return SourceHandler{store: store} }
