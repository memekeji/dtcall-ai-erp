package oameeting

import (
	"bytes"
	"context"
	"encoding/json"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	created   Input
	deletedID int64
	updatedID int64
	temp      TemporaryInput
	audioID   int64
	audioPath string
	detail    Meeting
	conflict  bool
}

func (s *fakeStore) List(context.Context, int64, Filter) ([]Meeting, int, error) {
	return []Meeting{{ID: 4, Title: "周例会", JoinNames: "张三"}}, 1, nil
}
func (s *fakeStore) Detail(_ context.Context, _ int64, id int64) (Meeting, error) {
	if s.detail.ID > 0 {
		return s.detail, nil
	}
	return Meeting{ID: id, Title: "周例会", HostName: "张三", JoinNames: "李四", Content: "- [ ] 整理评审结论", Summary: "项目评审纪要", ActionItems: []string{}}, nil
}
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Meeting, error) {
	s.created = input
	if s.conflict {
		return Meeting{}, ErrRoomConflict
	}
	return Meeting{ID: 8, Title: input.Title}, nil
}
func (s *fakeStore) CreateTemporary(_ context.Context, _ int64, input TemporaryInput) (Meeting, error) {
	s.temp = input
	return Meeting{ID: 10, Title: input.Title, Status: "completed"}, nil
}
func (s *fakeStore) UpdateAudio(_ context.Context, _ int64, id int64, path string) error {
	s.audioID, s.audioPath = id, path
	return nil
}
func (s *fakeStore) UpdateSummary(_ context.Context, _ int64, id int64, _, _ string) error {
	s.updatedID = id
	return nil
}
func (s *fakeStore) Delete(_ context.Context, _ int64, id int64) error { s.deletedID = id; return nil }
func (s *fakeStore) Rooms(context.Context) ([]Room, error) {
	return []Room{{ID: 2, Title: "A101", Capacity: 12}}, nil
}
func (s *fakeStore) Users(context.Context) ([]User, error) {
	return []User{{ID: 3, Name: "张三", Department: "研发"}}, nil
}

