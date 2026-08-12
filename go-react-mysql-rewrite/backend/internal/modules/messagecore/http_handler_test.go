package messagecore

import (
	"bytes"
	"context"
	"encoding/json"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/gorilla/websocket"
)

func TestCardActionResultSupportsPythonCardActions(t *testing.T) {
	tests := []struct {
		action, module, wantAction, wantURL string
	}{
		{"view", "project", "", "/project/detail/12/"},
		{"preview", "file", "preview", "/disk/file/preview/12/"},
		{"download", "file", "download", "/disk/file/download/12/"},
		{"sign", "contract", "", "/customer/orders/12/detail/"},
		{"complete", "task", "", "/task/detail/12/"},
	}
	for _, tt := range tests {
		got := cardActionResult(CardActionInput{Action: tt.action, Module: tt.module, ItemID: 12})
		if got["success"] != true || got["url"] != tt.wantURL {
			t.Fatalf("%s/%s: %#v", tt.action, tt.module, got)
		}
		if tt.wantAction != "" && got["action"] != tt.wantAction {
			t.Fatalf("%s/%s action: %#v", tt.action, tt.module, got)
		}
	}
}

func TestConversationWebSocketSendEvent(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	server := httptest.NewServer(mux)
	defer server.Close()
	wsURL := "ws" + strings.TrimPrefix(server.URL, "http") + "/ws/message/conversations/7/"
	conn, _, err := websocket.DefaultDialer.Dial(wsURL, nil)
	if err != nil {
		t.Fatalf("WebSocket连接失败: %v", err)
	}
	defer conn.Close()
	if err := conn.WriteJSON(map[string]any{"action": "send", "content": "在线消息"}); err != nil {
		t.Fatalf("发送动作失败: %v", err)
	}
	var event map[string]any
	if err := conn.ReadJSON(&event); err != nil {
		t.Fatalf("读取事件失败: %v", err)
	}
	if event["type"] != "message" || event["conversation_id"] != float64(7) {
		t.Fatalf("事件格式不符: %#v", event)
	}
}

func TestMarkMessagesReadRoute(t *testing.T) {
	store := &fakeStore{}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/message/mark-read/", strings.NewReader(`{"message_ids":[4,5]}`))
	mux.ServeHTTP(rec, req)
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"status":"success"`) || store.readID != 5 {
		t.Fatalf("批量已读失败: %d %s read=%d", rec.Code, rec.Body.String(), store.readID)
	}
}

func TestOALegacyMessageRoutesReuseCurrentMessageReadState(t *testing.T) {
	store := &fakeStore{items: []Message{{ID: 4, Title: "OA 通知"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	listed := httptest.NewRecorder()
	mux.ServeHTTP(listed, httptest.NewRequest(http.MethodGet, "/oa/message/list/", nil))
	if listed.Code != http.StatusOK || !strings.Contains(listed.Body.String(), "OA 通知") {
		t.Fatalf("OA 消息列表路由失败: %d %s", listed.Code, listed.Body.String())
	}
	read := httptest.NewRecorder()
	mux.ServeHTTP(read, httptest.NewRequest(http.MethodPost, "/oa/message/view/4/", nil))
	if read.Code != http.StatusOK || store.readID != 4 {
		t.Fatalf("OA 消息已读路由失败: %d %s", read.Code, read.Body.String())
	}
}

func TestMessageAIAnalysisRoute(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{analysis: MessageAIAnalysis{Summary: "审批提醒", SuggestedReplies: []string{"马上处理"}, Cached: true}}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	rec := httptest.NewRecorder()
	mux.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/message/ai/analyze/3/", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"summary":"审批提醒"`) || !strings.Contains(rec.Body.String(), `"cached":true`) {
		t.Fatalf("消息AI分析失败: %d %s", rec.Code, rec.Body.String())
	}
}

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
	sentMessageType      string
	sentMetadata         json.RawMessage
	conversationReadID   int64
	pinnedConversationID int64
	pinned               bool
	addedMemberIDs       []int64
	removedMemberID      int64
	contacts             []Contact
	contactUser          int64
	contactKeyword       string
	contactLimit         int
	analysis             MessageAIAnalysis
}

