package messagecore

import (
	"encoding/json"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/gorilla/websocket"
)

type conversationHub struct {
	mu     sync.RWMutex
	groups map[int64]map[*websocket.Conn]struct{}
}

func newConversationHub() *conversationHub {
	return &conversationHub{groups: make(map[int64]map[*websocket.Conn]struct{})}
}

func (hub *conversationHub) add(id int64, conn *websocket.Conn) {
	hub.mu.Lock()
	defer hub.mu.Unlock()
	if hub.groups[id] == nil {
		hub.groups[id] = make(map[*websocket.Conn]struct{})
	}
	hub.groups[id][conn] = struct{}{}
}

func (hub *conversationHub) remove(id int64, conn *websocket.Conn) {
	hub.mu.Lock()
	defer hub.mu.Unlock()
	if group := hub.groups[id]; group != nil {
		delete(group, conn)
		if len(group) == 0 {
			delete(hub.groups, id)
		}
	}
}

func (hub *conversationHub) broadcast(id int64, payload map[string]any) {
	hub.mu.RLock()
	connections := make([]*websocket.Conn, 0, len(hub.groups[id]))
	for conn := range hub.groups[id] {
		connections = append(connections, conn)
	}
	hub.mu.RUnlock()
	for _, conn := range connections {
		_ = conn.SetWriteDeadline(time.Now().Add(5 * time.Second))
		if err := conn.WriteJSON(payload); err != nil {
			_ = conn.Close()
			hub.remove(id, conn)
		}
	}
}

var conversationUpgrader = websocket.Upgrader{ReadBufferSize: 4096, WriteBufferSize: 4096, CheckOrigin: func(*http.Request) bool { return true }}

func (h Handler) conversationWebSocket(w http.ResponseWriter, r *http.Request) {
	userID, ok := h.userID(r)
	if !ok {
		http.Error(w, "登录已过期", http.StatusUnauthorized)
		return
	}
	path := strings.TrimPrefix(r.URL.Path, "/ws/message/conversations/")
	path = strings.Trim(path, "/")
	conversationID, err := strconv.ParseInt(path, 10, 64)
	if err != nil || conversationID < 1 {
		http.Error(w, "会话不存在", http.StatusBadRequest)
		return
	}
	if _, err := h.store.ListConversationMessages(r.Context(), userID, conversationID); err != nil {
		http.Error(w, "您不是该会话成员", http.StatusForbidden)
		return
	}
	conn, err := conversationUpgrader.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	hub := h.hub
	if hub == nil {
		hub = newConversationHub()
	}
	hub.add(conversationID, conn)
	defer func() { hub.remove(conversationID, conn); _ = conn.Close() }()
	for {
		var payload struct {
			Action   string         `json:"action"`
			Content  string         `json:"content"`
			Metadata map[string]any `json:"metadata"`
		}
		if err := conn.ReadJSON(&payload); err != nil {
			return
		}
		switch payload.Action {
		case "send":
			if strings.TrimSpace(payload.Content) == "" {
				_ = conn.WriteJSON(map[string]any{"type": "error", "code": "bad_request", "message": "消息内容不能为空"})
				continue
			}
			metadata, _ := json.Marshal(payload.Metadata)
			if len(metadata) == 0 || string(metadata) == "null" {
				metadata = []byte(`{}`)
			}
			item, err := h.store.SendConversationMessage(r.Context(), userID, conversationID, ConversationMessageInput{Content: payload.Content, MessageType: "text", Metadata: metadata})
			if err != nil {
				_ = conn.WriteJSON(map[string]any{"type": "error", "code": "permission_denied", "message": "消息发送失败"})
				continue
			}
			hub.broadcast(conversationID, map[string]any{"type": "message", "conversation_id": conversationID, "message": item})
		case "read":
			count, err := h.store.MarkConversationRead(r.Context(), userID, conversationID)
			if err != nil {
				_ = conn.WriteJSON(map[string]any{"type": "error", "code": "bad_request", "message": "标记已读失败"})
				continue
			}
			items, _ := h.store.ListConversationMessages(r.Context(), userID, conversationID)
			lastID := int64(0)
			if len(items) > 0 {
				lastID = items[len(items)-1].ID
			}
			hub.broadcast(conversationID, map[string]any{"type": "read", "conversation_id": conversationID, "user_id": userID, "read_count": count, "last_read_message_id": lastID, "read_at": time.Now().Format(time.RFC3339)})
		default:
			_ = conn.WriteJSON(map[string]any{"type": "error", "code": "bad_request", "message": fmt.Sprintf("不支持的操作: %s", payload.Action)})
		}
	}
}
