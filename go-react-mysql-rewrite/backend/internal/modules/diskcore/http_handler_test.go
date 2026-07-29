package diskcore

import (
	"bytes"
	"context"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

type fakeStore struct {
	listing                                            Listing
	folder                                             FolderInput
	upload                                             UploadInput
	movedFile, movedFolder, deletedFile, deletedFolder int64
}

func (s *fakeStore) List(context.Context, int64, *int64, string) (Listing, error) {
	return s.listing, nil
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
