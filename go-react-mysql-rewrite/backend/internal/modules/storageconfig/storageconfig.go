package storageconfig

import (
	"context"
	"net/http"
	"time"
)

type StorageConfig struct {
	ID                int64      `json:"id"`
	Name              string     `json:"name"`
	StorageType       string     `json:"storage_type"`
	Default           bool       `json:"is_default"`
	SyncLocal         bool       `json:"sync_to_local"`
	AccessKey         string     `json:"access_key"`
	SecretKey         string     `json:"secret_key"`
	BucketName        string     `json:"bucket_name"`
	Endpoint          string     `json:"endpoint"`
	Region            string     `json:"region"`
	Domain            string     `json:"domain"`
	BasePath          string     `json:"base_path"`
	NASHost           string     `json:"nas_host"`
	NASPort           int        `json:"nas_port"`
	NASSharePath      string     `json:"nas_share_path"`
	WebDAVURL         string     `json:"webdav_url"`
	WebDAVUsername    string     `json:"webdav_username"`
	WebDAVPassword    string     `json:"webdav_password"`
	LocalPath         string     `json:"local_path"`
	MaxFileSize       int64      `json:"max_file_size"`
	AllowedExtensions string     `json:"allowed_extensions"`
	Status            string     `json:"status"`
	LastTestTime      *time.Time `json:"last_test_time,omitempty"`
	LastError         string     `json:"last_error"`
	Description       string     `json:"description"`
}
type Store interface {
	List(context.Context) ([]StorageConfig, error)
	Save(context.Context, StorageConfig) (StorageConfig, error)
	SetDefault(context.Context, int64) error
	SetStatus(context.Context, int64, string) error
	Delete(context.Context, int64) error
}
type TestResultStore interface {
	Get(context.Context, int64) (StorageConfig, error)
	RecordTest(context.Context, int64, string, string) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
