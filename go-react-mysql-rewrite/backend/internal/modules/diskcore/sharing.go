package diskcore

import (
	"context"
	"errors"
)

var ErrSharePassword = errors.New("share password required")

// ShareStore keeps the legacy sharing APIs optional for lightweight disk stores.
// The production MySQL store implements every operation below.
type ShareStore interface {
	ListShared(context.Context, int64, *int64) (Listing, error)
	ListItemShares(context.Context, int64, string, int64) ([]Share, error)
	CreateShare(context.Context, int64, ShareInput) (Share, error)
	ManageShare(context.Context, int64, int64, string) error
	GetExternalShare(context.Context, string) (Share, error)
	AuthorizeExternalShare(context.Context, string, string, string, string) (Share, error)
	ListShareFolder(context.Context, Share, *int64) (Listing, error)
	DownloadShareFile(context.Context, Share, int64, bool) (File, error)
	RecordShareDownload(context.Context, Share, int64) error
	RecordShareAction(context.Context, Share, string) (bool, error)
	SetPublic(context.Context, int64, string, int64, bool) error
	SetUserPermissions(context.Context, int64, string, int64, []PermissionInput) error
	RemoveUserPermission(context.Context, int64, string, int64, int64) error
	ListPermissionUsers(context.Context, int64, string, int64) ([]PermissionUser, error)
	ListDepartmentUsers(context.Context, int64) ([]PermissionUser, error)
	SetDepartmentPermissions(context.Context, int64, string, int64, []PermissionInput) error
	RemoveDepartmentPermission(context.Context, int64, string, int64, int64) error
	ListPermissionDepartments(context.Context, int64, string, int64) ([]PermissionDepartment, error)
}

func (h Handler) sharing() (ShareStore, bool) {
	s, ok := h.store.(ShareStore)
	return s, ok
}
