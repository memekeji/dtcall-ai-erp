package messagecore

import (
	"context"
	"database/sql"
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

const messageSelect = "SELECT m.id,m.title,m.content,m.priority,COALESCE(c.id,0),COALESCE(c.name,''),COALESCE(c.code,''),COALESCE(c.type,''),COALESCE(c.icon,''),COALESCE(s.id,0),COALESCE(NULLIF(s.name,''),s.username,''),COALESCE(s.username,''),COALESCE(s.thumb,''),r.is_read,r.is_starred,COALESCE(DATE_FORMAT(r.read_time,'%Y-%m-%d %H:%i:%s'),''),m.action_url,DATE_FORMAT(m.created_at,'%Y-%m-%d %H:%i:%s') FROM message_user_relation r JOIN message m ON m.id=r.message_id LEFT JOIN message_category c ON c.id=m.category_id LEFT JOIN mimu_admin s ON s.id=m.sender_id"

var _ Store = MySQLStore{}
