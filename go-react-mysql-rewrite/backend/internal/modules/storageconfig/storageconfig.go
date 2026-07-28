package storageconfig

import (
	"context"
	"net/http"
)

type StorageConfig struct {
	ID                int64  `json:"id"`
	Name              string `json:"name"`
	StorageType       string `json:"storage_type"`
	Default           bool   `json:"is_default"`
	SyncLocal         bool   `json:"sync_to_local"`
	LocalPath         string `json:"local_path"`
	MaxFileSize       int64  `json:"max_file_size"`
	AllowedExtensions string `json:"allowed_extensions"`
	Status            string `json:"status"`
	Description       string `json:"description"`
}
type Store interface {
	List(context.Context) ([]StorageConfig, error)
	Save(context.Context, StorageConfig) (StorageConfig, error)
	SetDefault(context.Context, int64) error
	SetStatus(context.Context, int64, string) error
	Delete(context.Context, int64) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
