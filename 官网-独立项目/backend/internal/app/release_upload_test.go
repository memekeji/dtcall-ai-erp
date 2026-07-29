package app

import (
	"bytes"
	"encoding/json"
	"io"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestAdminReleaseUploadStoresDownloadablePackageWithChecksum(t *testing.T) {
	t.Setenv("DTCALL_SITE_RELEASE_DIR", filepath.Join(t.TempDir(), "packages"))
	store, err := NewStore(filepath.Join(t.TempDir(), "official-site.json"))
	if err != nil {
		t.Fatalf("create test store: %v", err)
	}
	server := &Server{store: store}
	mux := http.NewServeMux()
	server.routes(mux)

	token := "release-upload-test-token"
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "发布管理员", ExpiresAt: time.Now().Add(time.Hour)})
	t.Cleanup(func() { adminSessions.Delete(token) })

	body := &bytes.Buffer{}
	writer := multipart.NewWriter(body)
	if err := writer.WriteField("version", "1.2.3"); err != nil {
		t.Fatalf("write version: %v", err)
	}
	file, err := writer.CreateFormFile("package", "dtcall-1.2.3.zip")
	if err != nil {
		t.Fatalf("create package field: %v", err)
	}
	packageContent := []byte("dtcall release package content")
	if _, err := file.Write(packageContent); err != nil {
		t.Fatalf("write package content: %v", err)
	}
	if err := writer.Close(); err != nil {
		t.Fatalf("close multipart writer: %v", err)
	}

	request := httptest.NewRequest(http.MethodPost, "/api/admin/releases/upload", body)
	request.Header.Set("Authorization", "Bearer "+token)
	request.Header.Set("Content-Type", writer.FormDataContentType())
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)

	if response.Code != http.StatusOK {
		t.Fatalf("upload status = %d, body = %s", response.Code, response.Body.String())
	}
	var payload struct {
		Data struct {
			PackageURL  string `json:"packageUrl"`
			Checksum    string `json:"checksum"`
			ChecksumType string `json:"checksumType"`
			PackageSize int64  `json:"packageSize"`
		} `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode upload response: %v", err)
	}
	if !strings.HasPrefix(payload.Data.PackageURL, "/downloads/releases/") {
		t.Fatalf("package URL = %q", payload.Data.PackageURL)
	}
	if payload.Data.ChecksumType != "sha256" || payload.Data.Checksum == "" {
		t.Fatalf("unexpected checksum response: %#v", payload.Data)
	}
	if payload.Data.PackageSize != int64(len(packageContent)) {
		t.Fatalf("package size = %d, want %d", payload.Data.PackageSize, len(packageContent))
	}

	download := httptest.NewRecorder()
	mux.ServeHTTP(download, httptest.NewRequest(http.MethodGet, payload.Data.PackageURL, nil))
	if download.Code != http.StatusOK {
		t.Fatalf("download status = %d, body = %s", download.Code, download.Body.String())
	}
	content, err := io.ReadAll(download.Result().Body)
	if err != nil {
		t.Fatalf("read downloaded package: %v", err)
	}
	if !bytes.Equal(content, packageContent) {
		t.Fatalf("download content = %q, want %q", content, packageContent)
	}
}
