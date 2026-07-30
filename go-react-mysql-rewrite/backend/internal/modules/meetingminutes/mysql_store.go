package meetingminutes

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Minute, int, error) {
	where, args := " WHERE (m.user_id=? OR m.is_public=1)", []any{userID}
	if filter.Search != "" {
		where += " AND (m.title LIKE ? OR m.content LIKE ? OR m.decisions LIKE ?)"
		value := "%" + filter.Search + "%"
		args = append(args, value, value, value)
	}
	if filter.MeetingType != "" {
		where += " AND m.meeting_type=?"
		args = append(args, filter.MeetingType)
	}
	if filter.DateFrom != "" {
		where += " AND m.meeting_date>=?"
		args = append(args, filter.DateFrom)
	}
	if filter.DateTo != "" {
		where += " AND m.meeting_date<DATE_ADD(?,INTERVAL 1 DAY)"
		args = append(args, filter.DateTo)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM personal_meeting_minutes m"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, minuteSelect+where+" ORDER BY m.meeting_date DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Minute{}
	for rows.Next() {
		var item Minute
		if err := scanMinute(rows, &item); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Detail(ctx context.Context, userID, id int64) (Minute, error) {
	var item Minute
	err := scanMinute(s.db.QueryRowContext(ctx, minuteSelect+" WHERE m.id=? AND (m.user_id=? OR m.is_public=1)", id, userID), &item)
	return item, err
}
func (s MySQLStore) Document(ctx context.Context, id int64) (Minute, error) {
	var item Minute
	err := scanMinute(s.db.QueryRowContext(ctx, minuteSelect+" WHERE m.id=?", id), &item)
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Minute, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO personal_meeting_minutes (title,meeting_type,meeting_date,location,host,recorder_id,attendees,content,decisions,action_items,attachments,is_public,user_id,meeting_record_id,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Title, input.MeetingType, input.MeetingDate, input.Location, input.Host, userID, input.Attendees, input.Content, input.Decisions, input.ActionItems, input.Attachments, input.Public, userID, nullID(input.MeetingRecord))
	if err != nil {
		return Minute{}, err
	}
	id, err := result.LastInsertId()
	return Minute{ID: id, Title: input.Title}, err
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) error {
	return affected(s.db.ExecContext(ctx, "UPDATE personal_meeting_minutes SET title=?,meeting_type=?,meeting_date=?,location=?,host=?,attendees=?,content=?,decisions=?,action_items=?,attachments=?,is_public=?,meeting_record_id=?,updated_at=NOW(6) WHERE id=? AND user_id=?", input.Title, input.MeetingType, input.MeetingDate, input.Location, input.Host, input.Attendees, input.Content, input.Decisions, input.ActionItems, input.Attachments, input.Public, nullID(input.MeetingRecord), id, userID))
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	return affected(s.db.ExecContext(ctx, "DELETE FROM personal_meeting_minutes WHERE id=? AND user_id=?", id, userID))
}
func nullID(id int64) any {
	if id < 1 {
		return nil
	}
	return id
}

type rowScanner interface{ Scan(...any) error }

func scanMinute(row rowScanner, item *Minute) error {
	return row.Scan(&item.ID, &item.Title, &item.MeetingType, &item.MeetingDate, &item.Location, &item.Host, &item.Attendees, &item.Content, &item.Decisions, &item.ActionItems, &item.Attachments, &item.Public, &item.OwnerID, &item.RecorderName, &item.MeetingRecord)
}
func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

const minuteSelect = "SELECT m.id,m.title,m.meeting_type,DATE_FORMAT(m.meeting_date,'%Y-%m-%dT%H:%i'),m.location,m.host,m.attendees,m.content,m.decisions,m.action_items,m.attachments,m.is_public,m.user_id,COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(m.meeting_record_id,0) FROM personal_meeting_minutes m LEFT JOIN mimu_admin a ON a.id=m.recorder_id"

var _ Store = MySQLStore{}
