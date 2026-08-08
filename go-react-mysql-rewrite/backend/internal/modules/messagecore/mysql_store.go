package messagecore

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"sort"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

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
