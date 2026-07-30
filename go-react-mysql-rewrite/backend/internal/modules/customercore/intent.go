package customercore

import "context"

type Intent struct {
	ID         int64  `json:"id"`
	Name       string `json:"name"`
	Sort       int    `json:"sort"`
	Status     int    `json:"status"`
	CreateTime string `json:"create_time"`
}
type IntentInput struct {
	Name   string
	Sort   int
	Status int
}
type SortUpdate struct {
	ID   int64 `json:"id"`
	Sort int   `json:"sort"`
}
type IntentStore interface {
	List(context.Context, string) ([]Intent, int, error)
	Create(context.Context, IntentInput) (Intent, error)
	Update(context.Context, int64, IntentInput) error
	Toggle(context.Context, int64) (Intent, error)
	Delete(context.Context, int64) error
	UpdateSort(context.Context, SortUpdate) error
	BatchUpdateSort(context.Context, []SortUpdate) error
}
type IntentHandler struct{ store IntentStore }

func NewIntentHandler(store IntentStore) IntentHandler { return IntentHandler{store: store} }
