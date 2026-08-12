package messagecore

import (
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

const maxConversationAttachmentSize int64 = 50 * 1024 * 1024

func (h Handler) Register(mux *http.ServeMux) {
	mux.HandleFunc("/ws/message/conversations/", h.conversationWebSocket)
	h.handle(mux, "GET /message/categories/", h.listCategories)
	h.handle(mux, "GET /message/categories/all/", h.listAllCategories)
	h.handle(mux, "GET /message/categories/{id}/", h.getCategory)
	h.handle(mux, "GET /message/preferences/", h.getNotificationPreference)
	h.handle(mux, "GET /message/preferences/{id}/", h.getNotificationPreference)
	h.handle(mux, "POST /message/preferences/", h.saveNotificationPreference)
	h.handle(mux, "PUT /message/preferences/{id}/", h.saveNotificationPreference)
	h.handle(mux, "PATCH /message/preferences/{id}/", h.saveNotificationPreference)
	h.handle(mux, "POST /message/preferences/update_settings/", h.saveNotificationPreference)
	h.handle(mux, "GET /message/stats/", h.messageStats)
	h.handle(mux, "GET /message/messages/", h.list)
	h.handle(mux, "POST /message/messages/{id}/read/", h.markRead)
	// Python OA message routes are legacy entry points into the same inbox.
	h.handle(mux, "GET /oa/message/list/", h.list)
	h.handle(mux, "GET /oa/message/view/{id}/", h.markRead)
	h.handle(mux, "POST /oa/message/view/{id}/", h.markRead)
	h.handle(mux, "POST /message/mark-read/", h.markMessagesRead)
	h.handle(mux, "POST /message/ai/analyze/{id}/", h.analyzeMessage)
	h.handle(mux, "GET /message/unread-count/", h.unreadCount)
	h.handle(mux, "GET /message/contacts/", h.contacts)
	h.handle(mux, "GET /message/conversations/", h.listConversations)
	h.handle(mux, "POST /message/conversations/", h.createConversation)
	// Without a trailing slash these fixed paths do not conflict with the
	// wildcard conversation message routes in Go's ServeMux.
	h.handle(mux, "POST /message/conversations/direct", h.createDirectConversation)
	h.handle(mux, "POST /message/conversations/groups", h.createGroupConversation)
	h.handle(mux, "GET /message/conversations/{id}/messages/", h.listConversationMessages)
	h.handle(mux, "GET /message/conversations/{id}/stream/", h.conversationStream)
	h.handle(mux, "POST /message/conversations/{id}/messages/", h.postConversationMessage)
	h.handle(mux, "GET /message/conversations/{id}/attachments/{name}/", h.downloadConversationAttachment)
	h.handle(mux, "POST /message/conversations/{id}/read/", h.markConversationRead)
	h.handle(mux, "POST /message/conversations/{id}/members/", h.addConversationMembers)
	h.handle(mux, "DELETE /message/conversations/{id}/members/{user_id}/", h.removeConversationMember)
	h.handle(mux, "POST /message/conversations/{id}/pin/", h.pinConversation)
	h.handle(mux, "GET /message/conversations/{id}/messages/{message_id}/receipts/", h.conversationReceipts)
	h.handle(mux, "POST /message/conversations/{id}/messages/{message_id}/recall/", h.recallConversationMessage)
	h.handle(mux, "GET /message/collaboration/", h.collaboration)
	h.handle(mux, "GET /message/share/content/", h.shareContent)
	h.handle(mux, "POST /message/card/action/", h.cardAction)
}

func (h Handler) extensionStore(writer http.ResponseWriter) (MessageExtensionStore, bool) {
	store, ok := h.store.(MessageExtensionStore)
	if !ok {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息扩展功能不可用"})
	}
	return store, ok
}

func (h Handler) listCategories(writer http.ResponseWriter, request *http.Request) {
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	page, _ := strconv.Atoi(request.URL.Query().Get("page"))
	if page < 1 {
		page = 1
	}
	pageSize, _ := strconv.Atoi(request.URL.Query().Get("page_size"))
	if pageSize < 1 {
		pageSize = 20
	}
	items, count, err := store.ListCategories(request.Context(), strings.TrimSpace(request.URL.Query().Get("search")), page, pageSize)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息分类加载失败", "count": 0, "results": []MessageCategory{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 200, "msg": "success", "count": count, "results": items})
}

func (h Handler) listAllCategories(writer http.ResponseWriter, request *http.Request) {
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	items, err := store.ListAllCategories(request.Context())
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息分类加载失败", "results": []MessageCategory{}})
		return
	}
	writeJSON(writer, map[string]any{"code": 200, "msg": "success", "results": items})
}

