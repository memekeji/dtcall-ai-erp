package oameeting

import (
	"context"
	"database/sql"
	"strconv"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Meeting, int, error) {
	where, args := visibleWhere(userID)
	if filter.Search != "" {
		where += " AND m.title LIKE ?"
		args = append(args, "%"+filter.Search+"%")
	}
	if filter.HostID != "" {
		where += " AND m.host_id=?"
		args = append(args, filter.HostID)
	}
	if filter.DateFrom != "" {
		where += " AND m.meeting_date>=?"
		args = append(args, filter.DateFrom)
	}
	if filter.DateTo != "" {
		where += " AND m.meeting_date<DATE_ADD(?, INTERVAL 1 DAY)"
		args = append(args, filter.DateTo)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM oa_meeting_record m"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	rows, err := s.db.QueryContext(ctx, meetingSelect+where+" GROUP BY m.id ORDER BY m.meeting_date DESC, m.id DESC", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Meeting{}
	for rows.Next() {
		item, err := scanMeeting(rows)
		if err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Detail(ctx context.Context, userID, id int64) (Meeting, error) {
	where, args := visibleWhere(userID)
	args = append([]any{id}, args...)
	item, err := scanMeeting(s.db.QueryRowContext(ctx, meetingSelect+" WHERE m.id=? AND "+strings.TrimPrefix(where, " WHERE ")+" GROUP BY m.id", args...))
	if err == sql.ErrNoRows {
		return Meeting{}, ErrForbidden
	}
	return item, err
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Meeting, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Meeting{}, err
	}
	defer tx.Rollback()
	if input.RoomID > 0 {
		var exists int
		if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM oa_meeting_room WHERE id=? AND status='active' AND is_deleted=0 AND deleted_at IS NULL", input.RoomID).Scan(&exists); err != nil || exists == 0 {
			return Meeting{}, ErrNotFound
		}
		var conflicts int
		if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM oa_meeting_record WHERE room_id=? AND is_deleted=0 AND deleted_at IS NULL AND status IN ('scheduled','confirmed','in_progress') AND meeting_date<? AND meeting_end_time>?", input.RoomID, input.EndTime, input.MeetingDate).Scan(&conflicts); err != nil {
			return Meeting{}, err
		}
		if conflicts > 0 {
			return Meeting{}, ErrRoomConflict
		}
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO oa_meeting_record (title,meeting_type,meeting_date,meeting_end_time,duration,room_id,location,host_id,recorder_id,content,status,created_at,updated_at) VALUES (?,?,?,?,?,NULLIF(?,0),?,?,?,?,?,'confirmed',NOW(6),NOW(6))", input.Title, input.MeetingType, input.MeetingDate, input.EndTime, int(input.EndTime.Sub(input.MeetingDate).Minutes()), input.RoomID, input.Location, userID, userID, input.Content)
	if err != nil {
		return Meeting{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Meeting{}, err
	}
	seen := map[int64]bool{userID: true}
	for _, participantID := range input.ParticipantIDs {
		if participantID < 1 || seen[participantID] {
			continue
		}
		seen[participantID] = true
		if _, err = tx.ExecContext(ctx, "INSERT IGNORE INTO oa_meeting_record_participants (meetingrecord_id,user_id) VALUES (?,?)", id, participantID); err != nil {
			return Meeting{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Meeting{}, err
	}
	return Meeting{ID: id, Title: input.Title}, nil
}
func (s MySQLStore) CreateTemporary(ctx context.Context, userID int64, input TemporaryInput) (Meeting, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Meeting{}, err
	}
	defer tx.Rollback()
	end := input.MeetingDate.Add(time.Hour)
	result, err := tx.ExecContext(ctx, "INSERT INTO oa_meeting_record (title,meeting_type,meeting_date,meeting_end_time,duration,host_id,recorder_id,status,created_at,updated_at) VALUES (?,'other',?,?,60,?,?,'completed',NOW(6),NOW(6))", input.Title, input.MeetingDate, end, userID, userID)
	if err != nil {
		return Meeting{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Meeting{}, err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO oa_meeting_record_participants (meetingrecord_id,user_id) VALUES (?,?)", id, userID); err != nil {
		return Meeting{}, err
	}
	if err = tx.Commit(); err != nil {
		return Meeting{}, err
	}
	return Meeting{ID: id, Title: input.Title, MeetingType: "other", MeetingDate: input.MeetingDate.Format("2006-01-02 15:04:05"), EndTime: end.Format("2006-01-02 15:04:05"), HostID: userID, RecorderID: userID, ParticipantIDs: []int64{userID}, ActionItems: []string{}, Status: "completed"}, nil
}
func (s MySQLStore) UpdateSummary(ctx context.Context, userID, id int64, summary, resolution string) error {
	result, err := s.db.ExecContext(ctx, "UPDATE oa_meeting_record SET summary=?,resolution=?,updated_at=NOW(6) WHERE id=? AND is_deleted=0 AND deleted_at IS NULL AND (recorder_id=? OR host_id=?)", summary, resolution, id, userID, userID)
	return affected(result, err)
}
func (s MySQLStore) UpdateAudio(ctx context.Context, userID, id int64, path string) error {
	where, args := visibleWhere(userID)
	query := "UPDATE oa_meeting_record m SET m.audio_file=?,m.updated_at=NOW(6)" + where + " AND m.id=?"
	args = append([]any{path}, args...)
	args = append(args, id)
	result, err := s.db.ExecContext(ctx, query, args...)
	return affected(result, err)
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE oa_meeting_record SET is_deleted=1,deleted_at=NOW(6),updated_at=NOW(6) WHERE id=? AND is_deleted=0 AND deleted_at IS NULL AND (recorder_id=? OR host_id=? OR EXISTS (SELECT 1 FROM oa_meeting_record_participants p WHERE p.meetingrecord_id=oa_meeting_record.id AND p.user_id=?))", id, userID, userID, userID)
	return affected(result, err)
}
func (s MySQLStore) Rooms(ctx context.Context) ([]Room, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,location,capacity,has_projector,has_whiteboard,has_tv,has_phone,has_wifi,CONCAT_WS(',',IF(has_projector=1,'投影仪',NULL),IF(has_whiteboard=1,'白板',NULL),IF(has_tv=1,'电视',NULL),IF(has_phone=1,'电话',NULL),IF(has_wifi=1,'WiFi',NULL)) FROM oa_meeting_room WHERE status='active' AND is_deleted=0 AND deleted_at IS NULL ORDER BY code,id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Room{}
	for rows.Next() {
		var item Room
		if err := rows.Scan(&item.ID, &item.Title, &item.Code, &item.Location, &item.Capacity, &item.HasProjector, &item.HasWhiteboard, &item.HasTV, &item.HasPhone, &item.HasWiFi, &item.EquipmentDisplay); err != nil {
			return nil, err
		}
		if item.EquipmentDisplay == "" {
			item.EquipmentDisplay = "无"
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Users(ctx context.Context) ([]User, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT a.id,COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(d.name,'') FROM mimu_admin a LEFT JOIN department_department d ON d.id=a.did WHERE a.status=1 ORDER BY COALESCE(NULLIF(a.name,''),a.username),a.id")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []User{}
	for rows.Next() {
		var item User
		if err := rows.Scan(&item.ID, &item.Name, &item.Department); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

type scanner interface{ Scan(...any) error }

func scanMeeting(row scanner) (Meeting, error) {
	var item Meeting
	var ids string
	var actions string
	err := row.Scan(&item.ID, &item.Title, &item.MeetingType, &item.MeetingDate, &item.EndTime, &item.HostID, &item.HostName, &item.RecorderID, &item.RecorderName, &item.RoomID, &item.Room, &item.Location, &item.JoinNames, &ids, &item.Content, &item.Summary, &item.Resolution, &actions, &item.AudioFile, &item.Status)
	for _, raw := range strings.Split(ids, ",") {
		if id, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64); err == nil && id > 0 {
			item.ParticipantIDs = append(item.ParticipantIDs, id)
		}
	}
	if actions != "" {
		for _, value := range strings.Split(actions, ";") {
			if value = strings.TrimSpace(value); value != "" {
				item.ActionItems = append(item.ActionItems, value)
			}
		}
	}
	if item.ParticipantIDs == nil {
		item.ParticipantIDs = []int64{}
	}
	if item.ActionItems == nil {
		item.ActionItems = []string{}
	}
	return item, err
}
func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func visibleWhere(userID int64) (string, []any) {
	return " WHERE m.is_deleted=0 AND m.deleted_at IS NULL AND (m.recorder_id=? OR m.host_id=? OR EXISTS (SELECT 1 FROM oa_meeting_record_participants p WHERE p.meetingrecord_id=m.id AND p.user_id=?) OR EXISTS (SELECT 1 FROM oa_meeting_record_attendees a WHERE a.meetingrecord_id=m.id AND a.user_id=?) OR EXISTS (SELECT 1 FROM oa_meeting_record_shared_users s WHERE s.meetingrecord_id=m.id AND s.user_id=?))", []any{userID, userID, userID, userID, userID}
}

const meetingSelect = "SELECT m.id,m.title,m.meeting_type,DATE_FORMAT(m.meeting_date,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(m.meeting_end_time,'%Y-%m-%d %H:%i:%s'),COALESCE(m.host_id,0),COALESCE(NULLIF(host.name,''),host.username,''),COALESCE(m.recorder_id,0),COALESCE(NULLIF(recorder.name,''),recorder.username,''),COALESCE(m.room_id,0),COALESCE(room.name,''),m.location,COALESCE(GROUP_CONCAT(DISTINCT COALESCE(NULLIF(participant.name,''),participant.username,'') ORDER BY participant.id SEPARATOR ', '),''),COALESCE(GROUP_CONCAT(DISTINCT p.user_id ORDER BY p.user_id SEPARATOR ','),''),COALESCE(m.content,''),COALESCE(m.summary,''),COALESCE(m.resolution,''),COALESCE(m.action_items,''),COALESCE(m.audio_file,''),m.status FROM oa_meeting_record m LEFT JOIN mimu_admin host ON host.id=m.host_id LEFT JOIN mimu_admin recorder ON recorder.id=m.recorder_id LEFT JOIN oa_meeting_room room ON room.id=m.room_id LEFT JOIN oa_meeting_record_participants p ON p.meetingrecord_id=m.id LEFT JOIN mimu_admin participant ON participant.id=p.user_id"

var _ Store = MySQLStore{}
