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
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "发布管理员", Role: "系统管理员", ExpiresAt: time.Now().Add(time.Hour)})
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
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "发布管理员", Role: "系统管理员", ExpiresAt: time.Now().Add(time.Hour)})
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

func TestReleaseAuthorizationRequiresPermissionAndCanBeRevokedOrExpire(t *testing.T) {
	store, mux, adminToken := newReleasePublisherTestServer(t)
	viewerToken := "release-authorization-viewer-session"
	adminSessions.Store(viewerToken, AdminSession{Token: viewerToken, DisplayName: "销售", Role: "销售人员", ExpiresAt: time.Now().Add(time.Hour)})
	t.Cleanup(func() { adminSessions.Delete(viewerToken) })
	request := httptest.NewRequest(http.MethodPost, "/api/admin/release-authorizations", strings.NewReader(`{"validity":"24h"}`))
	request.Header.Set("Authorization", "Bearer "+viewerToken)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusForbidden {
		t.Fatalf("unauthorized role status = %d, want %d", response.Code, http.StatusForbidden)
	}
	id, code, expiry := createReleaseAuthorization(t, mux, adminToken, "24h")
	if len(code) < 40 {
		t.Fatalf("authorization code is too short: %d", len(code))
	}
	parsed, err := time.Parse(time.RFC3339, expiry)
	if err != nil || time.Until(parsed) < 23*time.Hour {
		t.Fatalf("authorization expiry = %q, err = %v", expiry, err)
	}
	stored := store.Snapshot().ReleaseAuthorizations
	if len(stored) != 1 || stored[0].TokenHash == code || stored[0].TokenHash == "" {
		t.Fatalf("authorization code is not stored as a hash: %#v", stored)
	}
	request = httptest.NewRequest(http.MethodGet, "/api/admin/releases", nil)
	request.Header.Set("Authorization", "Bearer "+code)
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusUnauthorized {
		t.Fatalf("active publisher code accessed admin API: status=%d", response.Code)
	}
	content, err := os.ReadFile(store.path)
	if err != nil || bytes.Contains(content, []byte(code)) {
		t.Fatalf("secret persisted in plaintext or store unreadable: %v", err)
	}
	reloaded, err := NewStore(store.path)
	if err != nil || len(reloaded.Snapshot().ReleaseAuthorizations) != 1 {
		t.Fatalf("authorization did not survive store reload: %v", err)
	}
	listing := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodGet, "/api/admin/release-authorizations", nil)
	request.Header.Set("Authorization", "Bearer "+adminToken)
	mux.ServeHTTP(listing, request)
	if listing.Code != http.StatusOK || strings.Contains(listing.Body.String(), code) || strings.Contains(listing.Body.String(), "tokenHash") {
		t.Fatalf("authorization listing exposes secret or failed: status=%d body=%s", listing.Code, listing.Body.String())
	}
	if strings.Contains(listing.Body.String(), "revokedAt") {
		t.Fatalf("active authorization must not appear revoked: %s", listing.Body.String())
	}

	revoked := httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodDelete, "/api/admin/release-authorizations/"+id, nil)
	request.Header.Set("Authorization", "Bearer "+adminToken)
	mux.ServeHTTP(revoked, request)
	if revoked.Code != http.StatusOK {
		t.Fatalf("revoke status = %d, body=%s", revoked.Code, revoked.Body.String())
	}
	if response := callPublisherUpload(mux, code, nil, "multipart/form-data; boundary=invalid"); response.Code != http.StatusUnauthorized {
		t.Fatalf("revoked code upload status = %d, want %d", response.Code, http.StatusUnauthorized)
	}

	_, expiredCode, _ := createReleaseAuthorization(t, mux, adminToken, "1h")
	if err := store.Update(func(data *SiteData) error {
		data.ReleaseAuthorizations[len(data.ReleaseAuthorizations)-1].ExpiresAt = time.Now().Add(-time.Minute)
		return nil
	}); err != nil {
		t.Fatalf("expire authorization: %v", err)
	}
	if response := callPublisherUpload(mux, expiredCode, nil, "multipart/form-data; boundary=invalid"); response.Code != http.StatusUnauthorized {
		t.Fatalf("expired code upload status = %d, want %d", response.Code, http.StatusUnauthorized)
	}
	request = httptest.NewRequest(http.MethodGet, "/api/admin/releases", nil)
	request.Header.Set("Authorization", "Bearer "+code)
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusUnauthorized {
		t.Fatalf("publisher code accessed admin API: status=%d", response.Code)
	}
}

