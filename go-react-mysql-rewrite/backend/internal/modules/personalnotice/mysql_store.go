package personalnotice

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, filter Filter) ([]Notice, int, error) {
	where, args := " WHERE 1=1", []any{}
	if filter.PublishedOnly {
		where += " AND n.is_published=1"
	}
	if filter.NoticeType != "" {
		where += " AND n.notice_type=?"
		args = append(args, filter.NoticeType)
	}
	if filter.Search != "" {
		where += " AND (n.title LIKE ? OR n.content LIKE ?)"
		value := "%" + filter.Search + "%"
		args = append(args, value, value)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM system_notice n"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, noticeSelect+where+" ORDER BY n.is_top DESC,n.publish_time DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Notice{}
	for rows.Next() {
		var item Notice
		if err := rows.Scan(&item.ID, &item.Title, &item.Content, &item.NoticeType, &item.Top, &item.Published, &item.PublishTime, &item.ExpireTime, &item.AuthorName); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

const noticeSelect = "SELECT n.id,n.title,n.content,n.notice_type,n.is_top,n.is_published,COALESCE(DATE_FORMAT(n.publish_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(DATE_FORMAT(n.expire_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(NULLIF(a.name,''),a.username,'') FROM system_notice n LEFT JOIN mimu_admin a ON a.id=n.author_id"

var _ Store = MySQLStore{}
