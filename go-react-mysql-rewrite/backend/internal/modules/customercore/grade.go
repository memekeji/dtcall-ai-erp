package customercore

import "context"

type Grade = Source
type GradeInput = SourceInput

type GradeStore interface {
	List(context.Context, string) ([]Grade, int, error)
	Create(context.Context, GradeInput) (Grade, error)
	Update(context.Context, int64, GradeInput) error
	Toggle(context.Context, int64) (Grade, error)
	Delete(context.Context, int64) error
}

type GradeHandler struct{ store GradeStore }

func NewGradeHandler(store GradeStore) GradeHandler { return GradeHandler{store: store} }
