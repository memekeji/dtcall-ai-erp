package diskcore

import (
	"bytes"
	"context"
	"io/fs"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	listing                                            Listing
	folder                                             FolderInput
	upload                                             UploadInput
	shareCredential                                    string
	shareDownloads                                     int
	shareDownloadCharges                               int
	shareFile                                          File
	previewFile                                        File
	permissionUsers                                    []PermissionUser
	permissionDepartments                              []PermissionDepartment
	itemShares                                         []Share
	movedFile, movedFolder, deletedFile, deletedFolder int64
}

func (s *fakeStore) List(context.Context, int64, *int64, string) (Listing, error) {
	return s.listing, nil
}
func (s *fakeStore) Search(context.Context, int64, string, string) ([]SearchResult, error) {
	return []SearchResult{}, nil
}
func (s *fakeStore) ListStarred(context.Context, int64) ([]File, error) { return []File{}, nil }
func (s *fakeStore) ListRecycle(context.Context, int64) (Listing, error) {
	return Listing{Folders: []Folder{}, Files: []File{}}, nil
}
func (s *fakeStore) CreateFolder(_ context.Context, _ int64, input FolderInput) (Folder, error) {
	s.folder = input
	return Folder{ID: 5, Name: input.Name}, nil
}
func (s *fakeStore) Upload(_ context.Context, _ int64, input UploadInput) (File, error) {
	s.upload = input
	return File{ID: 8, Name: input.Name}, nil
}
func (s *fakeStore) MoveFile(_ context.Context, _ int64, id int64, _ *int64) error {
	s.movedFile = id
	return nil
}
func (s *fakeStore) MoveFolder(_ context.Context, _ int64, id int64, _ *int64) error {
	s.movedFolder = id
	return nil
}
func (s *fakeStore) DeleteFile(_ context.Context, _ int64, id int64) error {
	s.deletedFile = id
	return nil
}
func (s *fakeStore) DeleteFolder(_ context.Context, _ int64, id int64) error {
	s.deletedFolder = id
	return nil
}
func (s *fakeStore) RenameFile(_ context.Context, _ int64, id int64, name string) (File, error) {
	return File{ID: id, Name: name}, nil
}
func (s *fakeStore) RenameFolder(_ context.Context, _ int64, id int64, name string) (Folder, error) {
	return Folder{ID: id, Name: name}, nil
}
func (s *fakeStore) RestoreFile(context.Context, int64, int64) error   { return nil }
func (s *fakeStore) RestoreFolder(context.Context, int64, int64) error { return nil }
func (s *fakeStore) ToggleStar(context.Context, int64, int64) (bool, error) {
	return true, nil
}
func (s *fakeStore) ClearRecycle(context.Context, int64) (RecycleCounts, error) {
	return RecycleCounts{}, nil
}
func (s *fakeStore) PreviewFile(context.Context, int64, int64) (File, error) {
	return s.previewFile, nil
}
func (s *fakeStore) ListShared(context.Context, int64, *int64) (Listing, error) {
	return Listing{Folders: []Folder{}, Files: []File{}}, nil
}
func (s *fakeStore) CreateShare(_ context.Context, _ int64, input ShareInput) (Share, error) {
	return Share{ID: 1, ShareType: input.ShareType, ShareCode: "ABCD1234", IsActive: true}, nil
}
func (s *fakeStore) ManageShare(context.Context, int64, int64, string) error { return nil }
func (s *fakeStore) ListItemShares(context.Context, int64, string, int64) ([]Share, error) {
	return s.itemShares, nil
}
func (s *fakeStore) GetExternalShare(context.Context, string) (Share, error) {
	return Share{ID: 1, ShareCode: "ABCD1234", ShareType: "folder", IsActive: true}, nil
}

