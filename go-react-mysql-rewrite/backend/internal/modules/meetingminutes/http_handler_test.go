package meetingminutes

import (
	"archive/zip"
	"bytes"
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items   []Minute
	filter  Filter
	created Input
	updated Input
	deleted int64
}

func (s *fakeStore) List(_ context.Context, _ int64, filter Filter) ([]Minute, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Detail(_ context.Context, _ int64, id int64) (Minute, error) {
	return s.items[0], nil
}
func (s *fakeStore) Document(_ context.Context, id int64) (Minute, error) { return s.items[0], nil }
func (s *fakeStore) Create(_ context.Context, _ int64, input Input) (Minute, error) {
	s.created = input
	return Minute{ID: 7, Title: input.Title}, nil
}
func (s *fakeStore) Update(_ context.Context, _ int64, _ int64, input Input) error {
	s.updated = input
	return nil
}
func (s *fakeStore) Delete(_ context.Context, _ int64, id int64) error { s.deleted = id; return nil }

func TestLegacyMeetingMinutesRoutesSupportPersonalCRUD(t *testing.T) {
	store := &fakeStore{items: []Minute{{ID: 7, Title: "项目启动会", MeetingType: "project", MeetingDate: "2026-07-28T10:00", Public: true, Content: "确认范围"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/personal/minutes/?search=%E5%90%AF%E5%8A%A8&meeting_type=project&date_from=2026-07-01", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "项目启动会") || store.filter.MeetingType != "project" {
		t.Fatalf("list: %d %s %#v", listed.Code, listed.Body.String(), store.filter)
	}

	form := url.Values{"title": {"项目启动会"}, "meeting_type": {"project"}, "meeting_date": {"2026-07-28T10:00"}, "location": {"会议室A"}, "host": {"张三"}, "attendees": {"张三,李四"}, "content": {"确认范围"}, "decisions": {"本周完成排期"}, "action_items": {"李四跟进"}, "attachments": {"agenda.pdf"}, "is_public": {"true"}}
	for _, route := range []string{"/personal/minutes/add/", "/personal/minutes/7/edit/"} {
		recorder := httptest.NewRecorder()
		request := httptest.NewRequest(http.MethodPost, route, strings.NewReader(form.Encode()))
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		mux.ServeHTTP(recorder, request)
		if recorder.Code != http.StatusOK {
			t.Fatalf("save %s: %d %s", route, recorder.Code, recorder.Body.String())
		}
	}
	if store.created.Title != "项目启动会" || !store.created.Public || store.updated.Decisions != "本周完成排期" {
		t.Fatalf("save values: %#v %#v", store.created, store.updated)
	}

	detail := httptest.NewRecorder()
	mux.ServeHTTP(detail, httptest.NewRequest(http.MethodGet, "/personal/minutes/7/view/", nil))
	if detail.Code != http.StatusOK || !strings.Contains(detail.Body.String(), "确认范围") {
		t.Fatalf("detail: %d %s", detail.Code, detail.Body.String())
	}

	deleted := httptest.NewRecorder()
	mux.ServeHTTP(deleted, httptest.NewRequest(http.MethodPost, "/personal/minutes/7/delete/", nil))
	if deleted.Code != http.StatusOK || store.deleted != 7 {
		t.Fatalf("delete: %d %d", deleted.Code, store.deleted)
	}
}

func TestMeetingMinutesDownloadReturnsOfficeDocument(t *testing.T) {
	store := &fakeStore{items: []Minute{{ID: 7, Title: "项目启动会", MeetingType: "project", MeetingDate: "2026-07-28T10:00", Content: "确认范围", Decisions: "本周完成排期", Attendees: "张三,李四", Host: "张三", RecorderName: "王五"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/minutes/download/7/", nil))
	if recorder.Code != http.StatusOK || recorder.Header().Get("Content-Type") != "application/vnd.openxmlformats-officedocument.wordprocessingml.document" {
		t.Fatalf("download: %d %s", recorder.Code, recorder.Header().Get("Content-Type"))
	}
	archive, err := zip.NewReader(bytes.NewReader(recorder.Body.Bytes()), int64(recorder.Body.Len()))
	if err != nil {
		t.Fatalf("download is not docx: %v", err)
	}
	foundDocument := false
	for _, file := range archive.File {
		if file.Name == "word/document.xml" {
			foundDocument = true
		}
	}
	if !foundDocument {
		t.Fatal("docx document.xml missing")
	}
}

func TestMeetingMinutesPreviewConfigReturnsSignedReadOnlyDocument(t *testing.T) {
	store := &fakeStore{items: []Minute{{ID: 7, Title: "项目启动会", MeetingDate: "2026-07-28T10:00"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }), WithPreviewConfig(PreviewConfig{Enabled: true, PublicPath: "https://office.example/office/", TokenSecret: "test-secret"})).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/personal/minutes/preview/config/7/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"documentType":"word"`) || !strings.Contains(recorder.Body.String(), `"edit":false`) || !strings.Contains(recorder.Body.String(), "/personal/minutes/preview/document/7/?token=") {
		t.Fatalf("preview config: %d %s", recorder.Code, recorder.Body.String())
	}
}