func (h Handler) getCategory(writer http.ResponseWriter, request *http.Request) {
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	id, err := strconv.ParseInt(request.PathValue("id"), 10, 64)
	if err != nil || id < 1 {
		writeJSON(writer, map[string]any{"code": 404, "msg": "消息分类不存在"})
		return
	}
	items, err := store.ListAllCategories(request.Context())
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息分类加载失败"})
		return
	}
	for _, item := range items {
		if item.ID == id {
			writeJSON(writer, map[string]any{"code": 200, "msg": "success", "data": item})
			return
		}
	}
	writeJSON(writer, map[string]any{"code": 404, "msg": "消息分类不存在"})
}

func (h Handler) getNotificationPreference(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	if !loggedIn {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	preference, err := store.GetNotificationPreference(request.Context(), userID)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "通知偏好加载失败"})
		return
	}
	writeJSON(writer, map[string]any{"code": 200, "msg": "success", "data": preference})
}

func (h Handler) saveNotificationPreference(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	if !loggedIn {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	values := map[string]any{}
	if json.NewDecoder(request.Body).Decode(&values) != nil {
		writeJSON(writer, map[string]any{"code": 400, "msg": "偏好参数错误"})
		return
	}
	preference, err := store.SaveNotificationPreference(request.Context(), userID, values)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 400, "msg": "偏好保存失败"})
		return
	}
	writeJSON(writer, map[string]any{"code": 200, "msg": "保存成功", "data": preference})
}

func (h Handler) messageStats(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	if !loggedIn {
		writeJSON(writer, MessageStats{CategoryStats: map[string]CategoryStat{}})
		return
	}
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	stats, err := store.MessageStats(request.Context(), userID)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息统计加载失败"})
		return
	}
	writeJSON(writer, stats)
}

