package backupcore

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var errNotFound = errors.New("backup not found")

type Backup struct {
	ID                 int64      `json:"id"`
	Name               string     `json:"name"`
	BackupType         string     `json:"backup_type"`
	FilePath           string     `json:"file_path"`
	FileSize           int64      `json:"file_size"`
	Checksum           string     `json:"checksum_sha256"`
	Status             string     `json:"status"`
	VerificationStatus string     `json:"verification_status"`
	ErrorMessage       string     `json:"error_message"`
	Description        string     `json:"description"`
	CompletedAt        *time.Time `json:"completed_at,omitempty"`
	LastDrillAt        *time.Time `json:"last_drill_at,omitempty"`
	DrillStatus        string     `json:"drill_status"`
	DrillMessage       string     `json:"drill_message"`
	CreatedAt          *time.Time `json:"created_at,omitempty"`
}
type Policy struct {
	ID          int64  `json:"id"`
	Name        string `json:"name"`
	Active      bool   `json:"is_active"`
	Interval    string `json:"interval"`
	Hour        int    `json:"hour"`
	Minute      int    `json:"minute"`
	WeekDay     int    `json:"week_day"`
	MonthDay    int    `json:"month_day"`
	KeepCount   int    `json:"keep_count"`
	BackupType  string `json:"backup_type"`
	Description string `json:"description"`
}
type Store interface {
	List(context.Context) ([]Backup, error)
	Get(context.Context, int64) (Backup, error)
	Create(context.Context, Backup) (Backup, error)
	UpdateCheck(context.Context, Backup) error
	Delete(context.Context, int64) error
	ListPolicies(context.Context) ([]Policy, error)
	SavePolicy(context.Context, Policy) (Policy, error)
	DeletePolicy(context.Context, int64) error
	TogglePolicy(context.Context, int64, bool) (Policy, error)
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
