package officecore

import (
	"context"
	"database/sql"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

const noticeFields = "n.id,n.title,n.content,n.notice_type,n.is_top,n.is_published,COALESCE(DATE_FORMAT(n.publish_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(DATE_FORMAT(n.expire_time,'%Y-%m-%d %H:%i:%s'),''),n.author_id,COALESCE(NULLIF(a.name,''),a.username,'')"
const noticeFrom = " FROM system_notice n JOIN mimu_admin a ON a.id=n.author_id"

func (s MySQLStore) List(ctx context.Context, filter NoticeFilter) ([]Notice, int, error) {
	clauses, args := []string{"1=1"}, []any{}
	if filter.Search != "" {
		clauses, args = append(clauses, "(n.title LIKE ? OR n.content LIKE ?)"), append(args, "%"+filter.Search+"%", "%"+filter.Search+"%")
	}
	if filter.NoticeType != "" {
		clauses, args = append(clauses, "n.notice_type=?"), append(args, filter.NoticeType)
	}
	if filter.Published == "true" || filter.Published == "1" {
		clauses = append(clauses, "n.is_published=1")
	}
	where := " WHERE " + strings.Join(clauses, " AND ")
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*)"+noticeFrom+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	page, limit := filter.Page, filter.Limit
	if page < 1 {
		page = 1
	}
	if limit < 1 {
		limit = 20
	}
	rows, err := s.db.QueryContext(ctx, "SELECT "+noticeFields+noticeFrom+where+" ORDER BY n.is_top DESC,n.publish_time DESC,n.id DESC LIMIT ? OFFSET ?", append(args, limit, (page-1)*limit)...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Notice{}
	for rows.Next() {
		item, err := scanNotice(rows)
		if err != nil {
			return nil, 0, err
		}
		item.DepartmentIDs, _ = s.audiences(ctx, "system_notice_target_department", "department_id", item.ID)
		item.UserIDs, _ = s.audiences(ctx, "system_notice_target_user", "user_id", item.ID)
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Notice, error) {
	item, err := scanNotice(s.db.QueryRowContext(ctx, "SELECT "+noticeFields+noticeFrom+" WHERE n.id=?", id))
	if err != nil {
		return Notice{}, err
	}
	item.DepartmentIDs, err = s.audiences(ctx, "system_notice_target_department", "department_id", id)
	if err != nil {
		return Notice{}, err
	}
	item.UserIDs, err = s.audiences(ctx, "system_notice_target_user", "user_id", id)
	return item, err
}
func (s MySQLStore) Save(ctx context.Context, actor int64, input NoticeInput) (Notice, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Notice{}, err
	}
	defer tx.Rollback()
	id := input.ID
	if id > 0 {
		result, err := tx.ExecContext(ctx, "UPDATE system_notice SET title=?,content=?,notice_type=?,is_top=?,is_published=?,expire_time=NULLIF(?,''),publish_time=CASE WHEN ? THEN COALESCE(publish_time,NOW(6)) ELSE NULL END,updated_at=NOW(6) WHERE id=?", input.Title, input.Content, input.NoticeType, input.Top, input.Published, input.ExpireTime, input.Published, id)
		if err != nil {
			return Notice{}, err
		}
		affected, _ := result.RowsAffected()
		if affected == 0 {
			return Notice{}, sql.ErrNoRows
		}
	} else {
		result, err := tx.ExecContext(ctx, "INSERT INTO system_notice(title,content,notice_type,is_top,is_published,publish_time,expire_time,author_id,created_at,updated_at) VALUES(?,?,?,?,?,CASE WHEN ? THEN NOW(6) ELSE NULL END,NULLIF(?,''),?,NOW(6),NOW(6))", input.Title, input.Content, input.NoticeType, input.Top, input.Published, input.Published, input.ExpireTime, actor)
		if err != nil {
			return Notice{}, err
		}
		id, _ = result.LastInsertId()
	}
	if err = saveAudience(ctx, tx, "system_notice_target_department", "department_id", id, input.DepartmentIDs); err != nil {
		return Notice{}, err
	}
	if err = saveAudience(ctx, tx, "system_notice_target_user", "user_id", id, input.UserIDs); err != nil {
		return Notice{}, err
	}
	if err = tx.Commit(); err != nil {
		return Notice{}, err
	}
	return s.Get(ctx, id)
}
func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM system_notice WHERE id=?", id)
	if err != nil {
		return err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func (s MySQLStore) Publish(ctx context.Context, id int64) (Notice, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_notice SET is_published=1,publish_time=COALESCE(publish_time,NOW(6)),updated_at=NOW(6) WHERE id=?", id)
	if err != nil {
		return Notice{}, err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return Notice{}, sql.ErrNoRows
	}
	return s.Get(ctx, id)
}

type rowScanner interface{ Scan(...any) error }

func scanNotice(row rowScanner) (Notice, error) {
	var item Notice
	var top, published int
	err := row.Scan(&item.ID, &item.Title, &item.Content, &item.NoticeType, &top, &published, &item.PublishTime, &item.ExpireTime, &item.AuthorID, &item.AuthorName)
	item.Top, item.Published = top == 1, published == 1
	return item, err
}
func (s MySQLStore) audiences(ctx context.Context, table, column string, noticeID int64) ([]int64, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT "+column+" FROM "+table+" WHERE notice_id=? ORDER BY "+column, noticeID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ids := []int64{}
	for rows.Next() {
		var id int64
		if err = rows.Scan(&id); err != nil {
			return nil, err
		}
		ids = append(ids, id)
	}
	return ids, rows.Err()
}
func saveAudience(ctx context.Context, tx *sql.Tx, table, column string, noticeID int64, ids []int64) error {
	if _, err := tx.ExecContext(ctx, "DELETE FROM "+table+" WHERE notice_id=?", noticeID); err != nil {
		return err
	}
	for _, id := range ids {
		if _, err := tx.ExecContext(ctx, "INSERT INTO "+table+"(notice_id,"+column+") VALUES(?,?)", noticeID, id); err != nil {
			return err
		}
	}
	return nil
}

var _ Store = MySQLStore{}