func (h Handler) recallConversationMessage(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	conversationID, valid := conversationID(request)
	messageID, messageErr := strconv.ParseInt(request.PathValue("message_id"), 10, 64)
	if !loggedIn {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid || messageErr != nil || messageID < 1 {
		conversationOut(writer, 1, "消息不存在", nil)
		return
	}
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	message, err := store.RecallConversationMessage(request.Context(), userID, conversationID, messageID)
	if err != nil {
		conversationOut(writer, 1, "撤回失败", nil)
		return
	}
	conversationOut(writer, 0, "撤回成功", map[string]any{"message": "撤回成功", "message_id": message.ID, "conversation_message": message})
}

func (h Handler) collaboration(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	targetID, err := strconv.ParseInt(request.URL.Query().Get("target_user_id"), 10, 64)
	if !loggedIn {
		writeJSON(writer, map[string]any{"error": "登录已过期"})
		return
	}
	if err != nil || targetID < 1 {
		writeJSON(writer, map[string]any{"error": "target_user_id必须是整数"})
		return
	}
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	result, err := store.Collaboration(request.Context(), userID, targetID)
	if err != nil {
		writeJSON(writer, map[string]any{"error": "目标用户不存在"})
		return
	}
	writeJSON(writer, result)
}

func (h Handler) shareContent(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	if !loggedIn {
		writeJSON(writer, map[string]any{"error": "登录已过期"})
		return
	}
	module := strings.TrimSpace(request.URL.Query().Get("module"))
	if module == "" {
		writeJSON(writer, map[string]any{"error": "缺少module参数"})
		return
	}
	supported := map[string]bool{"project": true, "customer": true, "contract": true, "approval": true, "task": true, "file": true, "disk": true, "production": true, "finance": true}
	if !supported[strings.ToLower(module)] {
		writeJSON(writer, map[string]any{"error": "不支持的模块"})
		return
	}
	pageSize, _ := strconv.Atoi(request.URL.Query().Get("page_size"))
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	result, err := store.ShareContent(request.Context(), userID, module, strings.TrimSpace(request.URL.Query().Get("search")), pageSize)
	if err != nil {
		writeJSON(writer, map[string]any{"error": "获取可分享内容失败"})
		return
	}
	writeJSON(writer, result)
}

func (h Handler) cardAction(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	if !loggedIn {
		writeJSON(writer, map[string]any{"success": false, "error": "登录已过期"})
		return
	}
	var input CardActionInput
	if json.NewDecoder(request.Body).Decode(&input) != nil || strings.TrimSpace(input.Action) == "" || strings.TrimSpace(input.Module) == "" || input.ItemID < 1 {
		writeJSON(writer, map[string]any{"success": false, "error": "参数不完整"})
		return
	}
	store, ok := h.extensionStore(writer)
	if !ok {
		return
	}
	result, err := store.CardAction(request.Context(), userID, input)
	if err != nil {
		writeJSON(writer, map[string]any{"success": false, "error": "卡片操作失败"})
		return
	}
	writeJSON(writer, result)
}

func (h Handler) conversationStore(writer http.ResponseWriter) (ConversationStore, bool) {
	store, ok := h.store.(ConversationStore)
	if !ok {
		conversationOut(writer, 1, "会话协作功能不可用", nil)
	}
	return store, ok
}

func (h Handler) addConversationMembers(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid {
		conversationOut(writer, 1, "会话不存在", nil)
		return
	}
	store, ok := h.conversationStore(writer)
	if !ok {
		return
	}
	var payload struct {
		UserIDs []int64 `json:"user_ids"`
	}
	if json.NewDecoder(request.Body).Decode(&payload) != nil || len(payload.UserIDs) == 0 {
		conversationOut(writer, 1, "成员参数错误", nil)
		return
	}
	members, err := store.AddConversationMembers(request.Context(), userID, conversationID, payload.UserIDs)
	if err != nil {
		conversationOut(writer, 1, "添加成员失败", nil)
		return
	}
	conversationOut(writer, 0, "success", members)
}

func (h Handler) removeConversationMember(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	memberID, memberErr := strconv.ParseInt(request.PathValue("user_id"), 10, 64)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid || memberErr != nil || memberID < 1 {
		conversationOut(writer, 1, "成员不存在", nil)
		return
	}
	store, ok := h.conversationStore(writer)
	if !ok {
		return
	}
	if err := store.RemoveConversationMember(request.Context(), userID, conversationID, memberID); err != nil {
		conversationOut(writer, 1, "移除成员失败", nil)
		return
	}
	conversationOut(writer, 0, "success", map[string]any{"removed": memberID})
}

func (h Handler) pinConversation(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid {
		conversationOut(writer, 1, "会话不存在", nil)
		return
	}
	store, ok := h.conversationStore(writer)
	if !ok {
		return
	}
	pinned := true
	var payload struct {
		IsPinned *bool `json:"is_pinned"`
	}
	if request.Body != nil && request.ContentLength != 0 && json.NewDecoder(request.Body).Decode(&payload) == nil && payload.IsPinned != nil {
		pinned = *payload.IsPinned
	}
	if err := store.SetConversationPinned(request.Context(), userID, conversationID, pinned); err != nil {
		conversationOut(writer, 1, "会话置顶失败", nil)
		return
	}
	conversationOut(writer, 0, "success", map[string]any{"conversation_id": conversationID, "is_pinned": pinned})
}

func (h Handler) conversationReceipts(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	messageID, messageErr := strconv.ParseInt(request.PathValue("message_id"), 10, 64)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid || messageErr != nil || messageID < 1 {
		conversationOut(writer, 1, "消息不存在", nil)
		return
	}
	store, ok := h.conversationStore(writer)
	if !ok {
		return
	}
	receipts, err := store.ListConversationReceipts(request.Context(), userID, conversationID, messageID)
	if err != nil {
		conversationOut(writer, 1, "消息回执加载失败", nil)
		return
	}
	read, unread := 0, 0
	for _, receipt := range receipts {
		if receipt.Status == "read" {
			read++
		} else {
			unread++
		}
	}
	conversationOut(writer, 0, "success", map[string]any{"message_id": messageID, "read_count": read, "unread_count": unread, "receipts": receipts})
}

func (h Handler) listConversations(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", []Conversation{})
		return
	}
	items, err := h.store.ListConversations(request.Context(), userID)
	if err != nil {
		conversationOut(writer, 1, "会话加载失败", []Conversation{})
		return
	}
	if conversationType := strings.TrimSpace(request.URL.Query().Get("conversation_type")); conversationType != "" {
		filtered := make([]Conversation, 0, len(items))
		for _, item := range items {
			if item.ConversationType == conversationType {
				filtered = append(filtered, item)
			}
		}
		items = filtered
	}
	conversationOut(writer, 0, "success", items)
}

