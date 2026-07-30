package app

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"io"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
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
	packageContent := validLinuxDockerReleasePackage(t, "1.2.3")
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
			PackageURL   string `json:"packageUrl"`
			Checksum     string `json:"checksum"`
			ChecksumType string `json:"checksumType"`
			PackageSize  int64  `json:"packageSize"`
		} `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode upload response: %v", err)
	}
	if !strings.HasPrefix(payload.Data.PackageURL, "https://www.dtcall.cn/downloads/releases/") {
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

func TestPublicLatestReleaseUsesOfficialAbsolutePackageURL(t *testing.T) {
	packageDir := filepath.Join(t.TempDir(), "packages")
	t.Setenv("DTCALL_SITE_RELEASE_DIR", packageDir)
	packageName := "dtcall-1.2.3.zip"
	if err := os.MkdirAll(packageDir, 0755); err != nil {
		t.Fatalf("create package directory: %v", err)
	}
	if err := os.WriteFile(filepath.Join(packageDir, packageName), validLinuxDockerReleasePackage(t, "1.2.3"), 0644); err != nil {
		t.Fatalf("write package: %v", err)
	}
	store, err := NewStore(filepath.Join(t.TempDir(), "official-site.json"))
	if err != nil {
		t.Fatalf("create test store: %v", err)
	}
	if err := store.Update(func(data *SiteData) error {
		data.Releases = []Release{{ID: 1, Version: "1.2.3", PackageName: packageName, PackageURL: "/manual-url", Channel: "stable", Platform: "linux-docker-x64", Status: "published"}}
		return nil
	}); err != nil {
		t.Fatalf("seed release: %v", err)
	}
	server := &Server{store: store}
	mux := http.NewServeMux()
	server.routes(mux)

	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/api/public/updates/latest?version=1.0.0", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("latest release status = %d, body = %s", response.Code, response.Body.String())
	}
	var payload struct {
		Data struct {
			Release struct {
				PackageURL string `json:"packageUrl"`
			} `json:"release"`
		} `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode latest release: %v", err)
	}
	if payload.Data.Release.PackageURL != "https://www.dtcall.cn/downloads/releases/"+packageName {
		t.Fatalf("latest package URL = %q", payload.Data.Release.PackageURL)
	}
}

func TestAdminReleaseUploadRejectsLinuxPackageWithoutUpdateLayout(t *testing.T) {
	t.Setenv("DTCALL_SITE_RELEASE_DIR", filepath.Join(t.TempDir(), "packages"))
	store, err := NewStore(filepath.Join(t.TempDir(), "official-site.json"))
	if err != nil {
		t.Fatalf("create test store: %v", err)
	}
	server := &Server{store: store}
	mux := http.NewServeMux()
	server.routes(mux)
	token := "release-invalid-package-token"
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "发布管理员", ExpiresAt: time.Now().Add(time.Hour)})
	t.Cleanup(func() { adminSessions.Delete(token) })

	body := &bytes.Buffer{}
	writer := multipart.NewWriter(body)
	if err := writer.WriteField("version", "1.2.3"); err != nil {
		t.Fatalf("write version: %v", err)
	}
	if err := writer.WriteField("platform", "linux-docker-x64"); err != nil {
		t.Fatalf("write platform: %v", err)
	}
	file, err := writer.CreateFormFile("package", "invalid-release.zip")
	if err != nil {
		t.Fatalf("create package field: %v", err)
	}
	if _, err := file.Write([]byte("not a DT update package")); err != nil {
		t.Fatalf("write invalid package: %v", err)
	}
	if err := writer.Close(); err != nil {
		t.Fatalf("close multipart writer: %v", err)
	}
	request := httptest.NewRequest(http.MethodPost, "/api/admin/releases/upload", body)
	request.Header.Set("Authorization", "Bearer "+token)
	request.Header.Set("Content-Type", writer.FormDataContentType())
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusBadRequest {
		t.Fatalf("invalid package status = %d, body = %s", response.Code, response.Body.String())
	}
}

func validLinuxDockerReleasePackage(t *testing.T, version string) []byte {
	t.Helper()
	buffer := &bytes.Buffer{}
	archive := zip.NewWriter(buffer)
	manifest, err := archive.Create("manifest.json")
	if err != nil {
		t.Fatalf("create manifest: %v", err)
	}
	if _, err := manifest.Write([]byte(`{"version":"` + version + `"}`)); err != nil {
		t.Fatalf("write manifest: %v", err)
	}
	compose, err := archive.Create("compose/docker-compose.yml")
	if err != nil {
		t.Fatalf("create compose file: %v", err)
	}
	if _, err := compose.Write([]byte("services: {}\n")); err != nil {
		t.Fatalf("write compose file: %v", err)
	}
	if err := archive.Close(); err != nil {
		t.Fatalf("close release archive: %v", err)
	}
	return buffer.Bytes()
}
