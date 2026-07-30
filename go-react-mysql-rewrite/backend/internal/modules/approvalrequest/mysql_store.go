package approvalrequest

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Request, int, error) {
	where, args := " WHERE r.applicant_id=? AND r.is_deleted=0 AND r.deleted_at IS NULL", []any{userID}
	if filter.Search != "" {
		where += " AND (r.title LIKE ? OR r.content LIKE ? OR f.name LIKE ?)"
		term := "%" + filter.Search + "%"
		args = append(args, term, term, term)
	}
	if filter.Status != "" {
		where += " AND r.status=?"
		args = append(args, filter.Status)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM oa_approval_request r LEFT JOIN basedata_approval_flow f ON f.id=r.flow_id"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, requestSelect+where+" ORDER BY r.submit_time DESC, r.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Request{}
	for rows.Next() {
		var item Request
		if err := rows.Scan(&item.ID, &item.Title, &item.Content, &item.FlowID, &item.FlowName, &item.Status, &item.SubmitTime, &item.Attachments); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Request, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO oa_approval_request (title,content,applicant_id,flow_id,status,attachments,created_at,updated_at,submit_time,is_deleted) SELECT ?,?,?,f.id,?,?,NOW(6),NOW(6),NOW(6),0 FROM basedata_approval_flow f WHERE f.id=? AND f.is_active=1", input.Title, input.Content, userID, "pending", input.Attachments, input.FlowID)
	if err != nil {
		return Request{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Request{}, err
	}
	return Request{ID: id, Title: input.Title, FlowID: input.FlowID, Status: "pending"}, nil
}

func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) error {
	result, err := s.db.ExecContext(ctx, "UPDATE oa_approval_request r INNER JOIN basedata_approval_flow f ON f.id=? AND f.is_active=1 SET r.title=?,r.content=?,r.flow_id=?,r.attachments=?,r.updated_at=NOW(6) WHERE r.id=? AND r.applicant_id=? AND r.is_deleted=0 AND r.deleted_at IS NULL", input.FlowID, input.Title, input.Content, input.FlowID, input.Attachments, id, userID)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE oa_approval_request SET is_deleted=1,deleted_at=NOW(6),updated_at=NOW(6) WHERE id=? AND applicant_id=? AND is_deleted=0 AND deleted_at IS NULL", id, userID)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

const requestSelect = "SELECT r.id,r.title,r.content,r.flow_id,COALESCE(f.name,''),r.status,DATE_FORMAT(r.submit_time,'%Y-%m-%d %H:%i:%s'),r.attachments FROM oa_approval_request r LEFT JOIN basedata_approval_flow f ON f.id=r.flow_id"

var _ Store = MySQLStore{}
