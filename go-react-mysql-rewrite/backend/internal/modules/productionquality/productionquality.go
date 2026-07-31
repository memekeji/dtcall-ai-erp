package productionquality

import (
	"context"
	"time"
)

// QualityCheck mirrors the legacy production_quality_check record.
type QualityCheck struct {
	ID                    int64     `json:"id"`
	TaskID                int64     `json:"task_id"`
	TaskName              string    `json:"task_name"`
	CheckTime             time.Time `json:"check_time"`
	CreatedByID           int64     `json:"created_by_id"`
	CheckQuantity         float64   `json:"check_quantity"`
	QualifiedQuantity     float64   `json:"qualified_quantity"`
	DefectiveQuantity     float64   `json:"defective_quantity"`
	Result                int       `json:"result"`
	DefectDescription     string    `json:"defect_description"`
	ImprovementSuggestion string    `json:"improvement_suggestion"`
	QualifiedRate         float64   `json:"qualified_rate"`
}

type Input struct {
	TaskID                int64     `json:"task_id"`
	CheckTime             time.Time `json:"check_time"`
	CreatedByID           int64     `json:"created_by_id"`
	CheckQuantity         float64   `json:"check_quantity"`
	QualifiedQuantity     float64   `json:"qualified_quantity"`
	DefectiveQuantity     float64   `json:"defective_quantity"`
	Result                int       `json:"result"`
	DefectDescription     string    `json:"defect_description"`
	ImprovementSuggestion string    `json:"improvement_suggestion"`
}

type ListFilter struct {
	TaskID int64
	Result int
}

type Summary struct {
	Total            int64   `json:"total"`
	TotalChecked     float64 `json:"total_checked"`
	TotalQualified   float64 `json:"total_qualified"`
	PendingCount     int64   `json:"pending_count"`
	UnqualifiedCount int64   `json:"unqualified_count"`
	QualifiedRate    float64 `json:"qualified_rate"`
}

type Store interface {
	List(context.Context, ListFilter) ([]QualityCheck, error)
	Summary(context.Context, ListFilter) (Summary, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
}