func TestNormalizeRestoresReleasePermissionForSystemAdministratorOnly(t *testing.T) {
	path := filepath.Join(t.TempDir(), "official-site.json")
	data := defaultSiteData()
	data.Roles = []Role{
		{ID: 1, Name: "系统管理员", Permissions: []string{"dashboard"}},
		{ID: 2, Name: "销售人员", Permissions: []string{"dashboard"}},
	}
	encoded, err := json.Marshal(data)
	if err != nil {
		t.Fatalf("encode site data: %v", err)
	}
	if err := os.WriteFile(path, encoded, 0600); err != nil {
		t.Fatalf("write site data: %v", err)
	}

	store, err := NewStore(path)
	if err != nil {
		t.Fatalf("load site data: %v", err)
	}
	roles := store.Snapshot().Roles
	hasReleases := func(role Role) bool {
		for _, permission := range role.Permissions {
			if permission == "releases" {
				return true
			}
		}
		return false
	}
	if !hasReleases(roles[0]) {
		t.Fatalf("system administrator permissions = %#v, want releases", roles[0].Permissions)
	}
	if hasReleases(roles[1]) {
		t.Fatalf("sales role unexpectedly received release permission: %#v", roles[1].Permissions)
	}

	reloaded, err := NewStore(path)
	if err != nil || !hasReleases(reloaded.Snapshot().Roles[0]) {
		t.Fatalf("system administrator permission was not persisted: %v", err)
	}
}

func TestAdminReleaseEditsAndDeletionPersist(t *testing.T) {
	path := filepath.Join(t.TempDir(), "official-site.json")
	packageDir := filepath.Join(t.TempDir(), "packages")
	t.Setenv("DTCALL_SITE_RELEASE_DIR", packageDir)
	if err := os.MkdirAll(packageDir, 0755); err != nil {
		t.Fatalf("create package directory: %v", err)
	}
	packageName := "dtcall-1.2.3.zip"
	if err := os.WriteFile(filepath.Join(packageDir, packageName), validLinuxDockerReleasePackage(t, "1.2.3"), 0600); err != nil {
		t.Fatalf("write package: %v", err)
	}
	data := defaultSiteData()
	data.Releases = []Release{{ID: 701, Version: "1.2.3", PackageName: packageName, Status: "draft"}}
	encoded, err := json.Marshal(data)
	if err != nil {
		t.Fatalf("encode site data: %v", err)
	}
	if err := os.WriteFile(path, encoded, 0600); err != nil {
		t.Fatalf("write site data: %v", err)
	}
	store, err := NewStore(path)
	if err != nil {
		t.Fatalf("load site data: %v", err)
	}
	token := "release-empty-save-session"
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "版本管理员", ExpiresAt: time.Now().Add(time.Hour)})
	t.Cleanup(func() { adminSessions.Delete(token) })
	server := &Server{store: store}
	mux := http.NewServeMux()
	server.routes(mux)
	put := func(body string, want int) {
		t.Helper()
		request := httptest.NewRequest(http.MethodPut, "/api/admin/releases", strings.NewReader(body))
		request.Header.Set("Authorization", "Bearer "+token)
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, request)
		if response.Code != want {
			t.Fatalf("release save status = %d, want %d, body=%s", response.Code, want, response.Body.String())
		}
	}
	put(`[{"id":701,"version":"1.2.3","status":"published"}]`, http.StatusBadRequest)
	put(`[{"id":701,"version":"1.2.3","status":"published","packageName":"dtcall-1.2.3.zip","target":"Docker / MySQL 8.0","releaseNotesMarkdown":"Corrected notes"}]`, http.StatusOK)
	public := httptest.NewRecorder()
	mux.ServeHTTP(public, httptest.NewRequest(http.MethodGet, "/api/public/releases", nil))
	if !strings.Contains(public.Body.String(), `"releaseNotesMarkdown":"Corrected notes"`) {
		t.Fatalf("saved release does not appear on the public list: %s", public.Body.String())
	}
	put(`[]`, http.StatusOK)
	if got := store.Snapshot().Releases; len(got) != 0 {
		t.Fatalf("empty release save recreated records: %#v", got)
	}
	reloaded, err := NewStore(path)
	if err != nil {
		t.Fatalf("reload site data: %v", err)
	}
	if got := reloaded.Snapshot().Releases; len(got) != 0 {
		t.Fatalf("empty release save was not persisted: %#v", got)
	}
	if _, err := os.Stat(filepath.Join(packageDir, packageName)); err != nil {
		t.Fatalf("saving the release list must not delete the package file: %v", err)
	}
}