func (h Handler) createConversation(writer http.ResponseWriter, request *http.Request) {
	aliasPath := strings.Trim(strings.TrimPrefix(request.URL.Path, "/message/conversations/"), "/")
	if aliasPath == "direct" {
		h.createDirectConversation(writer, request)
		return
	}
	if aliasPath == "groups" {
		h.createGroupConversation(writer, request)
		return
	}
	userID, ok := h.userID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	var input ConversationInput
	if json.NewDecoder(request.Body).Decode(&input) != nil {
		conversationOut(writer, 1, "会话参数错误", nil)
		return
	}
	input.ConversationType, input.Name = strings.TrimSpace(input.ConversationType), strings.TrimSpace(input.Name)
	if (input.ConversationType != "direct" && input.ConversationType != "group") || len(input.MemberIDs) == 0 || (input.ConversationType == "group" && input.Name == "") {
		conversationOut(writer, 1, "会话参数错误", nil)
		return
	}
	item, err := h.store.CreateConversation(request.Context(), userID, input)
	if err != nil {
		conversationOut(writer, 1, "创建会话失败", nil)
		return
	}
	conversationOut(writer, 0, "创建成功", item)
}

func (h Handler) createDirectConversation(writer http.ResponseWriter, request *http.Request) {
	var input struct {
		UserID int64 `json:"user_id"`
	}
	if json.NewDecoder(request.Body).Decode(&input) != nil || input.UserID < 1 {
		conversationOut(writer, 1, "单聊参数错误", nil)
		return
	}
	request.Body = http.NoBody
	h.createConversationWithInput(writer, request, ConversationInput{ConversationType: "direct", MemberIDs: []int64{input.UserID}})
}

func (h Handler) createGroupConversation(writer http.ResponseWriter, request *http.Request) {
	var input ConversationInput
	if json.NewDecoder(request.Body).Decode(&input) != nil {
		conversationOut(writer, 1, "群聊参数错误", nil)
		return
	}
	input.ConversationType = "group"
	input.Name = strings.TrimSpace(input.Name)
	if input.Name == "" {
		conversationOut(writer, 1, "群名称不能为空", nil)
		return
	}
	request.Body = http.NoBody
	h.createConversationWithInput(writer, request, input)
}

func (h Handler) createConversationWithInput(writer http.ResponseWriter, request *http.Request, input ConversationInput) {
	userID, ok := h.userID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	item, err := h.store.CreateConversation(request.Context(), userID, input)
	if err != nil {
		conversationOut(writer, 1, "创建会话失败", nil)
		return
	}
	conversationOut(writer, 0, "创建成功", item)
}

func (h Handler) listConversationMessages(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", []ConversationMessage{})
		return
	}
	if !valid {
		conversationOut(writer, 1, "会话不存在", []ConversationMessage{})
		return
	}
	items, err := h.store.ListConversationMessages(request.Context(), userID, conversationID)
	if err != nil {
		conversationOut(writer, 1, "会话消息加载失败", []ConversationMessage{})
		return
	}
	conversationOut(writer, 0, "success", items)
}

func (h Handler) conversationStream(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, http.StatusUnauthorized, "登录已过期", nil)
		return
	}
	if !valid {
		conversationOut(writer, http.StatusBadRequest, "会话不存在", nil)
		return
	}
	flusher, ok := writer.(http.Flusher)
	if !ok {
		http.Error(writer, "当前响应不支持实时流", http.StatusInternalServerError)
		return
	}
	initial, err := h.store.ListConversationMessages(request.Context(), userID, conversationID)
	if err != nil {
		conversationOut(writer, http.StatusForbidden, "您不是该会话成员", nil)
		return
	}
	writer.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	writer.Header().Set("Cache-Control", "no-cache")
	writer.Header().Set("Connection", "keep-alive")
	lastID := int64(0)
	for _, item := range initial {
		if item.ID > lastID {
			lastID = item.ID
		}
	}
	if _, err := fmt.Fprintf(writer, ": connected\n\n"); err != nil {
		return
	}
	flusher.Flush()
	interval := h.streamEvery
	if interval <= 0 {
		interval = 2 * time.Second
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		select {
		case <-request.Context().Done():
			return
		case <-ticker.C:
			items, err := h.store.ListConversationMessages(request.Context(), userID, conversationID)
			if err != nil {
				return
			}
			for _, item := range items {
				if item.ID <= lastID {
					continue
				}
				payload, err := json.Marshal(item)
				if err != nil {
					continue
				}
				if _, err := fmt.Fprintf(writer, "event: conversation.message\ndata: %s\n\n", payload); err != nil {
					return
				}
				lastID = item.ID
			}
			if len(items) == 0 || items[len(items)-1].ID <= lastID {
				if _, err := fmt.Fprint(writer, ": heartbeat\n\n"); err != nil {
					return
				}
			}
			flusher.Flush()
		}
	}
}

