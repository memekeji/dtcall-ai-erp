package adminoffice

import (
	"context"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	rooms        []Room
	reservations []Reservation
	documents    []Document
}

func (s *fakeStore) ListRooms(context.Context) ([]Room, error) { return s.rooms, nil }
func (s *fakeStore) SaveRoom(_ context.Context, room Room) (Room, error) {
	room.ID = 1
	return room, nil
}
func (s *fakeStore) DeleteRoom(context.Context, int64) error { return nil }
func (s *fakeStore) ListReservations(context.Context, int64, bool) ([]Reservation, error) {
	return s.reservations, nil
}
func (s *fakeStore) SaveReservation(_ context.Context, userID int64, input ReservationInput) (Reservation, error) {
	return Reservation{ID: 1, RoomID: input.RoomID, OrganizerID: userID, Title: input.Title, StartTime: input.StartTime, EndTime: input.EndTime, Status: "pending"}, nil
}
func (s *fakeStore) DeleteReservation(context.Context, int64, int64, bool) error { return nil }
func (s *fakeStore) DecideReservation(context.Context, int64, int64, string) (Reservation, error) {
	return Reservation{ID: 1, Status: "approved"}, nil
}
func (s *fakeStore) ListSeals(context.Context) ([]Seal, error)    { return nil, nil }
func (s *fakeStore) SaveSeal(context.Context, Seal) (Seal, error) { return Seal{ID: 1}, nil }
func (s *fakeStore) DeleteSeal(context.Context, int64) error      { return nil }
func (s *fakeStore) ListSealApplications(context.Context, int64, bool) ([]SealApplication, error) {
	return nil, nil
}
func (s *fakeStore) SaveSealApplication(context.Context, int64, SealApplicationInput) (SealApplication, error) {
	return SealApplication{ID: 1}, nil
}
func (s *fakeStore) DeleteSealApplication(context.Context, int64, int64, bool) error { return nil }
func (s *fakeStore) DecideSealApplication(context.Context, int64, int64, string, string) (SealApplication, error) {
	return SealApplication{ID: 1, Status: "approved"}, nil
}
func (s *fakeStore) ListCategories(context.Context) ([]DocumentCategory, error) { return nil, nil }
func (s *fakeStore) SaveCategory(context.Context, DocumentCategory) (DocumentCategory, error) {
	return DocumentCategory{ID: 1}, nil
}
func (s *fakeStore) DeleteCategory(context.Context, int64) error { return nil }
func (s *fakeStore) ListDocuments(context.Context, int64, bool) ([]Document, error) {
	return s.documents, nil
}
func (s *fakeStore) GetDocument(context.Context, int64, int64, bool) (Document, error) {
	return Document{ID: 1, Title: "制度"}, nil
}
func (s *fakeStore) SaveDocument(context.Context, int64, DocumentInput) (Document, error) {
	return Document{ID: 1, Title: "制度"}, nil
}
func (s *fakeStore) DeleteDocument(context.Context, int64, int64, bool) error { return nil }
func (s *fakeStore) DecideDocument(context.Context, int64, int64, string, string) (Document, error) {
	return Document{ID: 1, Status: "approved"}, nil
}

func currentUser(*http.Request) (int64, bool) { return 7, true }

func TestReservationRejectsOverlappingApprovedRoom(t *testing.T) {
	start := time.Date(2026, 8, 13, 9, 0, 0, 0, time.Local)
	store := &fakeStore{reservations: []Reservation{{ID: 11, RoomID: 2, Status: "approved", StartTime: start, EndTime: start.Add(time.Hour)}}}
	h := NewHandler(store, WithCurrentUser(currentUser))
	form := url.Values{"room_id": {"2"}, "title": {"冲突会议"}, "start_time": {"2026-08-13 09:30:00"}, "end_time": {"2026-08-13 10:30:00"}}
	req := httptest.NewRequest(http.MethodPost, "/system/admin_office/meeting_reservation/create/", strings.NewReader(form.Encode()))
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	writer := httptest.NewRecorder()
	h.Register(http.NewServeMux())
	h.createReservation(writer, req)
	if !strings.Contains(writer.Body.String(), "已被占用") {
		t.Fatalf("期望冲突提示，得到 %s", writer.Body.String())
	}
}

func TestLegacyRoutesRegisterMeetingSealAndDocumentActions(t *testing.T) {
	h := NewHandler(&fakeStore{}, WithCurrentUser(currentUser))
	mux := http.NewServeMux()
	h.Register(mux)
	for _, path := range []string{"/system/admin_office/meeting_room/", "/system/admin_office/seal/", "/system/admin_office/document/", "/system/admin_office/document_category/"} {
		response := httptest.NewRecorder()
		mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, path, nil))
		if response.Code != http.StatusOK {
			t.Fatalf("%s 返回 %d", path, response.Code)
		}
	}
}

func TestDocumentDetailSupportsOriginalLegacyPath(t *testing.T) {
	h := NewHandler(&fakeStore{}, WithCurrentUser(currentUser))
	mux := http.NewServeMux()
	h.Register(mux)
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "/system/admin_office/document/1/", nil))
	if response.Code != http.StatusOK {
		t.Fatalf("旧公文详情路由返回 %d: %s", response.Code, response.Body.String())
	}
	if !strings.Contains(response.Body.String(), "制度") {
		t.Fatalf("旧公文详情路由未返回详情: %s", response.Body.String())
	}
}