func TestShareCreateFormReturnsExistingShares(t *testing.T) {
	store := &fakeStore{itemShares: []Share{{ID: 9, ShareCode: "OLD123", ShareType: "file", IsActive: true}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/share/create/?type=file&id=4", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"existing_shares":[{"id":9`) {
		t.Fatalf("share creation response=%d %s", response.Code, response.Body.String())
	}
}
func (s *fakeStore) AuthorizeExternalShare(_ context.Context, _ string, password string, _ string, _ string) (Share, error) {
	s.shareCredential = password
	return Share{ID: 1, ShareCode: "ABCD1234", ShareType: "folder", IsActive: true}, nil
}
func (s *fakeStore) ListShareFolder(context.Context, Share, *int64) (Listing, error) {
	return Listing{Folders: []Folder{}, Files: []File{}}, nil
}

func TestDiskCoreSharePasswordCookieAuthorizesFollowupRequests(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)

	login := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/disk/share/view/ABCD1234/", strings.NewReader("password=secret"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(login, req)
	if login.Code != http.StatusOK || !strings.Contains(login.Header().Get("Set-Cookie"), "disk_share_auth_ABCD1234=sha256:") {
		t.Fatalf("expected share auth cookie, got %q", login.Header().Get("Set-Cookie"))
	}
	cookie := login.Result().Cookies()[0]
	followup := httptest.NewRecorder()
	req = httptest.NewRequest(http.MethodGet, "/disk/share/folder/?share_code=ABCD1234", nil)
	req.AddCookie(cookie)
	mux.ServeHTTP(followup, req)
	if followup.Code != http.StatusOK || !strings.HasPrefix(store.shareCredential, "sha256:") {
		t.Fatalf("follow-up did not use password cookie: %s", followup.Body.String())
	}
}
func (s *fakeStore) DownloadShareFile(context.Context, Share, int64, bool) (File, error) {
	s.shareDownloads++
	if s.shareFile.ID != 0 {
		return s.shareFile, nil
	}
	return File{ID: 4, Name: "报价单.pdf", OriginalName: "报价单.pdf", FileType: "document"}, nil
}
func (s *fakeStore) RecordShareDownload(context.Context, Share, int64) error {
	s.shareDownloadCharges++
	return nil
}
func (s *fakeStore) RecordShareAction(context.Context, Share, string) (bool, error) { return true, nil }
func (s *fakeStore) SetPublic(context.Context, int64, string, int64, bool) error    { return nil }
func (s *fakeStore) SetUserPermissions(context.Context, int64, string, int64, []PermissionInput) error {
	return nil
}
func (s *fakeStore) RemoveUserPermission(context.Context, int64, string, int64, int64) error {
	return nil
}
func (s *fakeStore) ListPermissionUsers(context.Context, int64, string, int64) ([]PermissionUser, error) {
	return s.permissionUsers, nil
}
func (s *fakeStore) ListDepartmentUsers(context.Context, int64) ([]PermissionUser, error) {
	return []PermissionUser{}, nil
}
func (s *fakeStore) SetDepartmentPermissions(context.Context, int64, string, int64, []PermissionInput) error {
	return nil
}
func (s *fakeStore) RemoveDepartmentPermission(context.Context, int64, string, int64, int64) error {
	return nil
}
func (s *fakeStore) ListPermissionDepartments(context.Context, int64, string, int64) ([]PermissionDepartment, error) {
	return s.permissionDepartments, nil
}

func TestDiskCoreRoutesListUploadFolderMoveAndDelete(t *testing.T) {
	store := &fakeStore{listing: Listing{Folders: []Folder{{ID: 2, Name: "项目资料"}}, Files: []File{{ID: 4, Name: "报价单.pdf", FileType: "document"}}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	list := httptest.NewRecorder()
	mux.ServeHTTP(list, httptest.NewRequest(http.MethodGet, "/disk/personal/data/?folder_id=2", nil))
	if list.Code != 200 || !strings.Contains(list.Body.String(), "报价单.pdf") {
		t.Fatal(list.Body.String())
	}
	folder := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/disk/folder/create/", strings.NewReader("name=合同资料&parent_id=2"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(folder, req)
	if folder.Code != 200 || store.folder.Name != "合同资料" || store.folder.ParentID == nil || *store.folder.ParentID != 2 {
		t.Fatal(folder.Body.String())
	}
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	_ = writer.WriteField("folder_id", "2")
	part, _ := writer.CreateFormFile("file", "报价单.pdf")
	_, _ = part.Write([]byte("pdf"))
	_ = writer.Close()
	uploaded := httptest.NewRecorder()
	req = httptest.NewRequest(http.MethodPost, "/disk/upload/", &body)
	req.Header.Set("Content-Type", writer.FormDataContentType())
	mux.ServeHTTP(uploaded, req)
	if uploaded.Code != 200 || store.upload.Name != "报价单.pdf" || store.upload.Size != 3 {
		t.Fatal(uploaded.Body.String())
	}
	moved := httptest.NewRecorder()
	req = httptest.NewRequest(http.MethodPost, "/disk/file/move/4/", strings.NewReader("target_folder_id=2"))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(moved, req)
	if moved.Code != 200 || store.movedFile != 4 {
		t.Fatal(moved.Body.String())
	}
	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/disk/folder/delete/2/", nil))
	if deleted.Code != 200 || store.deletedFolder != 2 {
		t.Fatal(deleted.Body.String())
	}
}

func TestDiskCoreLegacyOnlyOfficeMediaAndAIEndpoints(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "brief.txt")
	if err := os.WriteFile(path, []byte("项目交付计划\n第一阶段完成需求确认。"), 0644); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{previewFile: File{ID: 4, Name: "brief.txt", OriginalName: "brief.txt", FileType: "document", FilePath: path}}
	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(dir), WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	for _, test := range []struct{ method, path, want string }{
		{http.MethodGet, "/disk/onlyoffice/editor/4/", "onlyofficeConfigUrl"},
		{http.MethodGet, "/disk/onlyoffice/config/4/", "document"},
		{http.MethodGet, "/disk/onlyoffice/document/4/", "项目交付计划"},
		{http.MethodGet, "/disk/download/4/", "项目交付计划"},
		{http.MethodPost, "/disk/ai/analyze/4/", "summary"},
	} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(test.method, test.path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), test.want) {
			t.Fatalf("%s %s: %d %s", test.method, test.path, response.Code, response.Body.String())
		}
	}
}

