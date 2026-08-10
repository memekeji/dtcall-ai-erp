package messagecore

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func jsonValue(value any) []byte {
	data, _ := json.Marshal(value)
	if len(data) == 0 {
		return []byte(`{}`)
	}
	return data
}

func (s MySQLStore) ListContacts(ctx context.Context, userID int64, keyword string, limit int) ([]Contact, error) {
	if limit < 1 {
		limit = 50
	}
	if limit > 300 {
		limit = 300
	}
	args := []any{userID}
	where := " WHERE a.status=1 AND a.id<>?"
	if keyword != "" {
		like := "%" + keyword + "%"
		where += " AND (a.username LIKE ? OR a.name LIKE ? OR a.mobile LIKE ? OR a.job_number LIKE ?)"
		args = append(args, like, like, like, like)
	}
	args = append(args, limit)
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,a.username,COALESCE(NULLIF(a.name,''),a.username),COALESCE(a.thumb,''),COALESCE(a.mobile,''),COALESCE(a.did,0),COALESCE(d.name,'') FROM mimu_admin a LEFT JOIN department_department d ON d.id=a.did`+where+` ORDER BY COALESCE(NULLIF(a.name,''),a.username),a.username,a.id LIMIT ?`, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := make([]Contact, 0)
	for rows.Next() {
		var item Contact
		if err := rows.Scan(&item.ID, &item.Username, &item.Name, &item.Avatar, &item.Mobile, &item.DepartmentID, &item.DepartmentName); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Message, int, error) {
	where, args := " WHERE r.user_id=? AND m.is_active=1", []any{userID}
	if filter.Search != "" {
		where += " AND (m.title LIKE ? OR m.content LIKE ?)"
		value := "%" + filter.Search + "%"
		args = append(args, value, value)
	}
	if filter.CategoryType != "" {
		where += " AND c.type=?"
		args = append(args, filter.CategoryType)
	}
	if filter.IsRead != nil {
		where += " AND r.is_read=?"
		args = append(args, *filter.IsRead)
	}
	if filter.IsStarred != nil {
		where += " AND r.is_starred=?"
		args = append(args, *filter.IsStarred)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM message_user_relation r JOIN message m ON m.id=r.message_id LEFT JOIN message_category c ON c.id=m.category_id"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, messageSelect+where+" ORDER BY m.created_at DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Message{}
	for rows.Next() {
		var item Message
		var categoryIcon, senderUsername, senderAvatar string
		if err := rows.Scan(&item.ID, &item.Title, &item.Content, &item.Priority, &item.CategoryID, &item.CategoryName, &item.CategoryCode, &item.CategoryType, &categoryIcon, &item.SenderID, &item.SenderName, &senderUsername, &senderAvatar, &item.IsRead, &item.IsStarred, &item.ReadTime, &item.ActionURL, &item.CreatedAt); err != nil {
			return nil, 0, err
		}
		if item.CategoryID > 0 {
			item.Category = &Category{ID: item.CategoryID, Name: item.CategoryName, Code: item.CategoryCode, Type: item.CategoryType, Icon: categoryIcon}
		}
		if item.SenderID > 0 {
			item.Sender = &Sender{ID: item.SenderID, Username: senderUsername, Name: item.SenderName, Avatar: senderAvatar}
		}
		item.UserRelation = Relation{IsRead: item.IsRead, IsStarred: item.IsStarred, ReadTime: item.ReadTime}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) MarkRead(ctx context.Context, userID, messageID int64) error {
	_, err := s.db.ExecContext(ctx, "UPDATE message_user_relation SET is_read=1,read_time=COALESCE(read_time,NOW(6)) WHERE user_id=? AND message_id=?", userID, messageID)
	return err
}

func (s MySQLStore) MarkMessagesRead(ctx context.Context, userID int64, messageIDs []int64) error {
	query := "UPDATE message_user_relation SET is_read=1,read_time=COALESCE(read_time,NOW(6)) WHERE user_id=?"
	args := []any{userID}
	if len(messageIDs) > 0 {
		placeholders := make([]string, len(messageIDs))
		for i, id := range messageIDs {
			placeholders[i] = "?"
			args = append(args, id)
		}
		query += " AND message_id IN (" + strings.Join(placeholders, ",") + ")"
	}
	_, err := s.db.ExecContext(ctx, query, args...)
	return err
}

func (s MySQLStore) AnalyzeMessage(ctx context.Context, userID, messageID int64, forceRefresh bool) (MessageAIAnalysis, error) {
	var title, content, summary string
	var rawReplies []byte
	err := s.db.QueryRowContext(ctx, `SELECT m.title,m.content,COALESCE(m.ai_summary,''),COALESCE(m.ai_suggested_replies,JSON_ARRAY()) FROM message m LEFT JOIN message_user_relation r ON r.message_id=m.id WHERE m.id=? AND (m.sender_id=? OR r.user_id=?) LIMIT 1`, messageID, userID, userID).Scan(&title, &content, &summary, &rawReplies)
	if err != nil {
		return MessageAIAnalysis{}, err
	}
	result := MessageAIAnalysis{Summary: summary}
	_ = json.Unmarshal(rawReplies, &result.SuggestedReplies)
	if !forceRefresh && (result.Summary != "" || len(result.SuggestedReplies) > 0) {
		result.Cached = true
		return result, nil
	}
	if len([]rune(strings.TrimSpace(content))) < 50 {
		return MessageAIAnalysis{}, fmt.Errorf("消息过短，无需AI分析")
	}
	result.Summary = messageSummary(title, content)
	result.SuggestedReplies = []string{"收到，我会尽快处理。", "好的，已了解相关情况。", "谢谢提醒，我将跟进处理进度。"}
	if _, err = s.db.ExecContext(ctx, `UPDATE message SET ai_summary=?,ai_suggested_replies=? WHERE id=?`, result.Summary, jsonValue(result.SuggestedReplies), messageID); err != nil {
		return MessageAIAnalysis{}, err
	}
	return result, nil
}

func messageSummary(title, content string) string {
	text := strings.TrimSpace(content)
	runes := []rune(text)
	if len(runes) > 50 {
		text = string(runes[:50]) + "..."
	}
	if title == "" {
		return text
	}
	return strings.TrimSpace(title) + "：" + text
}

func (s MySQLStore) UnreadCount(ctx context.Context, userID int64) (int, error) {
	var count int
	err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM message_user_relation r JOIN message m ON m.id=r.message_id WHERE r.user_id=? AND r.is_read=0 AND m.is_active=1", userID).Scan(&count)
	return count, err
}

func (s MySQLStore) ListConversations(ctx context.Context, userID int64) ([]Conversation, error) {
	const query = `SELECT c.id,c.conversation_type,c.name,COALESCE(c.direct_key,''),COALESCE(c.owner_id,0),COALESCE(c.last_message_id,0),COALESCE(DATE_FORMAT(c.last_message_at,'%Y-%m-%dT%H:%i:%s'),'') ,DATE_FORMAT(c.created_at,'%Y-%m-%dT%H:%i:%s'),(SELECT COUNT(*) FROM message_conversation_member cm WHERE cm.conversation_id=c.id AND cm.left_at IS NULL),(SELECT COUNT(*) FROM message_conversation_receipt cr JOIN message_conversation_message um ON um.id=cr.message_id WHERE um.conversation_id=c.id AND cr.user_id=? AND cr.status='delivered'),mine.is_pinned FROM message_conversation c JOIN message_conversation_member mine ON mine.conversation_id=c.id AND mine.user_id=? AND mine.left_at IS NULL WHERE c.is_active=1 ORDER BY mine.is_pinned DESC,c.last_message_at DESC,c.created_at DESC`
	rows, err := s.db.QueryContext(ctx, query, userID, userID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Conversation{}
	for rows.Next() {
		var item Conversation
		if err := rows.Scan(&item.ID, &item.ConversationType, &item.Name, &item.DirectKey, &item.OwnerID, &item.LastMessageID, &item.LastMessageAt, &item.CreatedAt, &item.MemberCount, &item.UnreadCount, &item.IsPinned); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) CreateConversation(ctx context.Context, userID int64, input ConversationInput) (Conversation, error) {
	if userID < 1 || len(input.MemberIDs) == 0 {
		return Conversation{}, fmt.Errorf("conversation members required")
	}
	members := append([]int64{}, input.MemberIDs...)
	members = append(members, userID)
	unique := map[int64]bool{}
	clean := make([]int64, 0, len(members))
	for _, memberID := range members {
		if memberID > 0 && !unique[memberID] {
			unique[memberID] = true
			clean = append(clean, memberID)
		}
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Conversation{}, err
	}
	defer tx.Rollback()

	var conversationID int64
	if input.ConversationType == "direct" {
		if len(clean) != 2 {
			return Conversation{}, fmt.Errorf("direct conversation requires two users")
		}
		sort.Slice(clean, func(i, j int) bool { return clean[i] < clean[j] })
		if clean[0] == clean[1] {
			return Conversation{}, fmt.Errorf("cannot chat with self")
		}
		input.Name = ""
		inputKey := fmt.Sprintf("%d:%d", clean[0], clean[1])
		result, err := tx.ExecContext(ctx, "INSERT INTO message_conversation(conversation_type,direct_key,created_by,metadata,is_active,created_at,updated_at) VALUES('direct',?,?,JSON_OBJECT(),1,NOW(6),NOW(6)) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id),is_active=1,updated_at=NOW(6)", inputKey, userID)
		if err != nil {
			return Conversation{}, err
		}
		conversationID, err = result.LastInsertId()
		if err != nil {
			return Conversation{}, err
		}
		for _, memberID := range clean {
			if _, err := tx.ExecContext(ctx, "INSERT INTO message_conversation_member(conversation_id,user_id,role,joined_at,left_at) VALUES(?,?, 'member', NOW(6),NULL) ON DUPLICATE KEY UPDATE left_at=NULL", conversationID, memberID); err != nil {
				return Conversation{}, err
			}
		}
	} else {
		result, err := tx.ExecContext(ctx, "INSERT INTO message_conversation(conversation_type,name,owner_id,created_by,metadata,is_active,created_at,updated_at) VALUES('group',?,?,?,JSON_OBJECT(),1,NOW(6),NOW(6))", input.Name, userID, userID)
		if err != nil {
			return Conversation{}, err
		}
		conversationID, err = result.LastInsertId()
		if err != nil {
			return Conversation{}, err
		}
		for _, memberID := range clean {
			role := "member"
			if memberID == userID {
				role = "owner"
			}
			if _, err := tx.ExecContext(ctx, "INSERT INTO message_conversation_member(conversation_id,user_id,role,joined_at,left_at) VALUES(?,?,?,NOW(6),NULL) ON DUPLICATE KEY UPDATE left_at=NULL,role=VALUES(role)", conversationID, memberID, role); err != nil {
				return Conversation{}, err
			}
		}
	}
	if err := tx.Commit(); err != nil {
		return Conversation{}, err
	}
	return s.conversation(ctx, userID, conversationID)
}

func (s MySQLStore) conversation(ctx context.Context, userID, conversationID int64) (Conversation, error) {
	const query = `SELECT c.id,c.conversation_type,c.name,COALESCE(c.direct_key,''),COALESCE(c.owner_id,0),COALESCE(c.last_message_id,0),COALESCE(DATE_FORMAT(c.last_message_at,'%Y-%m-%dT%H:%i:%s'),'') ,DATE_FORMAT(c.created_at,'%Y-%m-%dT%H:%i:%s'),(SELECT COUNT(*) FROM message_conversation_member cm WHERE cm.conversation_id=c.id AND cm.left_at IS NULL),(SELECT COUNT(*) FROM message_conversation_receipt cr JOIN message_conversation_message um ON um.id=cr.message_id WHERE um.conversation_id=c.id AND cr.user_id=? AND cr.status='delivered'),mine.is_pinned FROM message_conversation c JOIN message_conversation_member mine ON mine.conversation_id=c.id AND mine.user_id=? AND mine.left_at IS NULL WHERE c.id=? AND c.is_active=1`
	var item Conversation
	err := s.db.QueryRowContext(ctx, query, userID, userID, conversationID).Scan(&item.ID, &item.ConversationType, &item.Name, &item.DirectKey, &item.OwnerID, &item.LastMessageID, &item.LastMessageAt, &item.CreatedAt, &item.MemberCount, &item.UnreadCount, &item.IsPinned)
	return item, err
}

func (s MySQLStore) ListConversationMessages(ctx context.Context, userID, conversationID int64) ([]ConversationMessage, error) {
	const query = `SELECT m.id,m.conversation_id,COALESCE(m.sender_id,0),COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(a.username,''),COALESCE(a.thumb,''),m.message_type,m.content,m.metadata,COALESCE(m.reply_to_id,0),m.is_deleted,DATE_FORMAT(m.created_at,'%Y-%m-%dT%H:%i:%s'),DATE_FORMAT(m.updated_at,'%Y-%m-%dT%H:%i:%s') FROM message_conversation_message m JOIN message_conversation_member mine ON mine.conversation_id=m.conversation_id AND mine.user_id=? AND mine.left_at IS NULL LEFT JOIN mimu_admin a ON a.id=m.sender_id WHERE m.conversation_id=? AND m.is_deleted=0 ORDER BY m.created_at,m.id`
	return s.scanConversationMessages(ctx, query, userID, conversationID)
}

func (s MySQLStore) scanConversationMessages(ctx context.Context, query string, args ...any) ([]ConversationMessage, error) {
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []ConversationMessage{}
	for rows.Next() {
		var item ConversationMessage
		var senderID int64
		var senderName, senderUsername, senderAvatar string
		var metadata []byte
		if err := rows.Scan(&item.ID, &item.ConversationID, &senderID, &senderName, &senderUsername, &senderAvatar, &item.MessageType, &item.Content, &metadata, &item.ReplyTo, &item.IsDeleted, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, err
		}
		item.Metadata = json.RawMessage(metadata)
		if senderID > 0 {
			item.Sender = &Sender{ID: senderID, Name: senderName, Username: senderUsername, Avatar: senderAvatar}
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) SendConversationMessage(ctx context.Context, userID, conversationID int64, input ConversationMessageInput) (ConversationMessage, error) {
	var member int
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return ConversationMessage{}, err
	}
	defer tx.Rollback()
	if err := tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM message_conversation_member WHERE conversation_id=? AND user_id=? AND left_at IS NULL", conversationID, userID).Scan(&member); err != nil || member == 0 {
		return ConversationMessage{}, fmt.Errorf("not a conversation member")
	}
	if input.ReplyTo > 0 {
		var replyCount int
		if err := tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM message_conversation_message WHERE id=? AND conversation_id=? AND is_deleted=0", input.ReplyTo, conversationID).Scan(&replyCount); err != nil || replyCount == 0 {
			return ConversationMessage{}, fmt.Errorf("reply message not found")
		}
	}
	metadata := input.Metadata
	if len(metadata) == 0 {
		metadata = json.RawMessage(`{}`)
	}
	var reply any
	if input.ReplyTo > 0 {
		reply = input.ReplyTo
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO message_conversation_message(conversation_id,sender_id,message_type,content,metadata,reply_to_id,is_deleted,created_at,updated_at) VALUES(?,?,?,?,?,?,0,NOW(6),NOW(6))", conversationID, userID, input.MessageType, input.Content, metadata, reply)
	if err != nil {
		return ConversationMessage{}, err
	}
	messageID, err := result.LastInsertId()
	if err != nil {
		return ConversationMessage{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE message_conversation SET last_message_id=?,last_message_at=NOW(6),updated_at=NOW(6) WHERE id=?", messageID, conversationID); err != nil {
		return ConversationMessage{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE message_conversation_member SET last_read_message_id=?,last_read_at=NOW(6) WHERE conversation_id=? AND user_id=?", messageID, conversationID, userID); err != nil {
		return ConversationMessage{}, err
	}
	if _, err = tx.ExecContext(ctx, "INSERT IGNORE INTO message_conversation_receipt(message_id,user_id,status,delivered_at) SELECT ?,user_id,'delivered',NOW(6) FROM message_conversation_member WHERE conversation_id=? AND left_at IS NULL AND user_id<>?", messageID, conversationID, userID); err != nil {
		return ConversationMessage{}, err
	}
	if err := tx.Commit(); err != nil {
		return ConversationMessage{}, err
	}
	items, err := s.scanConversationMessages(ctx, "SELECT m.id,m.conversation_id,COALESCE(m.sender_id,0),COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(a.username,''),COALESCE(a.thumb,''),m.message_type,m.content,m.metadata,COALESCE(m.reply_to_id,0),m.is_deleted,DATE_FORMAT(m.created_at,'%Y-%m-%dT%H:%i:%s'),DATE_FORMAT(m.updated_at,'%Y-%m-%dT%H:%i:%s') FROM message_conversation_message m LEFT JOIN mimu_admin a ON a.id=m.sender_id WHERE m.id=?", messageID)
	if err != nil || len(items) == 0 {
		return ConversationMessage{}, err
	}
	return items[0], nil
}

func (s MySQLStore) MarkConversationRead(ctx context.Context, userID, conversationID int64) (int, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE message_conversation_receipt r JOIN message_conversation_message m ON m.id=r.message_id SET r.status='read',r.read_at=COALESCE(r.read_at,NOW(6)) WHERE r.user_id=? AND m.conversation_id=? AND r.status<>'read'", userID, conversationID)
	if err != nil {
		return 0, err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return 0, err
	}
	_, err = s.db.ExecContext(ctx, "UPDATE message_conversation_member SET last_read_message_id=(SELECT id FROM message_conversation_message WHERE conversation_id=? AND is_deleted=0 ORDER BY created_at DESC,id DESC LIMIT 1),last_read_at=NOW(6) WHERE conversation_id=? AND user_id=? AND left_at IS NULL", conversationID, conversationID, userID)
	return int(count), err
}

func (s MySQLStore) conversationManager(ctx context.Context, conversationID, userID int64) (string, error) {
	var role, conversationType string
	err := s.db.QueryRowContext(ctx, `SELECT c.conversation_type,cm.role
		FROM message_conversation c JOIN message_conversation_member cm ON cm.conversation_id=c.id
		WHERE c.id=? AND cm.user_id=? AND cm.left_at IS NULL AND c.is_active=1`, conversationID, userID).Scan(&conversationType, &role)
	if err != nil {
		return "", err
	}
	if conversationType == "direct" {
		return "", fmt.Errorf("direct conversation does not support member management")
	}
	if role != "owner" && role != "admin" {
		return "", fmt.Errorf("conversation management permission denied")
	}
	return role, nil
}

func (s MySQLStore) AddConversationMembers(ctx context.Context, actorID, conversationID int64, userIDs []int64) ([]ConversationMember, error) {
	if _, err := s.conversationManager(ctx, conversationID, actorID); err != nil {
		return nil, err
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()
	seen := make(map[int64]struct{}, len(userIDs))
	for _, userID := range userIDs {
		if userID < 1 {
			continue
		}
		if _, exists := seen[userID]; exists {
			continue
		}
		seen[userID] = struct{}{}
		if _, err := tx.ExecContext(ctx, `INSERT INTO message_conversation_member(conversation_id,user_id,role,joined_at,left_at)
			VALUES(?,?, 'member', NOW(6), NULL)
			ON DUPLICATE KEY UPDATE left_at=NULL`, conversationID, userID); err != nil {
			return nil, err
		}
	}
	if err := tx.Commit(); err != nil {
		return nil, err
	}
	return s.listConversationMembers(ctx, conversationID)
}

func (s MySQLStore) RemoveConversationMember(ctx context.Context, actorID, conversationID, memberID int64) error {
	if _, err := s.conversationManager(ctx, conversationID, actorID); err != nil {
		return err
	}
	var role string
	err := s.db.QueryRowContext(ctx, `SELECT role FROM message_conversation_member WHERE conversation_id=? AND user_id=? AND left_at IS NULL`, conversationID, memberID).Scan(&role)
	if err == sql.ErrNoRows {
		return nil
	}
	if err != nil {
		return err
	}
	if role == "owner" {
		return fmt.Errorf("cannot remove conversation owner")
	}
	_, err = s.db.ExecContext(ctx, `UPDATE message_conversation_member SET left_at=NOW(6) WHERE conversation_id=? AND user_id=? AND left_at IS NULL`, conversationID, memberID)
	return err
}

func (s MySQLStore) SetConversationPinned(ctx context.Context, userID, conversationID int64, pinned bool) error {
	result, err := s.db.ExecContext(ctx, `UPDATE message_conversation_member SET is_pinned=? WHERE conversation_id=? AND user_id=? AND left_at IS NULL`, pinned, conversationID, userID)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return fmt.Errorf("conversation member not found")
	}
	return nil
}

func (s MySQLStore) listConversationMembers(ctx context.Context, conversationID int64) ([]ConversationMember, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT user_id,role,is_pinned,DATE_FORMAT(joined_at,'%Y-%m-%dT%H:%i:%s')
		FROM message_conversation_member WHERE conversation_id=? AND left_at IS NULL ORDER BY joined_at,user_id`, conversationID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	members := []ConversationMember{}
	for rows.Next() {
		var member ConversationMember
		if err := rows.Scan(&member.UserID, &member.Role, &member.IsPinned, &member.JoinedAt); err != nil {
			return nil, err
		}
		members = append(members, member)
	}
	return members, rows.Err()
}

