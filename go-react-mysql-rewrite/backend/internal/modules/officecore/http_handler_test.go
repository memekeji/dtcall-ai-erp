package officecore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

type fakeStore struct {
	items     []Notice
	filter    NoticeFilter
	saved     NoticeInput
	published int64
}

func (s *fakeStore) List(_ context.Context, filter NoticeFilter) ([]Notice, int, error) {
	s.filter = filter
	return s.items, len(s.items), nil
}
func (s *fakeStore) Get(_ context.Context, id int64) (Notice, error) {
	return Notice{ID: id, Title: "值班通知"}, nil
}
func (s *fakeStore) Save(_ context.Context, _ int64, input NoticeInput) (Notice, error) {
	s.saved = input
	return Notice{ID: 12, Title: input.Title, Published: input.Published}, nil
}
func (s *fakeStore) Delete(context.Context, int64) error { return nil }
func (s *fakeStore) Publish(_ context.Context, id int64) (Notice, error) {
	s.published = id
	return Notice{ID: id, Published: true}, nil
}

func TestNoticeListForwardsLegacyFilters(t *testing.T) {
	store := &fakeStore{items: []Notice{{ID: 3, Title: "系统升级通知", NoticeType: "system"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/system/admin_office/notice/?keywords=%E5%8D%87%E7%BA%A7&notice_type=system&page=2&limit=15", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "系统升级通知") {
		t.Fatalf("unexpected response: %d %s", recorder.Code, recorder.Body.String())
	}
	if store.filter.Search != "升级" || store.filter.NoticeType != "system" || store.filter.Page != 2 || store.filter.Limit != 15 {
		t.Fatalf("unexpected filter: %#v", store.filter)
	}
}

func TestCreateNoticeCapturesAudienceAndAuthor(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	form := url.Values{"title": {"系统停机通知"}, "content": {"今晚维护"}, "notice_type": {"urgent"}, "is_top": {"on"}, "target_department_ids": {"2,3"}, "target_user_ids": {"5,7"}}
	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/system/admin_office/notice/create/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "公告创建成功") {
		t.Fatalf("unexpected response: %d %s", recorder.Code, recorder.Body.String())
	}
	if store.saved.Title != "系统停机通知" || store.saved.NoticeType != "urgent" || !store.saved.Top || len(store.saved.DepartmentIDs) != 2 || len(store.saved.UserIDs) != 2 {
		t.Fatalf("unexpected input: %#v", store.saved)
	}
}

func TestPublishNoticeUsesPathID(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, "/system/admin_office/notice/24/publish/", nil))
	if recorder.Code != http.StatusOK || store.published != 24 || !strings.Contains(recorder.Body.String(), "公告发布成功") {
		t.Fatalf("unexpected response: %d id=%d %s", recorder.Code, store.published, recorder.Body.String())
	}
}

func TestCreateNoticeRejectsShortTitleLikeLegacyForm(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 8, true })).Register(mux)
	form := url.Values{"title": {"太短"}, "content": {"今晚维护"}}
	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/system/admin_office/notice/create/", strings.NewReader(form.Encode()))
	request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	mux.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusBadRequest || !strings.Contains(recorder.Body.String(), "公告标题长度不能少于5个字符") {
		t.Fatalf("unexpected response: %d %s", recorder.Code, recorder.Body.String())
	}
}