func (h Handler) sendConversationMessage(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	var input ConversationMessageInput
	if !valid || json.NewDecoder(request.Body).Decode(&input) != nil {
		conversationOut(writer, 1, "消息参数错误", nil)
		return
	}
	input.Content, input.MessageType = strings.TrimSpace(input.Content), strings.TrimSpace(input.MessageType)
	if input.Content == "" {
		conversationOut(writer, 1, "消息内容不能为空", nil)
		return
	}
	if input.MessageType == "" {
		input.MessageType = "text"
	}
	if input.MessageType != "text" && input.MessageType != "image" && input.MessageType != "file" && input.MessageType != "system" && input.MessageType != "task" {
		conversationOut(writer, 1, "消息类型错误", nil)
		return
	}
	item, err := h.store.SendConversationMessage(request.Context(), userID, conversationID, input)
	if err != nil {
		conversationOut(writer, 1, "发送消息失败", nil)
		return
	}
	conversationOut(writer, 0, "发送成功", item)
}

func (h Handler) postConversationMessage(writer http.ResponseWriter, request *http.Request) {
	if strings.HasSuffix(request.URL.Path, "/messages/upload/") {
		h.uploadConversationAttachment(writer, request)
		return
	}
	h.sendConversationMessage(writer, request)
}

func (h Handler) uploadConversationAttachment(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	conversationID, valid := conversationID(request)
	if !loggedIn {
		conversationOut(writer, http.StatusUnauthorized, "登录已过期", nil)
		return
	}
	if !valid {
		conversationOut(writer, http.StatusBadRequest, "会话不存在", nil)
		return
	}
	request.Body = http.MaxBytesReader(writer, request.Body, maxConversationAttachmentSize+1)
	if err := request.ParseMultipartForm(1 << 20); err != nil {
		conversationOut(writer, http.StatusBadRequest, "附件表单错误或文件超过50MB", nil)
		return
	}
	if request.MultipartForm != nil {
		defer request.MultipartForm.RemoveAll()
	}
	file, header, err := request.FormFile("file")
	if err != nil {
		conversationOut(writer, http.StatusBadRequest, "请选择要发送的文件", nil)
		return
	}
	defer file.Close()
	name := safeAttachmentName(header.Filename)
	if name == "" {
		conversationOut(writer, http.StatusBadRequest, "文件名无效", nil)
		return
	}
	relativePath, size, err := h.saveConversationAttachment(conversationID, filepath.Ext(name), file)
	if err != nil {
		if errors.Is(err, errAttachmentTooLarge) {
			conversationOut(writer, http.StatusBadRequest, "文件大小不能超过50MB", nil)
			return
		}
		conversationOut(writer, 1, "附件保存失败", nil)
		return
	}
	storedName := filepath.Base(filepath.FromSlash(relativePath))
	contentType := safeAttachmentContentType(header.Header.Get("Content-Type"), name)
	messageType := "file"
	if isPreviewableImage(name) {
		messageType = "image"
	}
	metadata, _ := json.Marshal(map[string]any{
		"file_name":    name,
		"file_path":    relativePath,
		"file_size":    size,
		"content_type": contentType,
		"file_url":     fmt.Sprintf("/message/conversations/%d/attachments/%s/", conversationID, storedName),
	})
	item, err := h.store.SendConversationMessage(request.Context(), userID, conversationID, ConversationMessageInput{Content: name, MessageType: messageType, Metadata: metadata})
	if err != nil {
		_ = os.Remove(filepath.Join(h.uploadRoot, filepath.FromSlash(relativePath)))
		conversationOut(writer, http.StatusForbidden, "您不是该会话成员", nil)
		return
	}
	conversationOut(writer, 0, "发送成功", item)
}