func TestDiskCoreLegacyPersonalSearchRecycleAndItemRoutes(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)

	for _, tc := range []struct {
		method string
		path   string
		body   string
	}{
		{http.MethodGet, "/disk/personal/", ""},
		{http.MethodGet, "/disk/search/?q=%E6%8A%A5%E4%BB%B7", ""},
		{http.MethodGet, "/disk/starred/", ""},
		{http.MethodGet, "/disk/recycle/", ""},
		{http.MethodPost, "/disk/file/rename/4/", "name=%E6%96%B0%E6%8A%A5%E4%BB%B7"},
		{http.MethodPost, "/disk/folder/rename/2/", "name=%E5%90%88%E5%90%8C"},
		{http.MethodPost, "/disk/file/restore/4/", ""},
		{http.MethodPost, "/disk/folder/restore/2/", ""},
		{http.MethodPost, "/disk/file/star/4/", ""},
		{http.MethodPost, "/disk/recycle/clear/", ""},
	} {
		t.Run(tc.path, func(t *testing.T) {
			req := httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body))
			if tc.body != "" {
				req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
			}
			rec := httptest.NewRecorder()
			mux.ServeHTTP(rec, req)
			if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"code":0`) {
				t.Fatalf("unexpected response: %d %s", rec.Code, rec.Body.String())
			}
		})
	}
}

func TestDiskCoreRegistersLegacyShareAndPermissionRoutes(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "quote.pdf")
	if err := os.WriteFile(path, []byte("pdf"), 0600); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{shareFile: File{ID: 4, Name: "quote.pdf", OriginalName: "quote.pdf", FileType: "document", FilePath: path}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }), WithUploadRoot(root)).Register(mux)

	for _, tc := range []struct {
		method string
		path   string
		body   string
	}{
		{http.MethodGet, "/disk/share/", ""},
		{http.MethodGet, "/disk/share/children/?folder_id=2", ""},
		{http.MethodPost, "/disk/share/create/", "type=file&id=4&expire_days=7"},
		{http.MethodPost, "/disk/share/manage/", "share_id=1&action=disable"},
		{http.MethodGet, "/disk/share/view/ABCD1234/", ""},
		{http.MethodPost, "/disk/share/download/", "share_code=ABCD1234&file_id=4"},
		{http.MethodGet, "/disk/share/preview/4/?share_code=ABCD1234", ""},
		{http.MethodPost, "/disk/share/action/", "share_code=ABCD1234&action=copy"},
		{http.MethodGet, "/disk/share/folder/?share_code=ABCD1234", ""},
		{http.MethodPost, "/disk/permission/save/", "type=file&id=4&is_public=true"},
		{http.MethodPost, "/disk/permission/user/", "type=file&id=4&user_id=8&permission_level=2"},
		{http.MethodPost, "/disk/permission/user/remove/", "item_type=file&item_id=4&user_id=8"},
		{http.MethodGet, "/disk/permission/user/list/existing/?item_type=file&item_id=4", ""},
		{http.MethodPost, "/disk/permission/dept/", "type=file&id=4&dept_id=2&permission_level=2"},
		{http.MethodPost, "/disk/permission/dept/remove/", "type=file&id=4&dept_id=2"},
		{http.MethodGet, "/disk/permission/dept/list/existing/?item_type=file&item_id=4", ""},
	} {
		t.Run(tc.path, func(t *testing.T) {
			req := httptest.NewRequest(tc.method, tc.path, strings.NewReader(tc.body))
			if tc.body != "" {
				req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
			}
			rec := httptest.NewRecorder()
			mux.ServeHTTP(rec, req)
			if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"code":0`) {
				t.Fatalf("unexpected response: %d %s", rec.Code, rec.Body.String())
			}
		})
	}
}