func TestMeetingLegacyRoutesCoverVisibleRecordCreateSummaryRoomsAndUsers(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	for _, path := range []string{"/oa/meeting/datalist/?keywords=%E5%91%A8", "/oa/meeting/view/4/", "/oa/meeting/minutes/?id=4", "/oa/meeting/rooms/", "/oa/user/all/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":0`) {
			t.Fatalf("route %s failed: %d %s", path, response.Code, response.Body.String())
		}
	}
	form := url.Values{"title": {"项目评审"}, "meeting_date": {"2026-08-11 09:00:00"}, "end_time": {"2026-08-11 10:00:00"}, "room_id": {"2"}, "join_uids": {"3,4"}}
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/oa/meeting/apply/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if !strings.Contains(response.Body.String(), `"reservation_id":8`) || store.created.Title != "项目评审" || len(store.created.ParticipantIDs) != 2 {
		t.Fatalf("create failed: %s %#v", response.Body.String(), store.created)
	}
	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/oa/meeting/update_summary/", strings.NewReader(`{"meeting_id":4,"summary":"结论","resolution":"执行"}`)))
	if !strings.Contains(response.Body.String(), "会议纪要更新成功") || store.updatedID != 4 {
		t.Fatalf("summary failed: %s", response.Body.String())
	}
	response = httptest.NewRecorder()
	request = httptest.NewRequest(http.MethodPost, "/oa/meeting/delete/", strings.NewReader("id=4"))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if !strings.Contains(response.Body.String(), "删除成功") || store.deletedID != 4 {
		t.Fatalf("delete failed: %s", response.Body.String())
	}
}

func TestMeetingRejectsInvalidIntervalAndRoomConflict(t *testing.T) {
	store := &fakeStore{conflict: true}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	for _, form := range []url.Values{{"title": {"错误"}, "meeting_date": {"2026-08-11 10:00:00"}, "end_time": {"2026-08-11 09:00:00"}}, {"title": {"冲突"}, "meeting_date": {"2026-08-11 09:00:00"}, "end_time": {"2026-08-11 10:00:00"}}} {
		response := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, "/oa/meeting/apply/", strings.NewReader(form.Encode()))
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(response, request)
		if !strings.Contains(response.Body.String(), `"code":1`) {
			t.Fatalf("expected validation error: %s", response.Body.String())
		}
	}
}

func TestMeetingReturnsLoginError(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 0, false })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/oa/meeting/datalist/", nil))
	if !strings.Contains(response.Body.String(), `"code":401`) {
		t.Fatalf("expected login error: %s", response.Body.String())
	}
}

func TestMeetingTemporaryAudioAndAIFeatures(t *testing.T) {
	root := t.TempDir()
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	form := url.Values{"title": {"临时沟通"}, "meeting_date": {"2026-08-11T09:00:00"}}
	response := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/oa/meeting/create-temp/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(response, request)
	if !strings.Contains(response.Body.String(), `"meeting_id":10`) || store.temp.Title != "临时沟通" || store.temp.MeetingDate.IsZero() {
		t.Fatalf("temporary meeting failed: %s %#v", response.Body.String(), store.temp)
	}

	response = multipartRequest(mux, "/oa/upload/audio/", "file", "recording.mp3", []byte("audio"), nil)
	var upload struct {
		Code int `json:"code"`
		Data struct {
			FilePath string `json:"file_path"`
		} `json:"data"`
	}
	if json.Unmarshal(response.Body.Bytes(), &upload) != nil || upload.Code != 0 || !strings.HasPrefix(upload.Data.FilePath, "meeting_recordings/") {
		t.Fatalf("audio upload failed: %s", response.Body.String())
	}
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(upload.Data.FilePath))); err != nil {
		t.Fatalf("audio was not stored below configured root: %v", err)
	}

	response = multipartRequest(mux, "/oa/meeting/save-audio/", "audio_file", "../meeting.wav", []byte("audio"), map[string]string{"meeting_id": "4"})
	if !strings.Contains(response.Body.String(), `"meeting_id":4`) || store.audioID != 4 || strings.Contains(store.audioPath, "..") {
		t.Fatalf("meeting audio save failed: %s id=%d path=%q", response.Body.String(), store.audioID, store.audioPath)
	}

	for _, path := range []string{"/oa/ai/meeting-summary/4/", "/oa/ai/meeting-action-items/4/"} {
		response = httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK || !strings.Contains(response.Body.String(), `"code":0`) || !strings.Contains(response.Body.String(), "项目评审纪要") && !strings.Contains(response.Body.String(), "整理评审结论") {
			t.Fatalf("AI meeting route failed: %s", response.Body.String())
		}
	}
}

func TestMeetingAudioRejectsUnsupportedFilesAndConfinesDownloads(t *testing.T) {
	root := t.TempDir()
	store := &fakeStore{detail: Meeting{ID: 4, AudioFile: "../secret.mp3"}}
	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	response := multipartRequest(mux, "/oa/upload/audio/", "file", "unsafe.exe", []byte("binary"), nil)
	if !strings.Contains(response.Body.String(), `"code":1`) || !strings.Contains(response.Body.String(), "不支持的音频格式") {
		t.Fatalf("unsupported audio should be rejected: %s", response.Body.String())
	}

	response = httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/oa/meeting/audio/4/", nil))
	if response.Code != http.StatusNotFound && !strings.Contains(response.Body.String(), "录音文件不存在") {
		t.Fatalf("audio download should not expose untrusted paths: %d %s", response.Code, response.Body.String())
	}
}

func TestMeetingAudioUploadRejectsSymlinkedStorageDirectory(t *testing.T) {
	root := t.TempDir()
	outside := t.TempDir()
	link := filepath.Join(root, "meeting_recordings")
	if err := os.Symlink(outside, link); err != nil {
		t.Skipf("当前平台不允许创建测试符号链接: %v", err)
	}
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := multipartRequest(mux, "/oa/upload/audio/", "file", "recording.mp3", []byte("audio"), nil)
	if !strings.Contains(response.Body.String(), `"code":1`) {
		t.Fatalf("符号链接存储目录不应接受上传: %s", response.Body.String())
	}
	entries, err := os.ReadDir(outside)
	if err != nil || len(entries) != 0 {
		t.Fatalf("上传文件越过媒体根目录: entries=%v err=%v", entries, err)
	}
}

func TestMeetingAudioStorageDirectoryResolvesInsideMediaRoot(t *testing.T) {
	root := t.TempDir()
	directory, err := NewHandler(&fakeStore{}, WithUploadRoot(root)).audioStorageDirectory()
	if err != nil {
		t.Fatalf("解析录音存储目录失败: %v", err)
	}
	resolvedRoot, err := filepath.EvalSymlinks(root)
	if err != nil || !withinRoot(resolvedRoot, directory) {
		t.Fatalf("录音存储目录越出媒体根目录: %q", directory)
	}
}

func multipartRequest(mux *http.ServeMux, path, field, filename string, data []byte, values map[string]string) *httptest.ResponseRecorder {
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)
	for key, value := range values {
		_ = writer.WriteField(key, value)
	}
	part, err := writer.CreateFormFile(field, filename)
	if err != nil {
		panic(err)
	}
	_, _ = part.Write(data)
	_ = writer.Close()
	request := httptest.NewRequest(http.MethodPost, path, &body)
	request.Header.Set("Content-Type", writer.FormDataContentType())
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	return response
}

func TestTemporaryMeetingDefaultsToCurrentTimeWhenNoDateIsSupplied(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/oa/meeting/create-temp/", strings.NewReader("title=即时会议")))
	if store.temp.MeetingDate.Before(time.Now().Add(-time.Minute)) || !strings.Contains(response.Body.String(), `"code":0`) {
		t.Fatalf("temporary meeting should default to current time: %s %#v", response.Body.String(), store.temp)
	}
}

var _ Store = (*fakeStore)(nil)
