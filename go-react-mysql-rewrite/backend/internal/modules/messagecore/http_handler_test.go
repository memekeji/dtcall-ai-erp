package messagecore

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

type fakeStore struct {
	items                []Message
	filter               Filter
	listedUser           int64
	readUser             int64
	readID               int64
	conversations        []Conversation
	conversationMessages []ConversationMessage
	conversationInput    ConversationInput
	sentConversationID   int64
	sentContent          string
	conversationReadID   int64
	pinnedConversationID int64
	pinned               bool
	addedMemberIDs       []int64
	removedMemberID      int64
}

type conversationStreamRecorder struct {
	*httptest.ResponseRecorder
	flushed chan struct{}
}

func (r *conversationStreamRecorder) Flush() {
	r.ResponseRecorder.Flush()
	select {
	case r.flushed <- struct{}{}:
	default:
	}
}

type streamingStore struct {
	fakeStore
	calls  int
	polled chan struct{}
}

func (s *streamingStore) ListConversationMessages(_ context.Context, _ int64, _ int64) ([]ConversationMessage, error) {
	s.calls++
	if s.calls == 2 {
		close(s.polled)
	}
	if s.calls < 2 {
		return []ConversationMessage{{ID: 10, ConversationID: 7, Content: "已加载消息"}}, nil
	}
	return []ConversationMessage{{ID: 10, ConversationID: 7, Content: "已加载消息"}, {ID: 11, ConversationID: 7, Content: "新增消息"}}, nil
}

func (s *fakeStore) List(_ context.Context, userID int64, filter Filter) ([]Message, int, error) {
	s.listedUser, s.filter = userID, filter
	return s.items, len(s.items), nil
}

func (s *fakeStore) MarkRead(_ context.Context, userID, messageID int64) error {
	s.readUser, s.readID = userID, messageID
	return nil
}

func (s *fakeStore) UnreadCount(_ context.Context, _ int64) (int, error) { return 2, nil }

func (s *fakeStore) ListConversations(_ context.Context, _ int64) ([]Conversation, error) {
	return s.conversations, nil
}
func (s *fakeStore) CreateConversation(_ context.Context, _ int64, input ConversationInput) (Conversation, error) {
	s.conversationInput = input
	return Conversation{ID: 7, ConversationType: input.ConversationType, Name: input.Name}, nil
}
func (s *fakeStore) ListConversationMessages(_ context.Context, _ int64, _ int64) ([]ConversationMessage, error) {
	return s.conversationMessages, nil
}
func (s *fakeStore) SendConversationMessage(_ context.Context, _ int64, conversationID int64, input ConversationMessageInput) (ConversationMessage, error) {
	s.sentConversationID, s.sentContent = conversationID, input.Content
	return ConversationMessage{ID: 11, ConversationID: conversationID, Content: input.Content, MessageType: input.MessageType}, nil
}
func (s *fakeStore) MarkConversationRead(_ context.Context, _ int64, conversationID int64) (int, error) {
	s.conversationReadID = conversationID
	return 2, nil
}

func (s *fakeStore) AddConversationMembers(_ context.Context, _ int64, _ int64, userIDs []int64) ([]ConversationMember, error) {
	s.addedMemberIDs = userIDs
	return []ConversationMember{{UserID: userIDs[0], Role: "member"}}, nil
}
func (s *fakeStore) RemoveConversationMember(_ context.Context, _ int64, _ int64, userID int64) error {
	s.removedMemberID = userID
	return nil
}
func (s *fakeStore) SetConversationPinned(_ context.Context, _ int64, conversationID int64, pinned bool) error {
	s.pinnedConversationID, s.pinned = conversationID, pinned
	return nil
}
func (s *fakeStore) ListConversationReceipts(_ context.Context, _ int64, _ int64, _ int64) ([]ConversationReceipt, error) {
	return []ConversationReceipt{{UserID: 2, Status: "read"}}, nil
}

func TestCurrentUserCanListMessagesFilterAndMarkRead(t *testing.T) {
	store := &fakeStore{items: []Message{{ID: 12, Title: "审批已通过", CategoryType: "approval", IsRead: false, Category: &Category{ID: 4, Name: "审批通知", Code: "approval", Type: "approval"}, Sender: &Sender{ID: 2, Username: "manager", Name: "管理员"}}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/message/messages/?search=%E5%AE%A1%E6%89%B9&category_type=approval&is_read=false&is_starred=true", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "审批已通过") || !strings.Contains(listed.Body.String(), "\"count\":1") || !strings.Contains(listed.Body.String(), "\"category\":{\"id\":4") || !strings.Contains(listed.Body.String(), "\"sender\":{\"id\":2") {
		t.Fatalf("list response: %d %s", listed.Code, listed.Body.String())
	}
	if store.listedUser != 9 || store.filter.Search != "审批" || store.filter.CategoryType != "approval" || store.filter.IsRead == nil || *store.filter.IsRead || store.filter.IsStarred == nil || !*store.filter.IsStarred {
		t.Fatalf("unexpected list filter: user=%d filter=%#v", store.listedUser, store.filter)
	}

	marked := httptest.NewRecorder()
	mux.ServeHTTP(marked, httptest.NewRequest(http.MethodPost, "/message/messages/12/read/", nil))
	if marked.Code != http.StatusOK || store.readUser != 9 || store.readID != 12 || !strings.Contains(marked.Body.String(), "success") {
		t.Fatalf("read response: %d %s user=%d id=%d", marked.Code, marked.Body.String(), store.readUser, store.readID)
	}
}

func TestUnreadCountUsesCurrentUser(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/message/unread-count/", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), "\"unread_count\":2") {
		t.Fatalf("count response: %d %s", recorder.Code, recorder.Body.String())
	}
}