func TestSharedFilePathIsConfinedToUploadRoot(t *testing.T) {
	root := t.TempDir()
	inside := filepath.Join(root, "7", "quote.pdf")
	if err := os.MkdirAll(filepath.Dir(inside), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(inside, []byte("pdf"), 0600); err != nil {
		t.Fatal(err)
	}
	h := NewHandler(&fakeStore{}, WithUploadRoot(root))
	path, err := h.sharedFilePath(File{FilePath: inside})
	if err != nil {
		t.Fatalf("inside path=%q err=%v", path, err)
	}
	if _, err := h.sharedFilePath(File{FilePath: filepath.Join(root, "..", "outside.pdf")}); err == nil {
		t.Fatal("expected path outside upload root to be rejected")
	}
}

func TestSharedFilePathRejectsSymbolicLinkInsideUploadRoot(t *testing.T) {
	root := t.TempDir()
	target := filepath.Join(root, "7", "quote.pdf")
	if err := os.MkdirAll(filepath.Dir(target), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(target, []byte("pdf"), 0600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(root, "7", "shared.pdf")
	if err := os.Symlink(target, link); err != nil {
		t.Skipf("symbolic links unavailable: %v", err)
	}

	h := NewHandler(&fakeStore{}, WithUploadRoot(root))
	if _, err := h.sharedFilePath(File{FilePath: link}); err == nil {
		t.Fatal("expected symbolic link to be rejected")
	}
}

type diskTestFileInfo struct{ mode fs.FileMode }

func (i diskTestFileInfo) Name() string       { return "test" }
func (i diskTestFileInfo) Size() int64        { return 0 }
func (i diskTestFileInfo) Mode() fs.FileMode  { return i.mode }
func (i diskTestFileInfo) ModTime() time.Time { return time.Time{} }
func (i diskTestFileInfo) IsDir() bool        { return i.mode.IsDir() }
func (i diskTestFileInfo) Sys() any           { return nil }

func TestDiskPathContainsSymbolicLinkDetectsNestedLink(t *testing.T) {
	root := filepath.Join("C:", "uploads")
	path := filepath.Join(root, "7", "shared.pdf")
	seen, err := diskPathContainsSymbolicLink(root, path, func(candidate string) (os.FileInfo, error) {
		if candidate == path {
			return diskTestFileInfo{mode: os.ModeSymlink}, nil
		}
		return diskTestFileInfo{mode: os.ModeDir}, nil
	})
	if err != nil {
		t.Fatalf("symbolic link check returned error: %v", err)
	}
	if !seen {
		t.Fatal("expected nested symbolic link to be detected")
	}
}

func TestDiskClientIPFallsBackToRemoteAddress(t *testing.T) {
	request := httptest.NewRequest(http.MethodGet, "/disk/share/view/ABCD1234/", nil)
	request.RemoteAddr = "203.0.113.12:443"
	if got := diskClientIP(request); got != "203.0.113.12" {
		t.Fatalf("client ip=%q", got)
	}
}

func TestShareDownloadAuthorizationDoesNotConsumeDownload(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/disk/share/download/", strings.NewReader("share_code=ABCD1234&file_id=4"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK || store.shareDownloads != 0 {
		t.Fatalf("authorization response=%d downloads=%d %s", response.Code, store.shareDownloads, response.Body.String())
	}
}

func TestSharePreviewReturnsPreviewMetadata(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "quote.pdf")
	if err := os.WriteFile(path, []byte("pdf"), 0600); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{shareFile: File{ID: 4, Name: "quote.pdf", OriginalName: "quote.pdf", FileType: "document", FilePath: path}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }), WithUploadRoot(root)).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/share/preview/4/?share_code=ABCD1234", nil))
	for _, field := range []string{`"preview_type":"document"`, `"type":"pdf"`, `"file_id":4`, `"url"`, `"download_url"`} {
		if response.Code != http.StatusOK || store.shareDownloadCharges != 0 || !strings.Contains(response.Body.String(), field) {
			t.Fatalf("preview response=%d %s", response.Code, response.Body.String())
		}
	}
}

