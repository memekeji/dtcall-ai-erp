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
	FilePath     string `json:"-"`
	Owner        string `json:"owner,omitempty"`
}

type Share struct {
	ID              int64  `json:"id"`
	ShareType       string `json:"share_type"`
	FileID          *int64 `json:"file_id,omitempty"`
	FolderID        *int64 `json:"folder_id,omitempty"`
	ShareCode       string `json:"share_code"`
	ExpireTime      string `json:"expire_time,omitempty"`
	PermissionType  string `json:"permission_type"`
	AllowDownload   bool   `json:"allow_download"`
	AllowPreview    bool   `json:"allow_preview"`
	AllowCopy       bool   `json:"allow_copy"`
	AllowScreenshot bool   `json:"allow_screenshot"`
	AccessLimit     int64  `json:"access_limit"`
	AccessCount     int64  `json:"access_count"`
	DownloadLimit   int64  `json:"download_limit"`
	DownloadCount   int64  `json:"download_count"`
	IsActive        bool   `json:"is_active"`
	ItemName        string `json:"item_name,omitempty"`
	NeedPassword    bool   `json:"need_password,omitempty"`
}

type ShareInput struct {
	ID              *int64
	ShareType       string
	ItemID          int64
	Password        string
	ExpireDays      int
	KeepExpireTime  bool
	KeepPassword    bool
	PermissionType  string
	AllowDownload   bool
	AllowPreview    bool
	AllowCopy       bool
	AllowScreenshot bool
	AccessLimit     int64
	DownloadLimit   int64
	IsActive        bool
}

type PermissionInput struct {
	ID    int64 `json:"id"`
	Level int   `json:"permission_level"`
}

type PermissionUser struct {
	ID              int64  `json:"id"`
	Username        string `json:"username"`
	Name            string `json:"name"`
	DepartmentID    int64  `json:"-"`
	Department      string `json:"-"`
	PermissionLevel int    `json:"permission_level"`
}

type PermissionDepartment struct {
	ID              int64  `json:"id"`
	Name            string `json:"name"`
	PermissionLevel int    `json:"permission_level"`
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

// PreviewStore is intentionally separate from Store so lightweight disk stores
// can continue to serve file listings without exposing file-system paths.
type PreviewStore interface {
	PreviewFile(context.Context, int64, int64) (File, error)
}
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