func TestConversationAPIsCreateSendAndMarkReadForCurrentMember(t *testing.T) {
	store := &fakeStore{conversations: []Conversation{{ID: 7, ConversationType: "direct", Name: "采购沟通", MemberCount: 2, UnreadCount: 1}}, conversationMessages: []ConversationMessage{{ID: 10, ConversationID: 7, Content: "请确认交期", MessageType: "text", Sender: &Sender{ID: 2, Name: "采购员"}}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	for _, request := range []*http.Request{
		httptest.NewRequest(http.MethodGet, "/message/conversations/", nil),
		httptest.NewRequest(http.MethodPost, "/message/conversations/", strings.NewReader(`{"conversation_type":"direct","member_ids":[2]}`)),
		httptest.NewRequest(http.MethodGet, "/message/conversations/7/messages/", nil),
		httptest.NewRequest(http.MethodPost, "/message/conversations/7/messages/", strings.NewReader(`{"content":"今天发货","message_type":"text"}`)),
		httptest.NewRequest(http.MethodPost, "/message/conversations/7/read/", nil),
	} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, request)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("conversation API failed: %s %d %s", request.URL.Path, recorder.Code, recorder.Body.String())
		}
	}
	if store.conversationInput.ConversationType != "direct" || len(store.conversationInput.MemberIDs) != 1 || store.sentConversationID != 7 || store.sentContent != "今天发货" || store.conversationReadID != 7 {
		t.Fatalf("conversation actions were not passed to store: %#v, conversation=%d content=%q read=%d", store.conversationInput, store.sentConversationID, store.sentContent, store.conversationReadID)
	}
}

func TestConversationMemberPinAndReceiptAPIs(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	requests := []*http.Request{
		httptest.NewRequest(http.MethodPost, "/message/conversations/7/members/", strings.NewReader(`{"user_ids":[21]}`)),
		httptest.NewRequest(http.MethodDelete, "/message/conversations/7/members/21/", nil),
		httptest.NewRequest(http.MethodPost, "/message/conversations/7/pin/", strings.NewReader(`{"is_pinned":true}`)),
		httptest.NewRequest(http.MethodGet, "/message/conversations/7/messages/10/receipts/", nil),
	}
	for _, request := range requests {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, request)
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("conversation collaboration API failed: %s %d %s", request.URL.Path, recorder.Code, recorder.Body.String())
		}
	}
	if len(store.addedMemberIDs) != 1 || store.addedMemberIDs[0] != 21 || store.removedMemberID != 21 || store.pinnedConversationID != 7 || !store.pinned {
		t.Fatalf("unexpected member operation: added=%v removed=%d pinned=%d/%v", store.addedMemberIDs, store.removedMemberID, store.pinnedConversationID, store.pinned)
	}
}

func TestConversationStreamPublishesNewMessageAndStopsWithClient(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	store := &streamingStore{polled: make(chan struct{})}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true }), WithConversationStreamInterval(time.Millisecond)).Register(mux)
	recorder := &conversationStreamRecorder{ResponseRecorder: httptest.NewRecorder(), flushed: make(chan struct{}, 4)}
	done := make(chan struct{})
	go func() {
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/message/conversations/7/stream/", nil).WithContext(ctx))
		close(done)
	}()
	select {
	case <-recorder.flushed:
	case <-time.After(time.Second):
		t.Fatal("conversation stream did not flush its connection event")
	}
	select {
	case <-store.polled:
	case <-time.After(time.Second):
		t.Fatal("conversation stream did not poll for new messages")
	}
	select {
	case <-recorder.flushed:
	case <-time.After(time.Second):
		t.Fatal("conversation stream did not flush its message event")
	}
	cancel()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("conversation stream did not stop after client cancellation")
	}
	if contentType := recorder.Header().Get("Content-Type"); !strings.HasPrefix(contentType, "text/event-stream") {
		t.Fatalf("unexpected stream content type: %q", contentType)
	}
	if body := recorder.Body.String(); !strings.Contains(body, "event: conversation.message") || !strings.Contains(body, "新增消息") || strings.Contains(body, `"id":10`) {
		t.Fatalf("unexpected conversation stream: %s", body)
	}
}

func TestConversationCreationCompatibilityAliases(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	for path, body := range map[string]string{
		"/message/conversations/direct/": `{"user_id":2}`,
		"/message/conversations/groups/": `{"name":"项目群","member_ids":[2,3]}`,
	} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodPost, path, strings.NewReader(body)))
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("alias failed: %s %d %s", path, recorder.Code, recorder.Body.String())
		}
	}
}