func (s MySQLStore) ListConversationReceipts(ctx context.Context, userID, conversationID, messageID int64) ([]ConversationReceipt, error) {
	// Access is restricted to active members; receipts only include other active members.
	var membership int
	if err := s.db.QueryRowContext(ctx, `SELECT COUNT(*) FROM message_conversation_member WHERE conversation_id=? AND user_id=? AND left_at IS NULL`, conversationID, userID).Scan(&membership); err != nil {
		return nil, err
	}
	if membership == 0 {
		return nil, fmt.Errorf("conversation member not found")
	}
	rows, err := s.db.QueryContext(ctx, `SELECT r.user_id,r.status,DATE_FORMAT(r.delivered_at,'%Y-%m-%dT%H:%i:%s'),COALESCE(DATE_FORMAT(r.read_at,'%Y-%m-%dT%H:%i:%s'),'')
		FROM message_conversation_receipt r JOIN message_conversation_message m ON m.id=r.message_id
		JOIN message_conversation_member cm ON cm.conversation_id=m.conversation_id AND cm.user_id=r.user_id AND cm.left_at IS NULL
		WHERE m.id=? AND m.conversation_id=? AND m.is_deleted=0 AND r.user_id<>COALESCE(m.sender_id,0) ORDER BY r.user_id`, messageID, conversationID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	receipts := []ConversationReceipt{}
	for rows.Next() {
		var receipt ConversationReceipt
		if err := rows.Scan(&receipt.UserID, &receipt.Status, &receipt.DeliveredAt, &receipt.ReadAt); err != nil {
			return nil, err
		}
		receipts = append(receipts, receipt)
	}
	return receipts, rows.Err()
}

const messageSelect = "SELECT m.id,m.title,m.content,m.priority,COALESCE(c.id,0),COALESCE(c.name,''),COALESCE(c.code,''),COALESCE(c.type,''),COALESCE(c.icon,''),COALESCE(s.id,0),COALESCE(NULLIF(s.name,''),s.username,''),COALESCE(s.username,''),COALESCE(s.thumb,''),r.is_read,r.is_starred,COALESCE(DATE_FORMAT(r.read_time,'%Y-%m-%d %H:%i:%s'),''),m.action_url,DATE_FORMAT(m.created_at,'%Y-%m-%d %H:%i:%s') FROM message_user_relation r JOIN message m ON m.id=r.message_id LEFT JOIN message_category c ON c.id=m.category_id LEFT JOIN mimu_admin s ON s.id=m.sender_id"

var _ Store = MySQLStore{}
var _ ConversationStore = MySQLStore{}

func (s MySQLStore) ListCategories(ctx context.Context, search string, page, pageSize int) ([]MessageCategory, int, error) {
	if page < 1 {
		page = 1
	}
	if pageSize < 1 || pageSize > 200 {
		pageSize = 20
	}
	where, args := " WHERE is_active=1", []any{}
	if search = strings.TrimSpace(search); search != "" {
		where += " AND (name LIKE ? OR code LIKE ? OR description LIKE ?)"
		v := "%" + search + "%"
		args = append(args, v, v, v)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM message_category"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, pageSize, (page-1)*pageSize)
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,type,icon,description,sort_order,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM message_category"+where+" ORDER BY sort_order,id LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []MessageCategory{}
	for rows.Next() {
		var item MessageCategory
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.Type, &item.Icon, &item.Description, &item.SortOrder, &item.IsActive, &item.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) ListAllCategories(ctx context.Context) ([]MessageCategory, error) {
	items, _, err := s.ListCategories(ctx, "", 1, 200)
	return items, err
}

func (s MySQLStore) GetNotificationPreference(ctx context.Context, userID int64) (NotificationPreference, error) {
	_, err := s.db.ExecContext(ctx, `INSERT INTO notification_preference(user_id) VALUES(?) ON DUPLICATE KEY UPDATE user_id=VALUES(user_id)`, userID)
	if err != nil {
		return NotificationPreference{}, err
	}
	var item NotificationPreference
	err = s.db.QueryRowContext(ctx, `SELECT id,enable_email,enable_browser,COALESCE(TIME_FORMAT(quiet_hours_start,'%H:%i:%s'),''),COALESCE(TIME_FORMAT(quiet_hours_end,'%H:%i:%s'),''),notify_announcement,notify_approval,notify_task,notify_comment,notify_system,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM notification_preference WHERE user_id=?`, userID).Scan(&item.ID, &item.EnableEmail, &item.EnableBrowser, &item.QuietHoursStart, &item.QuietHoursEnd, &item.NotifyAnnouncement, &item.NotifyApproval, &item.NotifyTask, &item.NotifyComment, &item.NotifySystem, &item.CreatedAt, &item.UpdatedAt)
	return item, err
}

func (s MySQLStore) SaveNotificationPreference(ctx context.Context, userID int64, values map[string]any) (NotificationPreference, error) {
	allowed := map[string]bool{"enable_email": true, "enable_browser": true, "quiet_hours_start": true, "quiet_hours_end": true, "notify_announcement": true, "notify_approval": true, "notify_task": true, "notify_comment": true, "notify_system": true}
	sets, args := []string{}, []any{}
	for key, value := range values {
		if allowed[key] {
			sets = append(sets, key+"=?")
			args = append(args, value)
		}
	}
	if len(sets) > 0 {
		args = append(args, userID)
		if _, err := s.db.ExecContext(ctx, "UPDATE notification_preference SET "+strings.Join(sets, ",")+",updated_at=NOW(6) WHERE user_id=?", args...); err != nil {
			return NotificationPreference{}, err
		}
	}
	return s.GetNotificationPreference(ctx, userID)
}

func (s MySQLStore) MessageStats(ctx context.Context, userID int64) (MessageStats, error) {
	var stats MessageStats
	stats.CategoryStats = map[string]CategoryStat{}
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(is_read=0),0),COALESCE(SUM(is_starred=1),0) FROM message_user_relation r JOIN message m ON m.id=r.message_id AND m.is_active=1 WHERE r.user_id=?", userID).Scan(&stats.TotalCount, &stats.UnreadCount, &stats.StarredCount); err != nil {
		return stats, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT c.code,c.name,COUNT(*),COALESCE(SUM(r.is_read=0),0) FROM message_category c LEFT JOIN message m ON m.category_id=c.id AND m.is_active=1 LEFT JOIN message_user_relation r ON r.message_id=m.id AND r.user_id=? WHERE c.is_active=1 GROUP BY c.id,c.code,c.name ORDER BY c.sort_order,c.id`, userID)
	if err != nil {
		return stats, err
	}
	defer rows.Close()
	for rows.Next() {
		var code, name string
		var total, unread int
		if err := rows.Scan(&code, &name, &total, &unread); err != nil {
			return stats, err
		}
		stats.CategoryStats[code] = CategoryStat{Name: name, Total: total, Unread: unread}
	}
	return stats, rows.Err()
}

func (s MySQLStore) RecallConversationMessage(ctx context.Context, userID, conversationID, messageID int64) (ConversationMessage, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return ConversationMessage{}, err
	}
	defer tx.Rollback()
	var sender int64
	var metadata []byte
	var deleted bool
	if err := tx.QueryRowContext(ctx, `SELECT COALESCE(sender_id,0),metadata,is_deleted FROM message_conversation_message WHERE id=? AND conversation_id=?`, messageID, conversationID).Scan(&sender, &metadata, &deleted); err != nil {
		return ConversationMessage{}, err
	}
	if sender != userID {
		return ConversationMessage{}, fmt.Errorf("only sender can recall")
	}
	if deleted {
		return ConversationMessage{}, fmt.Errorf("message already recalled")
	}
	var recalled bool
	_ = json.Unmarshal(metadata, &map[string]any{})
	var metaMap map[string]any
	if len(metadata) > 0 && json.Unmarshal(metadata, &metaMap) == nil {
		recalled, _ = metaMap["recalled"].(bool)
	}
	if recalled {
		return ConversationMessage{}, fmt.Errorf("message already recalled")
	}
	if metaMap == nil {
		metaMap = map[string]any{}
	}
	metaMap["recalled"] = true
	metaMap["recalled_by"] = userID
	metaMap["recalled_at"] = time.Now().UTC().Format(time.RFC3339)
	encoded, _ := json.Marshal(metaMap)
	if _, err = tx.ExecContext(ctx, "UPDATE message_conversation_message SET message_type='system',content='[消息已撤回]',metadata=?,updated_at=NOW(6) WHERE id=? AND conversation_id=?", encoded, messageID, conversationID); err != nil {
		return ConversationMessage{}, err
	}
	if err = tx.Commit(); err != nil {
		return ConversationMessage{}, err
	}
	items, err := s.scanConversationMessages(ctx, `SELECT m.id,m.conversation_id,COALESCE(m.sender_id,0),COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(a.username,''),COALESCE(a.thumb,''),m.message_type,m.content,m.metadata,COALESCE(m.reply_to_id,0),m.is_deleted,DATE_FORMAT(m.created_at,'%Y-%m-%dT%H:%i:%s'),DATE_FORMAT(m.updated_at,'%Y-%m-%dT%H:%i:%s') FROM message_conversation_message m LEFT JOIN mimu_admin a ON a.id=m.sender_id WHERE m.id=?`, messageID)
	if err != nil || len(items) == 0 {
		return ConversationMessage{}, err
	}
	return items[0], nil
}

func (s MySQLStore) Collaboration(ctx context.Context, userID, targetID int64) (Collaboration, error) {
	var result Collaboration
	var target CollaborationTarget
	if err := s.db.QueryRowContext(ctx, "SELECT id,COALESCE(NULLIF(name,''),username),username,'' FROM mimu_admin WHERE id=? AND status=1", targetID).Scan(&target.ID, &target.Name, &target.Username, &target.Department); err != nil {
		return result, err
	}
	result.TargetUser = target
	result.Modules = []CollaborationModule{}
	// Keep collaboration data permission-scoped to records explicitly owned by either user.
	queries := []struct{ module, name, icon, itemType, label, url, query string }{
		{"project", "项目协作", "layui-icon-template-1", "project", "项目", "/project/detail/%d/", `SELECT id,name,CAST(status AS CHAR),DATE_FORMAT(create_time,'%Y-%m-%d') FROM project WHERE delete_time IS NULL AND (manager_id IN (?,?) OR creator_id IN (?,?)) ORDER BY create_time DESC LIMIT 10`},
		{"customer", "客户协作", "layui-icon-user", "customer", "客户", "/customer/detail/%d/", `SELECT id,name,'',DATE_FORMAT(create_time,'%Y-%m-%d') FROM mimu_customer WHERE delete_time=0 AND (admin_id IN (?,?) OR belong_uid IN (?,?)) ORDER BY create_time DESC LIMIT 10`},
		{"task", "任务协作", "layui-icon-list", "task", "任务", "/task/detail/%d/", `SELECT id,title,status,DATE_FORMAT(created_at,'%Y-%m-%d') FROM personal_task WHERE user_id IN (?,?) OR user_id IN (?,?) ORDER BY created_at DESC LIMIT 10`},
	}
	for _, q := range queries {
		rows, err := s.db.QueryContext(ctx, q.query, userID, targetID, userID, targetID)
		if err != nil {
			continue
		}
		items := []CollaborationItem{}
		for rows.Next() {
			var id int64
			var title, status, date string
			if rows.Scan(&id, &title, &status, &date) == nil {
				items = append(items, CollaborationItem{ID: id, Title: title, Status: status, URL: fmt.Sprintf(q.url, id), Date: date, ItemType: q.itemType, ItemTypeLabel: q.label, QuickActions: []string{"view"}})
			}
		}
		rows.Close()
		if len(items) > 0 {
			result.Modules = append(result.Modules, CollaborationModule{Module: q.module, Name: q.name, Icon: q.icon, Count: len(items), Items: items})
		}
	}
	return result, nil
}

func (s MySQLStore) ShareContent(ctx context.Context, userID int64, module, search string, pageSize int) (ShareContent, error) {
	if pageSize < 1 || pageSize > 200 {
		pageSize = 50
	}
	module = strings.ToLower(strings.TrimSpace(module))
	result := ShareContent{Results: []ShareItem{}, TypeFilters: []ShareTypeFilter{{ID: "all", Label: "全部"}}}
	var rows *sql.Rows
	var err error
	like := "%" + search + "%"
	switch module {
	case "project":
		rows, err = s.db.QueryContext(ctx, "SELECT id,name,description,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i') FROM project WHERE delete_time IS NULL AND (manager_id=? OR creator_id=? OR EXISTS(SELECT 1 FROM project_member pm WHERE pm.project_id=project.id AND pm.user_id=?)) AND (name LIKE ? OR description LIKE ?) ORDER BY create_time DESC LIMIT ?", userID, userID, userID, like, like, pageSize)
	case "customer":
		rows, err = s.db.QueryContext(ctx, "SELECT id,name,content,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i') FROM mimu_customer WHERE delete_time=0 AND (admin_id=? OR belong_uid=?) AND name LIKE ? ORDER BY create_time DESC LIMIT ?", userID, userID, like, pageSize)
	case "task":
		rows, err = s.db.QueryContext(ctx, "SELECT id,title,description,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i') FROM personal_task WHERE user_id=? AND title LIKE ? ORDER BY created_at DESC LIMIT ?", userID, like, pageSize)
	default:
		return result, nil
	}
	if err != nil {
		return result, err
	}
	defer rows.Close()
	for rows.Next() {
		var id int64
		var title, summary, date string
		if rows.Scan(&id, &title, &summary, &date) != nil {
			continue
		}
		result.Results = append(result.Results, ShareItem{ID: id, Title: title, Name: title, URL: fmt.Sprintf("/%s/detail/%d/", module, id), Module: module, ItemType: module, ItemTypeLabel: module, CreatedAt: date, QuickActions: []string{"view"}, Summary: summary})
	}
	result.Count = len(result.Results)
	if result.Count > 0 {
		result.TypeFilters[0].Count = result.Count
		result.TypeFilters = append(result.TypeFilters, ShareTypeFilter{ID: module, Label: module, Count: result.Count})
	}
	return result, nil
}

func (s MySQLStore) CardAction(ctx context.Context, userID int64, input CardActionInput) (map[string]any, error) {
	_ = ctx
	_ = userID
	result := cardActionResult(input)
	if result["success"] == false {
		return result, nil
	}
	return result, nil
}

func cardActionResult(input CardActionInput) map[string]any {
	urlMap := map[string]string{"project": "/project/detail/%d/", "customer": "/customer/detail/%d/", "contract": "/customer/orders/%d/detail/", "approval": "/approval/%d/", "task": "/task/detail/%d/", "file": "/disk/file/preview/%d/", "disk": "/disk/file/preview/%d/", "production": "/production/task/plan/detail/%d/", "finance": "/finance/expense/view/%d/"}
	pattern, ok := urlMap[input.Module]
	if !ok {
		return map[string]any{"success": false, "message": "不支持的模块"}
	}
	result := map[string]any{"success": true, "url": fmt.Sprintf(pattern, input.ItemID)}
	switch input.Action {
	case "preview":
		if input.Module != "file" && input.Module != "disk" {
			return map[string]any{"success": false, "message": "该模块不支持预览"}
		}
		result["action"] = "preview"
	case "download":
		if input.Module == "file" || input.Module == "disk" {
			result["action"] = "download"
			result["url"] = fmt.Sprintf("/disk/file/download/%d/", input.ItemID)
		} else if input.Module == "contract" {
			result["action"] = "download"
		} else {
			return map[string]any{"success": false, "message": "该模块不支持下载"}
		}
	case "view", "approve", "claim", "comment", "sign", "update", "approve_finance", "follow", "contact", "complete":
		// These actions return the canonical detail URL. Module-specific stores
		// may perform the mutation before this response is consumed.
	default:
		return map[string]any{"success": false, "message": "不支持的操作"}
	}
	return result
}

var _ MessageExtensionStore = MySQLStore{}