func (h Handler) downloadConversationAttachment(writer http.ResponseWriter, request *http.Request) {
	userID, loggedIn := h.userID(request)
	conversationID, valid := conversationID(request)
	name := filepath.Base(request.PathValue("name"))
	if !loggedIn {
		conversationOut(writer, http.StatusUnauthorized, "登录已过期", nil)
		return
	}
	if !valid || name == "." || name == "" || name != request.PathValue("name") {
		conversationOut(writer, http.StatusBadRequest, "附件不存在", nil)
		return
	}
	messages, err := h.store.ListConversationMessages(request.Context(), userID, conversationID)
	if err != nil {
		conversationOut(writer, http.StatusForbidden, "您不是该会话成员", nil)
		return
	}
	var attachment map[string]any
	for _, item := range messages {
		metadata := map[string]any{}
		if json.Unmarshal(item.Metadata, &metadata) != nil {
			continue
		}
		filePath, _ := metadata["file_path"].(string)
		if filepath.Base(filepath.FromSlash(filePath)) == name {
			attachment = metadata
			break
		}
	}
	if attachment == nil {
		conversationOut(writer, http.StatusNotFound, "附件不存在", nil)
		return
	}
	relativePath, _ := attachment["file_path"].(string)
	path, err := h.safeConversationAttachmentPath(relativePath)
	if err != nil {
		conversationOut(writer, http.StatusNotFound, "附件不存在", nil)
		return
	}
	file, err := os.Open(path)
	if err != nil {
		conversationOut(writer, http.StatusNotFound, "附件不存在", nil)
		return
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() {
		conversationOut(writer, http.StatusNotFound, "附件不存在", nil)
		return
	}
	originalName, _ := attachment["file_name"].(string)
	originalName = safeAttachmentName(originalName)
	if originalName == "" {
		originalName = "attachment" + filepath.Ext(name)
	}
	writer.Header().Set("X-Content-Type-Options", "nosniff")
	writer.Header().Set("Content-Type", safeAttachmentContentType("", originalName))
	writer.Header().Set("Content-Disposition", mime.FormatMediaType("attachment", map[string]string{"filename": originalName}))
	http.ServeContent(writer, request, originalName, info.ModTime(), file)
}

var errAttachmentTooLarge = errors.New("conversation attachment too large")

func (h Handler) saveConversationAttachment(conversationID int64, extension string, source io.Reader) (string, int64, error) {
	directory, err := h.conversationAttachmentDirectory(conversationID)
	if err != nil {
		return "", 0, err
	}
	name := randomAttachmentName(extension)
	relativePath := filepath.ToSlash(filepath.Join("conversations", strconv.FormatInt(conversationID, 10), name))
	temporary, err := os.CreateTemp(directory, ".upload-*")
	if err != nil {
		return "", 0, err
	}
	temporaryName := temporary.Name()
	size, copyErr := io.Copy(temporary, io.LimitReader(source, maxConversationAttachmentSize+1))
	closeErr := temporary.Close()
	if copyErr != nil || closeErr != nil || size > maxConversationAttachmentSize {
		_ = os.Remove(temporaryName)
		if copyErr != nil {
			return "", 0, copyErr
		}
		if closeErr != nil {
			return "", 0, closeErr
		}
		return "", 0, errAttachmentTooLarge
	}
	if err := os.Rename(temporaryName, filepath.Join(directory, name)); err != nil {
		_ = os.Remove(temporaryName)
		return "", 0, err
	}
	return relativePath, size, nil
}

func (h Handler) conversationAttachmentDirectory(conversationID int64) (string, error) {
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", err
	}
	if err := os.MkdirAll(root, 0755); err != nil {
		return "", err
	}
	resolvedRoot, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	directory := filepath.Join(root, "conversations", strconv.FormatInt(conversationID, 10))
	if info, err := os.Lstat(directory); err == nil && info.Mode()&os.ModeSymlink != 0 {
		return "", errors.New("attachment directory symlink is not allowed")
	} else if err != nil && !os.IsNotExist(err) {
		return "", err
	}
	if err := os.MkdirAll(directory, 0755); err != nil {
		return "", err
	}
	resolvedDirectory, err := filepath.EvalSymlinks(directory)
	if err != nil || !pathWithinUploadRoot(resolvedRoot, resolvedDirectory) {
		return "", errors.New("attachment path outside upload root")
	}
	return resolvedDirectory, nil
}

func (h Handler) safeConversationAttachmentPath(relativePath string) (string, error) {
	root, err := filepath.Abs(h.uploadRoot)
	if err != nil {
		return "", err
	}
	value := filepath.Clean(filepath.FromSlash(strings.TrimSpace(relativePath)))
	if value == "." || filepath.IsAbs(value) || filepath.VolumeName(value) != "" {
		return "", errors.New("invalid attachment path")
	}
	path := filepath.Join(root, value)
	if !pathWithinUploadRoot(root, path) {
		return "", errors.New("attachment path outside upload root")
	}
	resolvedRoot, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", err
	}
	resolvedPath, err := filepath.EvalSymlinks(path)
	if err != nil || !pathWithinUploadRoot(resolvedRoot, resolvedPath) {
		return "", errors.New("attachment path outside upload root")
	}
	return resolvedPath, nil
}

func pathWithinUploadRoot(root, path string) bool {
	relative, err := filepath.Rel(root, path)
	return err == nil && relative != ".." && !strings.HasPrefix(relative, ".."+string(filepath.Separator)) && !filepath.IsAbs(relative)
}

