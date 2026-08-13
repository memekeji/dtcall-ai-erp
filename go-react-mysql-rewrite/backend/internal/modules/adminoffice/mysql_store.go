package adminoffice

import (
	"context"
	"database/sql"
	"fmt"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListRooms(ctx context.Context) ([]Room, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,location,capacity,has_projector,has_whiteboard,has_tv,has_phone,has_wifi,COALESCE(equipment_list,''),COALESCE(description,''),status FROM oa_meeting_room WHERE is_deleted=0 ORDER BY id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Room{}
	for rows.Next() {
		var x Room
		var p, w, t, ph, wi int
		if err = rows.Scan(&x.ID, &x.Name, &x.Code, &x.Location, &x.Capacity, &p, &w, &t, &ph, &wi, &x.Equipment, &x.Description, &x.Status); err != nil {
			return nil, err
		}
		x.HasProjector = p == 1
		x.HasWhiteboard = w == 1
		x.HasTV = t == 1
		x.HasPhone = ph == 1
		x.HasWiFi = wi == 1
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) SaveRoom(ctx context.Context, x Room) (Room, error) {
	if x.ID > 0 {
		_, err := s.db.ExecContext(ctx, "UPDATE oa_meeting_room SET name=?,code=?,location=?,capacity=?,has_projector=?,has_whiteboard=?,has_tv=?,has_phone=?,has_wifi=?,equipment_list=?,description=?,status=? WHERE id=? AND is_deleted=0", x.Name, x.Code, x.Location, x.Capacity, x.HasProjector, x.HasWhiteboard, x.HasTV, x.HasPhone, x.HasWiFi, x.Equipment, x.Description, x.Status, x.ID)
		return x, err
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO oa_meeting_room(name,code,location,capacity,has_projector,has_whiteboard,has_tv,has_phone,has_wifi,equipment_list,description,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", x.Name, x.Code, x.Location, x.Capacity, x.HasProjector, x.HasWhiteboard, x.HasTV, x.HasPhone, x.HasWiFi, x.Equipment, x.Description, x.Status)
	if err == nil {
		x.ID, _ = result.LastInsertId()
	}
	return x, err
}
func (s MySQLStore) DeleteRoom(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE oa_meeting_room SET is_deleted=1,deleted_at=NOW(6) WHERE id=? AND is_deleted=0", id)
	if err != nil {
		return err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}

func (s MySQLStore) ListReservations(ctx context.Context, userID int64, all bool) ([]Reservation, error) {
	where, args := "r.is_deleted=0", []any{}
	if !all {
		where += " AND r.organizer_id=?"
		args = append(args, userID)
	}
	rows, err := s.db.QueryContext(ctx, "SELECT r.id,r.meeting_room_id,COALESCE(room.name,''),r.organizer_id,COALESCE(u.name,u.username,''),r.title,r.start_time,r.end_time,COALESCE(r.description,''),r.status,COALESCE(r.approver_id,0) FROM system_meeting_reservation r JOIN oa_meeting_room room ON room.id=r.meeting_room_id JOIN mimu_admin u ON u.id=r.organizer_id WHERE "+where+" ORDER BY r.start_time DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Reservation{}
	for rows.Next() {
		var x Reservation
		if err = rows.Scan(&x.ID, &x.RoomID, &x.RoomName, &x.OrganizerID, &x.OrganizerName, &x.Title, &x.StartTime, &x.EndTime, &x.Description, &x.Status, &x.ApproverID); err != nil {
			return nil, err
		}
		x.AttendeeIDs, _ = s.reservationAttendees(ctx, x.ID)
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) reservationAttendees(ctx context.Context, id int64) ([]int64, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT user_id FROM system_meeting_reservation_attendees WHERE reservation_id=? ORDER BY user_id", id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []int64{}
	for rows.Next() {
		var v int64
		if err = rows.Scan(&v); err != nil {
			return nil, err
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) SaveReservation(ctx context.Context, userID int64, in ReservationInput) (Reservation, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Reservation{}, err
	}
	defer tx.Rollback()
	id := in.ID
	if id > 0 {
		result, e := tx.ExecContext(ctx, "UPDATE system_meeting_reservation SET meeting_room_id=?,title=?,start_time=?,end_time=?,description=?,status='pending',approver_id=NULL WHERE id=? AND organizer_id=? AND is_deleted=0", in.RoomID, in.Title, in.StartTime, in.EndTime, in.Description, id, userID)
		if e != nil {
			return Reservation{}, e
		}
		n, _ := result.RowsAffected()
		if n == 0 {
			return Reservation{}, ErrNotFound
		}
	} else {
		result, e := tx.ExecContext(ctx, "INSERT INTO system_meeting_reservation(meeting_room_id,organizer_id,title,start_time,end_time,description,status) VALUES(?,?,?,?,?,?,'pending')", in.RoomID, userID, in.Title, in.StartTime, in.EndTime, in.Description)
		if e != nil {
			return Reservation{}, e
		}
		id, _ = result.LastInsertId()
	}
	if _, err = tx.ExecContext(ctx, "DELETE FROM system_meeting_reservation_attendees WHERE reservation_id=?", id); err != nil {
		return Reservation{}, err
	}
	for _, participant := range in.AttendeeIDs {
		if _, err = tx.ExecContext(ctx, "INSERT IGNORE INTO system_meeting_reservation_attendees(reservation_id,user_id) VALUES(?,?)", id, participant); err != nil {
			return Reservation{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Reservation{}, err
	}
	items, err := s.ListReservations(ctx, userID, true)
	for _, item := range items {
		if item.ID == id {
			return item, err
		}
	}
	return Reservation{ID: id}, err
}
func (s MySQLStore) DeleteReservation(ctx context.Context, id, userID int64, all bool) error {
	query, args := "UPDATE system_meeting_reservation SET status='cancelled',is_deleted=1,deleted_at=NOW(6) WHERE id=? AND is_deleted=0", []any{id}
	if !all {
		query += " AND organizer_id=?"
		args = append(args, userID)
	}
	result, err := s.db.ExecContext(ctx, query, args...)
	if err != nil {
		return err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) DecideReservation(ctx context.Context, id, approver int64, status string) (Reservation, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_meeting_reservation SET status=?,approver_id=?,updated_at=NOW(6) WHERE id=? AND status='pending' AND is_deleted=0", status, approver, id)
	if err != nil {
		return Reservation{}, err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return Reservation{}, ErrNotFound
	}
	items, err := s.ListReservations(ctx, 0, true)
	for _, x := range items {
		if x.ID == id {
			return x, err
		}
	}
	return Reservation{ID: id, Status: status}, err
}

func (s MySQLStore) ListSeals(ctx context.Context) ([]Seal, error) { return s.seals(ctx, "", nil) }
func (s MySQLStore) seals(ctx context.Context, where string, args []any) ([]Seal, error) {
	query := "SELECT s.id,s.name,s.seal_type,COALESCE(s.keeper_id,0),COALESCE(u.name,u.username,''),s.location,COALESCE(s.description,''),s.is_active FROM system_seal s LEFT JOIN mimu_admin u ON u.id=s.keeper_id"
	if where != "" {
		query += " WHERE " + where
	}
	query += " ORDER BY s.name"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Seal{}
	for rows.Next() {
		var x Seal
		var active int
		if err = rows.Scan(&x.ID, &x.Name, &x.SealType, &x.KeeperID, &x.KeeperName, &x.Location, &x.Description, &active); err != nil {
			return nil, err
		}
		x.Active = active == 1
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) SaveSeal(ctx context.Context, x Seal) (Seal, error) {
	if x.ID > 0 {
		_, err := s.db.ExecContext(ctx, "UPDATE system_seal SET name=?,seal_type=?,keeper_id=NULLIF(?,0),location=?,description=?,is_active=? WHERE id=?", x.Name, x.SealType, x.KeeperID, x.Location, x.Description, x.Active, x.ID)
		return x, err
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO system_seal(name,seal_type,keeper_id,location,description,is_active) VALUES(?,?,NULLIF(?,0),?,?,?)", x.Name, x.SealType, x.KeeperID, x.Location, x.Description, x.Active)
	if err == nil {
		x.ID, _ = result.LastInsertId()
	}
	return x, err
}
func (s MySQLStore) DeleteSeal(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_seal", id)
}
func (s MySQLStore) ListSealApplications(ctx context.Context, userID int64, all bool) ([]SealApplication, error) {
	where, args := "a.is_deleted=0", []any{}
	if !all {
		where += " AND a.applicant_id=?"
		args = append(args, userID)
	}
	rows, err := s.db.QueryContext(ctx, "SELECT a.id,a.seal_id,s.name,a.applicant_id,COALESCE(u.name,u.username,''),a.purpose,a.document_title,DATE_FORMAT(a.use_date,'%Y-%m-%d'),a.copies,a.status,COALESCE(a.approver_id,0),COALESCE(a.approve_comment,'') FROM system_seal_application a JOIN system_seal s ON s.id=a.seal_id JOIN mimu_admin u ON u.id=a.applicant_id WHERE "+where+" ORDER BY a.id DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []SealApplication{}
	for rows.Next() {
		var x SealApplication
		if err = rows.Scan(&x.ID, &x.SealID, &x.SealName, &x.ApplicantID, &x.ApplicantName, &x.Purpose, &x.DocumentTitle, &x.UseDate, &x.Copies, &x.Status, &x.ApproverID, &x.ApproveComment); err != nil {
			return nil, err
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) SaveSealApplication(ctx context.Context, userID int64, in SealApplicationInput) (SealApplication, error) {
	id := in.ID
	var err error
	if id > 0 {
		_, err = s.db.ExecContext(ctx, "UPDATE system_seal_application SET seal_id=?,purpose=?,document_title=?,use_date=?,copies=?,status='pending',approver_id=NULL,approve_comment='' WHERE id=? AND applicant_id=? AND is_deleted=0", in.SealID, in.Purpose, in.DocumentTitle, in.UseDate, in.Copies, id, userID)
	} else {
		var result sql.Result
		result, err = s.db.ExecContext(ctx, "INSERT INTO system_seal_application(seal_id,applicant_id,purpose,document_title,use_date,copies,status) VALUES(?,?,?,?,?,?,'pending')", in.SealID, userID, in.Purpose, in.DocumentTitle, in.UseDate, in.Copies)
		if err == nil {
			id, _ = result.LastInsertId()
		}
	}
	if err != nil {
		return SealApplication{}, err
	}
	items, err := s.ListSealApplications(ctx, userID, true)
	for _, x := range items {
		if x.ID == id {
			return x, err
		}
	}
	return SealApplication{ID: id}, err
}
func (s MySQLStore) DeleteSealApplication(ctx context.Context, id, userID int64, all bool) error {
	return ownedSoftDelete(ctx, s.db, "system_seal_application", id, userID, all)
}
func (s MySQLStore) DecideSealApplication(ctx context.Context, id, approver int64, status, comment string) (SealApplication, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_seal_application SET status=?,approver_id=?,approve_time=NOW(6),approve_comment=? WHERE id=? AND status='pending' AND is_deleted=0", status, approver, comment, id)
	if err != nil {
		return SealApplication{}, err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return SealApplication{}, ErrNotFound
	}
	items, err := s.ListSealApplications(ctx, 0, true)
	for _, x := range items {
		if x.ID == id {
			return x, err
		}
	}
	return SealApplication{ID: id, Status: status}, err
}

func (s MySQLStore) ListCategories(ctx context.Context) ([]DocumentCategory, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT id,name,code,COALESCE(description,''),is_active FROM system_document_category WHERE is_deleted=0 ORDER BY code")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []DocumentCategory{}
	for rows.Next() {
		var x DocumentCategory
		var active int
		if err = rows.Scan(&x.ID, &x.Name, &x.Code, &x.Description, &active); err != nil {
			return nil, err
		}
		x.Active = active == 1
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) SaveCategory(ctx context.Context, x DocumentCategory) (DocumentCategory, error) {
	if x.ID > 0 {
		_, err := s.db.ExecContext(ctx, "UPDATE system_document_category SET name=?,code=?,description=?,is_active=? WHERE id=? AND is_deleted=0", x.Name, x.Code, x.Description, x.Active, x.ID)
		return x, err
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO system_document_category(name,code,description,is_active) VALUES(?,?,?,?)", x.Name, x.Code, x.Description, x.Active)
	if err == nil {
		x.ID, _ = result.LastInsertId()
	}
	return x, err
}
func (s MySQLStore) DeleteCategory(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_document_category", id)
}
func (s MySQLStore) ListDocuments(ctx context.Context, userID int64, all bool) ([]Document, error) {
	where, args := "d.is_deleted=0", []any{}
	if !all {
		where += " AND (d.status='published' OR d.author_id=?)"
		args = append(args, userID)
	}
	return s.documents(ctx, where, args)
}
func (s MySQLStore) GetDocument(ctx context.Context, id, userID int64, all bool) (Document, error) {
	where, args := "d.id=? AND d.is_deleted=0", []any{id}
	if !all {
		where += " AND (d.status='published' OR d.author_id=?)"
		args = append(args, userID)
	}
	items, err := s.documents(ctx, where, args)
	if err != nil {
		return Document{}, err
	}
	if len(items) == 0 {
		return Document{}, ErrNotFound
	}
	return items[0], nil
}
func (s MySQLStore) documents(ctx context.Context, where string, args []any) ([]Document, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT d.id,d.title,d.document_number,d.category_id,c.name,d.content,COALESCE(d.summary,''),COALESCE(d.author_id,0),d.status,d.urgency,d.security_level,COALESCE(d.attachments,''),COALESCE(d.current_reviewer_id,0),COALESCE(d.review_comment,'') FROM system_document d JOIN system_document_category c ON c.id=d.category_id WHERE "+where+" ORDER BY d.id DESC", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []Document{}
	for rows.Next() {
		var x Document
		if err = rows.Scan(&x.ID, &x.Title, &x.Number, &x.CategoryID, &x.CategoryName, &x.Content, &x.Summary, &x.AuthorID, &x.Status, &x.Urgency, &x.SecurityLevel, &x.Attachments, &x.ReviewerID, &x.ReviewComment); err != nil {
			return nil, err
		}
		out = append(out, x)
	}
	return out, rows.Err()
}
func (s MySQLStore) SaveDocument(ctx context.Context, userID int64, in DocumentInput) (Document, error) {
	id := in.ID
	if id > 0 {
		result, err := s.db.ExecContext(ctx, "UPDATE system_document SET title=?,category_id=?,content=?,summary=?,urgency=?,security_level=?,attachments=?,current_reviewer_id=NULLIF(?,0) WHERE id=? AND author_id=? AND is_deleted=0", in.Title, in.CategoryID, in.Content, in.Summary, in.Urgency, in.SecurityLevel, in.Attachments, in.ReviewerID, id, userID)
		if err != nil {
			return Document{}, err
		}
		n, _ := result.RowsAffected()
		if n == 0 {
			return Document{}, ErrNotFound
		}
	} else {
		if in.Number == "" {
			in.Number = fmt.Sprintf("GW-%d", timeNowUnix())
		}
		result, err := s.db.ExecContext(ctx, "INSERT INTO system_document(title,document_number,category_id,content,summary,author_id,status,urgency,security_level,attachments,current_reviewer_id) VALUES(?,?,?,?,?,?,'draft',?,?,?,NULLIF(?,0))", in.Title, in.Number, in.CategoryID, in.Content, in.Summary, userID, in.Urgency, in.SecurityLevel, in.Attachments, in.ReviewerID)
		if err != nil {
			return Document{}, err
		}
		id, _ = result.LastInsertId()
	}
	return s.GetDocument(ctx, id, userID, true)
}
func (s MySQLStore) DeleteDocument(ctx context.Context, id, userID int64, all bool) error {
	return ownedSoftDelete(ctx, s.db, "system_document", id, userID, all)
}
func (s MySQLStore) DecideDocument(ctx context.Context, id, reviewer int64, status, comment string) (Document, error) {
	result, err := s.db.ExecContext(ctx, "UPDATE system_document SET status=?,current_reviewer_id=?,review_comment=?,publish_time=CASE WHEN ?='published' THEN NOW(6) ELSE publish_time END WHERE id=? AND is_deleted=0", status, reviewer, comment, status, id)
	if err != nil {
		return Document{}, err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return Document{}, ErrNotFound
	}
	return s.GetDocument(ctx, id, reviewer, true)
}
func softDelete(ctx context.Context, db *sql.DB, table string, id int64) error {
	result, err := db.ExecContext(ctx, "UPDATE "+table+" SET is_deleted=1,deleted_at=NOW(6) WHERE id=? AND is_deleted=0", id)
	if err != nil {
		return err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func ownedSoftDelete(ctx context.Context, db *sql.DB, table string, id, userID int64, all bool) error {
	query, args := "UPDATE "+table+" SET is_deleted=1,deleted_at=NOW(6) WHERE id=? AND is_deleted=0", []any{id}
	if !all {
		owner := "applicant_id"
		if table == "system_document" {
			owner = "author_id"
		}
		query += " AND " + owner + "=?"
		args = append(args, userID)
	}
	result, err := db.ExecContext(ctx, query, args...)
	if err != nil {
		return err
	}
	n, _ := result.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
func timeNowUnix() int64 { return time.Now().Unix() }

var _ Store = MySQLStore{}
