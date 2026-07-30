package workreport

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }

const selectReport = "SELECT r.id,r.title,r.report_type,DATE_FORMAT(r.report_date,'%Y-%m-%d'),r.summary,r.completed_work,r.next_work,r.problems,r.suggestions,r.is_submitted,(SELECT COUNT(*) FROM personal_work_report_recipient_users x WHERE x.workreport_id=r.id) FROM personal_work_report r"

func (s MySQLStore) List(c context.Context, u int64, f Filter) ([]Report, int, error) {
	w := " WHERE r.user_id=?"
	a := []any{u}
	if f.Search != "" {
		w += " AND r.title LIKE ?"
		a = append(a, "%"+f.Search+"%")
	}
	if f.ReportType != "" {
		w += " AND r.report_type=?"
		a = append(a, f.ReportType)
	}
	var n int
	if e := s.db.QueryRowContext(c, "SELECT COUNT(*) FROM personal_work_report r"+w, a...).Scan(&n); e != nil {
		return nil, 0, e
	}
	rows, e := s.db.QueryContext(c, selectReport+w+" ORDER BY r.report_date DESC", a...)
	if e != nil {
		return nil, 0, e
	}
	defer rows.Close()
	items := []Report{}
	for rows.Next() {
		var x Report
		if e = rows.Scan(&x.ID, &x.Title, &x.ReportType, &x.ReportDate, &x.Summary, &x.CompletedWork, &x.NextWork, &x.Problems, &x.Suggestions, &x.Submitted, &x.RecipientCount); e != nil {
			return nil, 0, e
		}
		items = append(items, x)
	}
	return items, n, rows.Err()
}
func (s MySQLStore) Detail(c context.Context, u, id int64) (Report, error) {
	var x Report
	if e := s.db.QueryRowContext(c, selectReport+" WHERE r.user_id=? AND r.id=?", u, id).Scan(&x.ID, &x.Title, &x.ReportType, &x.ReportDate, &x.Summary, &x.CompletedWork, &x.NextWork, &x.Problems, &x.Suggestions, &x.Submitted, &x.RecipientCount); e != nil {
		return Report{}, e
	}
	rows, e := s.db.QueryContext(c, "SELECT admin_id FROM personal_work_report_recipient_users WHERE workreport_id=?", id)
	if e != nil {
		return Report{}, e
	}
	defer rows.Close()
	for rows.Next() {
		var v int64
		if e = rows.Scan(&v); e != nil {
			return Report{}, e
		}
		x.RecipientIDs = append(x.RecipientIDs, v)
	}
	return x, rows.Err()
}
func (s MySQLStore) Create(c context.Context, u int64, i Input) (Report, error) {
	tx, e := s.db.BeginTx(c, nil)
	if e != nil {
		return Report{}, e
	}
	defer tx.Rollback()
	r, e := tx.ExecContext(c, "INSERT INTO personal_work_report (title,report_type,report_date,summary,completed_work,next_work,problems,suggestions,attachments,user_id,department_id,is_submitted,submitted_at,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?, '',?,NULLIF((SELECT did FROM mimu_admin WHERE id=?),0),?,IF(?,NOW(6),NULL),NOW(6),NOW(6))", i.Title, i.ReportType, i.ReportDate, i.Summary, i.CompletedWork, i.NextWork, i.Problems, i.Suggestions, u, u, i.Submitted, i.Submitted)
	if e != nil {
		return Report{}, e
	}
	id, e := r.LastInsertId()
	if e != nil {
		return Report{}, e
	}
	if e = setRecipients(c, tx, id, i.RecipientIDs); e != nil {
		return Report{}, e
	}
	if e = tx.Commit(); e != nil {
		return Report{}, e
	}
	return Report{ID: id, Title: i.Title}, nil
}
func (s MySQLStore) Update(c context.Context, u, id int64, i Input) error {
	tx, e := s.db.BeginTx(c, nil)
	if e != nil {
		return e
	}
	defer tx.Rollback()
	r, e := tx.ExecContext(c, "UPDATE personal_work_report SET title=?,report_type=?,report_date=?,summary=?,completed_work=?,next_work=?,problems=?,suggestions=?,is_submitted=?,submitted_at=IF(?,COALESCE(submitted_at,NOW(6)),NULL),updated_at=NOW(6) WHERE id=? AND user_id=?", i.Title, i.ReportType, i.ReportDate, i.Summary, i.CompletedWork, i.NextWork, i.Problems, i.Suggestions, i.Submitted, i.Submitted, id, u)
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return sql.ErrNoRows
	}
	if _, e = tx.ExecContext(c, "DELETE FROM personal_work_report_recipient_users WHERE workreport_id=?", id); e != nil {
		return e
	}
	if e = setRecipients(c, tx, id, i.RecipientIDs); e != nil {
		return e
	}
	return tx.Commit()
}
func (s MySQLStore) Delete(c context.Context, u, id int64) error {
	r, e := s.db.ExecContext(c, "DELETE FROM personal_work_report WHERE id=? AND user_id=?", id, u)
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func setRecipients(c context.Context, tx *sql.Tx, id int64, ids []int64) error {
	for _, v := range ids {
		if _, e := tx.ExecContext(c, "INSERT INTO personal_work_report_recipient_users (workreport_id,admin_id) VALUES (?,?)", id, v); e != nil {
			return e
		}
	}
	return nil
}

var _ Store = MySQLStore{}