func safeAttachmentName(value string) string {
	value = strings.ReplaceAll(filepath.Base(strings.TrimSpace(value)), "\x00", "")
	if value == "." || value == "" || len(value) > 255 {
		return ""
	}
	return value
}

func randomAttachmentName(extension string) string {
	bytes := make([]byte, 16)
	if _, err := rand.Read(bytes); err == nil {
		return fmt.Sprintf("%x%s", bytes, strings.ToLower(extension))
	}
	return strconv.FormatInt(time.Now().UnixNano(), 10) + strings.ToLower(extension)
}

func safeAttachmentContentType(value, name string) string {
	if isPreviewableImage(name) {
		if guessed := mime.TypeByExtension(strings.ToLower(filepath.Ext(name))); guessed != "" {
			return guessed
		}
	}
	return "application/octet-stream"
}

func isPreviewableImage(name string) bool {
	switch strings.ToLower(filepath.Ext(name)) {
	case ".png", ".jpg", ".jpeg", ".gif", ".webp":
		return true
	default:
		return false
	}
}

func (h Handler) markConversationRead(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	conversationID, valid := conversationID(request)
	if !ok {
		conversationOut(writer, 401, "登录已过期", nil)
		return
	}
	if !valid {
		conversationOut(writer, 1, "会话不存在", nil)
		return
	}
	count, err := h.store.MarkConversationRead(request.Context(), userID, conversationID)
	if err != nil {
		conversationOut(writer, 1, "会话已读标记失败", nil)
		return
	}
	conversationOut(writer, 0, "已读", map[string]int{"read_count": count})
}

func (h Handler) handle(mux *http.ServeMux, pattern string, next http.HandlerFunc) {
	var wrapped http.Handler = next
	if h.authorizer != nil {
		wrapped = h.authorizer.Require("message.view_message", wrapped)
	}
	mux.Handle(pattern, wrapped)
}

func (h Handler) userID(request *http.Request) (int64, bool) {
	if h.currentUser == nil {
		return 0, false
	}
	return h.currentUser(request)
}

func (h Handler) list(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期", "count": 0, "results": []Message{}})
		return
	}
	filter := Filter{
		Search:       strings.TrimSpace(request.URL.Query().Get("search")),
		CategoryType: strings.TrimSpace(request.URL.Query().Get("category_type")),
		IsRead:       boolQuery(request, "is_read"),
		IsStarred:    boolQuery(request, "is_starred"),
	}
	items, count, err := h.store.List(request.Context(), userID, filter)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息数据加载失败", "count": 0, "results": []Message{}})
		return
	}
	writeJSON(writer, map[string]any{"count": count, "results": items})
}

func (h Handler) markRead(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期"})
		return
	}
	messageID, err := strconv.ParseInt(request.PathValue("id"), 10, 64)
	if err != nil || messageID < 1 {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息不存在"})
		return
	}
	if err := h.store.MarkRead(request.Context(), userID, messageID); err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息标记失败"})
		return
	}
	writeJSON(writer, map[string]any{"status": "success"})
}

func (h Handler) markMessagesRead(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"status": "error", "message": "登录已过期"})
		return
	}
	var body struct {
		MessageIDs []int64 `json:"message_ids"`
	}
	if request.Body != nil && request.ContentLength != 0 && json.NewDecoder(request.Body).Decode(&body) != nil {
		writeJSON(writer, map[string]any{"status": "error", "message": "参数错误"})
		return
	}
	if bulk, supportsBulk := h.store.(BulkReadStore); supportsBulk {
		if err := bulk.MarkMessagesRead(request.Context(), userID, body.MessageIDs); err != nil {
			writeJSON(writer, map[string]any{"status": "error", "message": "标记消息已读失败"})
			return
		}
	} else {
		for _, id := range body.MessageIDs {
			if id > 0 {
				if err := h.store.MarkRead(request.Context(), userID, id); err != nil {
					writeJSON(writer, map[string]any{"status": "error", "message": "标记消息已读失败"})
					return
				}
			}
		}
	}
	writeJSON(writer, map[string]any{"status": "success"})
}