func TestPublisherAuthorizationAppendsReleaseWithoutReplacingHistory(t *testing.T) {
	store, mux, adminToken := newReleasePublisherTestServer(t)
	_, code, _ := createReleaseAuthorization(t, mux, adminToken, "24h")

	form := &bytes.Buffer{}
	writer := multipart.NewWriter(form)
	_ = writer.WriteField("version", "2.0.0")
	_ = writer.WriteField("channel", "stable")
	_ = writer.WriteField("platform", "linux-docker-x64")
	file, err := writer.CreateFormFile("package", "dtcall-2.0.0.zip")
	if err != nil {
		t.Fatalf("create package field: %v", err)
	}
	packageContent := validLinuxDockerReleasePackage(t, "2.0.0")
	_, _ = file.Write(packageContent)
	_ = writer.Close()
	upload := callPublisherUpload(mux, code, form.Bytes(), writer.FormDataContentType())
	if upload.Code != http.StatusOK {
		t.Fatalf("publisher upload status = %d, body=%s", upload.Code, upload.Body.String())
	}
	var uploaded struct {
		Data ReleasePackageUpload `json:"data"`
	}
	if err := json.Unmarshal(upload.Body.Bytes(), &uploaded); err != nil {
		t.Fatalf("decode upload: %v", err)
	}
	release, err := json.Marshal(Release{
		Version: "2.0.0", Title: "DTCall 2.0.0", Summary: "test release", PackageName: uploaded.Data.PackageName,
		Target: "Ubuntu 22.04 x86_64 / Docker Compose", Channel: "stable", Platform: "linux-docker-x64",
		Build: "build-2", ReleaseNotesMarkdown: "- test release", Status: "published",
	})
	if err != nil {
		t.Fatalf("encode release: %v", err)
	}
	request := httptest.NewRequest(http.MethodPost, "/api/publisher/releases", bytes.NewReader(release))
	request.Header.Set("Authorization", "Bearer "+code)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK {
		t.Fatalf("publish status = %d, body=%s", response.Code, response.Body.String())
	}
	items := store.Snapshot().Releases
	if len(items) != 2 || items[0].Version != "1.0.0" || items[1].Version != "2.0.0" || items[1].Status != "published" {
		t.Fatalf("release append replaced history or failed: %#v", items)
	}
	if items[1].Checksum != uploaded.Data.Checksum || items[1].PackageSize != uploaded.Data.PackageSize {
		t.Fatalf("published package metadata mismatch: %#v", items[1])
	}
	request = httptest.NewRequest(http.MethodPost, "/api/publisher/releases", bytes.NewReader(release))
	request.Header.Set("Authorization", "Bearer "+code)
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusConflict {
		t.Fatalf("duplicate publish status = %d, want %d", response.Code, http.StatusConflict)
	}
}

func newReleasePublisherTestServer(t *testing.T) (*Store, *http.ServeMux, string) {
	t.Helper()
	store, err := NewStore(filepath.Join(t.TempDir(), "official-site.json"))
	if err != nil {
		t.Fatalf("create test store: %v", err)
	}
	if err := store.Update(func(data *SiteData) error {
		data.Roles = []Role{{Name: " 系统管理员 ", Permissions: []string{" RELEASES "}}}
		data.Releases = []Release{{ID: 9, Version: "1.0.0", Status: "published"}}
		return nil
	}); err != nil {
		t.Fatalf("seed release permissions: %v", err)
	}
	token := "release-authorization-admin-session"
	adminSessions.Store(token, AdminSession{Token: token, DisplayName: "发布管理员", Role: "系统管理员", ExpiresAt: time.Now().Add(time.Hour)})
	t.Cleanup(func() { adminSessions.Delete(token) })
	server := &Server{store: store}
	mux := http.NewServeMux()
	server.routes(mux)
	return store, mux, token
}

func createReleaseAuthorization(t *testing.T, mux *http.ServeMux, adminToken, validity string) (string, string, string) {
	t.Helper()
	request := httptest.NewRequest(http.MethodPost, "/api/admin/release-authorizations", strings.NewReader(`{"validity":"`+validity+`"}`))
	request.Header.Set("Authorization", "Bearer "+adminToken)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != http.StatusOK {
		t.Fatalf("create authorization status = %d, body=%s", response.Code, response.Body.String())
	}
	var payload struct {
		Data struct {
			ID        string `json:"id"`
			Code      string `json:"code"`
			ExpiresAt string `json:"expiresAt"`
		} `json:"data"`
	}
	if err := json.Unmarshal(response.Body.Bytes(), &payload); err != nil {
		t.Fatalf("decode authorization: %v", err)
	}
	return payload.Data.ID, payload.Data.Code, payload.Data.ExpiresAt
}

func callPublisherUpload(mux *http.ServeMux, code string, body []byte, contentType string) *httptest.ResponseRecorder {
	request := httptest.NewRequest(http.MethodPost, "/api/publisher/releases/upload", bytes.NewReader(body))
	request.Header.Set("Authorization", "Bearer "+code)
	request.Header.Set("Content-Type", contentType)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	return response
}
