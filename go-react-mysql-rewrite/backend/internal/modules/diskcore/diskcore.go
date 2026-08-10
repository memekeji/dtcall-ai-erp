package diskcore

import (
	"context"
	"net/http"
)

type Folder struct {
	ID        int64  `json:"id"`
	Name      string `json:"name"`
	ParentID  *int64 `json:"parent_id"`
	CreatedAt string `json:"create_time,omitempty"`
	UpdatedAt string `json:"update_time"`
	DeletedAt string `json:"delete_time,omitempty"`
}
type File struct {
	ID           int64  `json:"id"`
	Name         string `json:"name"`
	OriginalName string `json:"original_name,omitempty"`
	FileType     string `json:"file_type"`
	FileSize     int64  `json:"file_size"`
	FolderID     *int64 `json:"folder_id,omitempty"`
	CreatedAt    string `json:"create_time,omitempty"`
	UpdatedAt    string `json:"update_time"`
	DeletedAt    string `json:"delete_time,omitempty"`
}
type Listing struct {
	Folders []Folder `json:"folders"`
	Files   []File   `json:"files"`
}
type FolderInput struct {
	Name     string
	ParentID *int64
}
type UploadInput struct {
	Name, OriginalName, FilePath, FileExt, FileType, MimeType string
	FolderID                                                  *int64
	Size                                                      int64
}
type SearchResult struct {
	Type         string `json:"type"`
	ID           int64  `json:"id"`
	Name         string `json:"name"`
	OriginalName string `json:"original_name,omitempty"`
	FileType     string `json:"file_type,omitempty"`
	FileSize     string `json:"file_size,omitempty"`
	Path         string `json:"path,omitempty"`
	FolderPath   string `json:"folder_path,omitempty"`
	CreatedAt    string `json:"create_time"`
	UpdatedAt    string `json:"update_time"`
}
type RecycleCounts struct {
	Files   int64
	Folders int64
}
type Store interface {
	List(context.Context, int64, *int64, string) (Listing, error)
	Search(context.Context, int64, string, string) ([]SearchResult, error)
	ListStarred(context.Context, int64) ([]File, error)
	ListRecycle(context.Context, int64) (Listing, error)
	CreateFolder(context.Context, int64, FolderInput) (Folder, error)
	Upload(context.Context, int64, UploadInput) (File, error)
	MoveFile(context.Context, int64, int64, *int64) error
	MoveFolder(context.Context, int64, int64, *int64) error
	DeleteFile(context.Context, int64, int64) error
	DeleteFolder(context.Context, int64, int64) error
	RenameFile(context.Context, int64, int64, string) (File, error)
	RenameFolder(context.Context, int64, int64, string) (Folder, error)
	RestoreFile(context.Context, int64, int64) error
	RestoreFolder(context.Context, int64, int64) error
	ToggleStar(context.Context, int64, int64) (bool, error)
	ClearRecycle(context.Context, int64) (RecycleCounts, error)
}
type CurrentUser func(*http.Request) (int64, bool)
type Handler struct {
	store       Store
	currentUser CurrentUser
	uploadRoot  string
}
type Option func(*Handler)

func WithCurrentUser(v CurrentUser) Option { return func(h *Handler) { h.currentUser = v } }
func WithUploadRoot(v string) Option       { return func(h *Handler) { h.uploadRoot = v } }
func NewHandler(s Store, opts ...Option) Handler {
	h := Handler{store: s, uploadRoot: "uploads/disk"}
	for _, o := range opts {
		o(&h)
	}
	return h
}