func (s *fakeStore) ListCategories(_ context.Context, _ string, _, _ int) ([]MessageCategory, int, error) {
	return []MessageCategory{{ID: 1, Name: "系统通知", Code: "system", Type: "system", IsActive: true}}, 1, nil
}
func (s *fakeStore) ListAllCategories(ctx context.Context) ([]MessageCategory, error) {
	items, _, err := s.ListCategories(ctx, "", 1, 200)
	return items, err
}
func (s *fakeStore) GetNotificationPreference(_ context.Context, _ int64) (NotificationPreference, error) {
	return NotificationPreference{ID: 1, EnableEmail: true, EnableBrowser: true, NotifyAnnouncement: true, NotifyApproval: true, NotifyTask: true, NotifyComment: true, NotifySystem: true}, nil
}
func (s *fakeStore) SaveNotificationPreference(_ context.Context, _ int64, _ map[string]any) (NotificationPreference, error) {
	return NotificationPreference{ID: 1, EnableEmail: false}, nil
}
func (s *fakeStore) MessageStats(_ context.Context, _ int64) (MessageStats, error) {
	return MessageStats{CategoryStats: map[string]CategoryStat{"system": {Name: "系统通知"}}}, nil
}
func (s *fakeStore) RecallConversationMessage(_ context.Context, _, _, messageID int64) (ConversationMessage, error) {
	return ConversationMessage{ID: messageID, MessageType: "system", Content: "[消息已撤回]"}, nil
}
func (s *fakeStore) Collaboration(_ context.Context, _, targetID int64) (Collaboration, error) {
	return Collaboration{TargetUser: CollaborationTarget{ID: targetID, Name: "目标用户"}, Modules: []CollaborationModule{}}, nil
}
func (s *fakeStore) ShareContent(_ context.Context, _ int64, module, _, _ string, _ int) (ShareContent, error) {
	return ShareContent{Results: []ShareItem{}, TypeFilters: []ShareTypeFilter{{ID: "all", Label: "全部"}}}, nil
}
func (s *fakeStore) CardAction(_ context.Context, _ int64, input CardActionInput) (map[string]any, error) {
	return map[string]any{"success": true, "url": "/" + input.Module + "/detail/" + strconv.FormatInt(input.ItemID, 10) + "/"}, nil
}
func (s *fakeStore) AnalyzeMessage(_ context.Context, _ int64, _ int64, _ bool) (MessageAIAnalysis, error) {
	if s.analysis.Summary == "" {
		return MessageAIAnalysis{Summary: "消息摘要", SuggestedReplies: []string{"收到"}}, nil
	}
	return s.analysis, nil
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
	s.sentConversationID, s.sentContent, s.sentMessageType, s.sentMetadata = conversationID, input.Content, input.MessageType, input.Metadata
	return ConversationMessage{ID: 11, ConversationID: conversationID, Content: input.Content, MessageType: input.MessageType, Metadata: input.Metadata}, nil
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
func (s *fakeStore) ListContacts(_ context.Context, userID int64, keyword string, limit int) ([]Contact, error) {
	s.contactUser, s.contactKeyword, s.contactLimit = userID, keyword, limit
	return s.contacts, nil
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

func TestContactsSupportsSearchAndGroupedResponse(t *testing.T) {
	store := &fakeStore{contacts: []Contact{{ID: 2, Username: "li", Name: "李四", DepartmentID: 3, DepartmentName: "销售部"}, {ID: 4, Username: "wang", Name: "王五"}}}
	mux := http.NewServeMux()
	NewHandler(store, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, "/message/contacts/?q=李&grouped=1", nil))
	if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"groups"`) || !strings.Contains(recorder.Body.String(), `"department-3"`) || !strings.Contains(recorder.Body.String(), `"ungrouped"`) {
		t.Fatalf("contacts response: %d %s", recorder.Code, recorder.Body.String())
	}
	if store.contactUser != 9 || store.contactKeyword != "李" || store.contactLimit != 300 {
		t.Fatalf("unexpected contact query: user=%d keyword=%q limit=%d", store.contactUser, store.contactKeyword, store.contactLimit)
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

func TestConversationAttachmentUploadStoresSafeMetadataAndSendsFileMessage(t *testing.T) {
	store := &fakeStore{}
	root := t.TempDir()
	mux := http.NewServeMux()
	NewHandler(store, WithUploadRoot(root), WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	body := &bytes.Buffer{}
	writer := multipart.NewWriter(body)
	part, err := writer.CreateFormFile("file", `..\\报价单.pdf`)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := part.Write([]byte("quotation")); err != nil {
		t.Fatal(err)
	}
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}
	recorder := httptest.NewRecorder()
	request := httptest.NewRequest(http.MethodPost, "/message/conversations/7/messages/upload/", body)
	request.Header.Set("Content-Type", writer.FormDataContentType())
	mux.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusOK {
		t.Fatalf("附件上传状态错误: %d %s", recorder.Code, recorder.Body.String())
	}
	if store.sentConversationID != 7 || store.sentMessageType != "file" || store.sentContent != "报价单.pdf" {
		t.Fatalf("附件未按文件消息发送: %#v", store)
	}
	var metadata map[string]any
	if err := json.Unmarshal(store.sentMetadata, &metadata); err != nil {
		t.Fatalf("附件元数据无效: %v", err)
	}
	if metadata["file_name"] != "报价单.pdf" || metadata["file_size"] != float64(len("quotation")) {
		t.Fatalf("附件元数据不完整: %#v", metadata)
	}
	filePath, _ := metadata["file_path"].(string)
	if filePath == "" || filepath.IsAbs(filePath) || filepath.Base(filePath) == "报价单.pdf" {
		t.Fatalf("附件路径不安全: %q", filePath)
	}
	if saved, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(filePath))); err != nil || string(saved) != "quotation" {
		t.Fatalf("附件未安全落盘: %v %q", err, saved)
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

func TestMessageExtensionAPIsExposeDjangoCompatibilityRoutes(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(&fakeStore{}, WithCurrentUser(func(*http.Request) (int64, bool) { return 9, true })).Register(mux)

	requests := []*http.Request{
		httptest.NewRequest(http.MethodGet, "/message/categories/?search=%E5%AE%A1%E6%89%B9", nil),
		httptest.NewRequest(http.MethodGet, "/message/categories/all/", nil),
		httptest.NewRequest(http.MethodGet, "/message/categories/1/", nil),
		httptest.NewRequest(http.MethodGet, "/message/preferences/", nil),
		httptest.NewRequest(http.MethodGet, "/message/preferences/1/", nil),
		httptest.NewRequest(http.MethodPatch, "/message/preferences/1/", strings.NewReader(`{"enable_email":false}`)),
		httptest.NewRequest(http.MethodPost, "/message/preferences/update_settings/", strings.NewReader(`{"notify_task":false}`)),
		httptest.NewRequest(http.MethodGet, "/message/stats/", nil),
		httptest.NewRequest(http.MethodPost, "/message/conversations/7/messages/10/recall/", nil),
		httptest.NewRequest(http.MethodGet, "/message/collaboration/?target_user_id=2", nil),
		httptest.NewRequest(http.MethodGet, "/message/share/content/?module=project", nil),
		httptest.NewRequest(http.MethodPost, "/message/card/action/", strings.NewReader(`{"action":"view","module":"project","item_id":8}`)),
	}
	for _, request := range requests {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, request)
		if recorder.Code != http.StatusOK {
			t.Fatalf("extension route failed: %s %d %s", request.URL.Path, recorder.Code, recorder.Body.String())
		}
	}
}