func TestSharePreviewRejectsMissingSourceFile(t *testing.T) {
	root := t.TempDir()
	store := &fakeStore{shareFile: File{ID: 4, Name: "missing.pdf", OriginalName: "missing.pdf", FilePath: filepath.Join(root, "missing.pdf")}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }), WithUploadRoot(root)).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/share/preview/4/?share_code=ABCD1234", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":1`) || !strings.Contains(response.Body.String(), "文件不存在") {
		t.Fatalf("preview response=%d %s", response.Code, response.Body.String())
	}
}

func TestShareDownloadConsumesQuotaAfterOpeningFile(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "quote.pdf")
	if err := os.WriteFile(path, []byte("pdf"), 0600); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{shareFile: File{ID: 4, Name: "quote.pdf", OriginalName: "quote.pdf", FilePath: path}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }), WithUploadRoot(root)).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/share/download/?share_code=ABCD1234&file_id=4", nil))
	if response.Code != http.StatusOK || store.shareDownloadCharges != 1 {
		t.Fatalf("download response=%d charges=%d %s", response.Code, store.shareDownloadCharges, response.Body.String())
	}
}

func TestShareDownloadDoesNotConsumeQuotaWhenFileCannotBeOpened(t *testing.T) {
	root := t.TempDir()
	store := &fakeStore{shareFile: File{ID: 4, Name: "missing.pdf", OriginalName: "missing.pdf", FilePath: filepath.Join(root, "missing.pdf")}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }), WithUploadRoot(root)).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/share/download/?share_code=ABCD1234&file_id=4", nil))
	if response.Code != http.StatusOK || store.shareDownloadCharges != 0 {
		t.Fatalf("missing response=%d charges=%d %s", response.Code, store.shareDownloadCharges, response.Body.String())
	}
}

func TestPermissionManageLegacyRouteRedirectsToCanonicalRoute(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/permission/manage/?type=file&id=4", nil))
	if response.Code != http.StatusFound || response.Header().Get("Location") != "/disk/permission/?type=file&id=4" {
		t.Fatalf("legacy response=%d location=%q body=%s", response.Code, response.Header().Get("Location"), response.Body.String())
	}

	canonical := httptest.NewRecorder()
	mux.ServeHTTP(canonical, httptest.NewRequest(http.MethodGet, "/disk/permission/?type=file&id=4", nil))
	if canonical.Code != http.StatusOK || !strings.Contains(canonical.Body.String(), `"code":0`) {
		t.Fatalf("canonical response=%d %s", canonical.Code, canonical.Body.String())
	}
}

func TestPermissionResponsesUsePythonCompatibleFields(t *testing.T) {
	store := &fakeStore{
		permissionUsers:       []PermissionUser{{ID: 8, Username: "zhangsan", Name: "张三", DepartmentID: 2, Department: "研发部", PermissionLevel: 3}},
		permissionDepartments: []PermissionDepartment{{ID: 2, Name: "研发部", PermissionLevel: 3}},
	}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true })).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/permission/?type=file&id=4", nil))
	for _, field := range []string{`"department":{"id":2,"title":"研发部"}`, `"title":"研发部"`, `"permission_level":3`} {
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), field) {
			t.Fatalf("permission response=%d %s", response.Code, response.Body.String())
		}
	}
}

func TestFilePreviewReturnsTextContentForOwnedFile(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "notes.md")
	if err := os.WriteFile(path, []byte("# project notes\nhello"), 0644); err != nil {
		t.Fatal(err)
	}
	store := &fakeStore{previewFile: File{ID: 4, Name: "notes.md", OriginalName: "notes.md", FilePath: path}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 7, true }), WithUploadRoot(root)).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/file/preview/4/", nil))
	for _, expected := range []string{`"code":0`, `"type":"text"`, `# project notes`, `"file_id":4`} {
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), expected) {
			t.Fatalf("preview response=%d body=%s", response.Code, response.Body.String())
		}
	}
}

func TestFilePreviewRejectsUnauthenticatedRequest(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}).Register(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/disk/file/preview/4/", nil))
	if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":401`) {
		t.Fatalf("preview response=%d body=%s", response.Code, response.Body.String())
	}
}
