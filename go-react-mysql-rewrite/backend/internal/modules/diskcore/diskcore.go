package diskcore

import (
	"context"
	"net/http"
)

type Folder struct {
	ID        int64  `json:"id"`
	Name      string `json:"name"`
	ParentID  *int64 `json:"parent_id"`
	UpdatedAt string `json:"updated_at"`
}
type File struct {
	ID        int64  `json:"id"`
	Name      string `json:"name"`
	FileType  string `json:"file_type"`
	FileSize  int64  `json:"file_size"`
	UpdatedAt string `json:"updated_at"`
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
type Store interface {
	List(context.Context, int64, *int64, string) (Listing, error)
	CreateFolder(context.Context, int64, FolderInput) (Folder, error)
	Upload(context.Context, int64, UploadInput) (File, error)
	MoveFile(context.Context, int64, int64, *int64) error
	MoveFolder(context.Context, int64, int64, *int64) error
	DeleteFile(context.Context, int64, int64) error
	DeleteFolder(context.Context, int64, int64) error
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