func (h Handler) analyzeMessage(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	messageID, parseErr := strconv.ParseInt(request.PathValue("id"), 10, 64)
	valid := parseErr == nil && messageID > 0
	if !ok {
		writeJSON(writer, map[string]any{"code": 1, "msg": "登录已过期"})
		return
	}
	if !valid {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息不存在"})
		return
	}
	store, supported := h.store.(MessageAIStore)
	if !supported {
		writeJSON(writer, map[string]any{"code": 1, "msg": "消息AI分析功能不可用"})
		return
	}
	forceRefresh := strings.EqualFold(request.URL.Query().Get("force_refresh"), "true")
	if request.Body != nil && request.ContentLength != 0 {
		var body struct {
			ForceRefresh bool `json:"force_refresh"`
		}
		if json.NewDecoder(request.Body).Decode(&body) == nil {
			forceRefresh = forceRefresh || body.ForceRefresh
		}
	}
	analysis, err := store.AnalyzeMessage(request.Context(), userID, messageID, forceRefresh)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": err.Error()})
		return
	}
	data := map[string]any{"scenario": "message_assistant", "summary": analysis.Summary, "suggested_replies": analysis.SuggestedReplies, "suggestions": analysis.SuggestedReplies, "risk_level": "low", "risk_points": []any{}, "recommended_action": "review", "confidence": 0.5, "source_refs": []map[string]any{{"type": "message", "id": messageID}}, "cached": analysis.Cached}
	writeJSON(writer, map[string]any{"code": 0, "msg": "分析完成", "data": data})
}

func (h Handler) unreadCount(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"unread_count": 0})
		return
	}
	count, err := h.store.UnreadCount(request.Context(), userID)
	if err != nil {
		writeJSON(writer, map[string]any{"unread_count": 0})
		return
	}
	writeJSON(writer, map[string]any{"unread_count": count})
}

func (h Handler) contacts(writer http.ResponseWriter, request *http.Request) {
	userID, ok := h.userID(request)
	if !ok {
		writeJSON(writer, map[string]any{"code": 401, "msg": "登录已过期", "results": []Contact{}})
		return
	}
	store, ok := h.store.(ContactStore)
	if !ok {
		writeJSON(writer, map[string]any{"code": 1, "msg": "通讯录功能不可用", "results": []Contact{}})
		return
	}
	grouped := strings.EqualFold(strings.TrimSpace(request.URL.Query().Get("grouped")), "true") || request.URL.Query().Get("grouped") == "1" || strings.EqualFold(request.URL.Query().Get("grouped"), "yes")
	limit := 50
	if grouped {
		limit = 300
	}
	items, err := store.ListContacts(request.Context(), userID, strings.TrimSpace(request.URL.Query().Get("q")), limit)
	if err != nil {
		writeJSON(writer, map[string]any{"code": 1, "msg": "通讯录加载失败", "results": []Contact{}})
		return
	}
	if !grouped {
		writeJSON(writer, map[string]any{"results": items})
		return
	}
	groups := []map[string]any{{"id": "company", "name": "公司全员", "type": "company", "users": items}}
	byDepartment := make(map[int64][]Contact)
	departmentNames := make(map[int64]string)
	for _, item := range items {
		if item.DepartmentID > 0 {
			byDepartment[item.DepartmentID] = append(byDepartment[item.DepartmentID], item)
			departmentNames[item.DepartmentID] = item.DepartmentName
		}
	}
	departmentIDs := make([]int64, 0, len(byDepartment))
	for id := range byDepartment {
		departmentIDs = append(departmentIDs, id)
	}
	sort.Slice(departmentIDs, func(i, j int) bool { return departmentIDs[i] < departmentIDs[j] })
	for _, id := range departmentIDs {
		groups = append(groups, map[string]any{"id": fmt.Sprintf("department-%d", id), "name": departmentNames[id], "type": "department", "department_id": id, "users": byDepartment[id]})
	}
	ungrouped := make([]Contact, 0)
	for _, item := range items {
		if item.DepartmentID == 0 {
			ungrouped = append(ungrouped, item)
		}
	}
	if len(ungrouped) > 0 {
		groups = append(groups, map[string]any{"id": "ungrouped", "name": "未分配部门", "type": "ungrouped", "users": ungrouped})
	}
	writeJSON(writer, map[string]any{"groups": groups})
}

func boolQuery(request *http.Request, name string) *bool {
	value := strings.TrimSpace(request.URL.Query().Get(name))
	if value == "" {
		return nil
	}
	parsed, err := strconv.ParseBool(value)
	if err != nil {
		return nil
	}
	return &parsed
}

func writeJSON(writer http.ResponseWriter, value any) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	_ = json.NewEncoder(writer).Encode(value)
}

func conversationID(request *http.Request) (int64, bool) {
	value, err := strconv.ParseInt(request.PathValue("id"), 10, 64)
	return value, err == nil && value > 0
}
func conversationOut(writer http.ResponseWriter, code int, message string, data any) {
	writeJSON(writer, map[string]any{"code": code, "msg": message, "data": data, "success": code == 0})
}
