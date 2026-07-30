package diskcore

import (
	"context"
	"database/sql"
	"errors"
)

var ErrNotFound = errors.New("disk item not found")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db} }
func (s MySQLStore) List(c context.Context, u int64, parent *int64, search string) (Listing, error) {
	where, args := " WHERE owner_id=? AND delete_time IS NULL", []any{u}
	if parent == nil {
		where += " AND parent_id IS NULL"
	} else {
		where += " AND parent_id=?"
		args = append(args, *parent)
	}
	if search != "" {
		where += " AND name LIKE ?"
		args = append(args, "%"+search+"%")
	}
	rows, e := s.db.QueryContext(c, "SELECT id,name,parent_id,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_folder"+where+" ORDER BY name", args...)
	if e != nil {
		return Listing{}, e
	}
	defer rows.Close()
	x := Listing{Folders: []Folder{}, Files: []File{}}
	for rows.Next() {
		var v Folder
		if e = rows.Scan(&v.ID, &v.Name, &v.ParentID, &v.UpdatedAt); e != nil {
			return x, e
		}
		x.Folders = append(x.Folders, v)
	}
	fwhere, fargs := " WHERE owner_id=? AND delete_time IS NULL", []any{u}
	if parent == nil {
		fwhere += " AND folder_id IS NULL"
	} else {
		fwhere += " AND folder_id=?"
		fargs = append(fargs, *parent)
	}
	if search != "" {
		fwhere += " AND name LIKE ?"
		fargs = append(fargs, "%"+search+"%")
	}
	rows, e = s.db.QueryContext(c, "SELECT id,name,file_type,file_size,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_file"+fwhere+" ORDER BY update_time DESC", fargs...)
	if e != nil {
		return x, e
	}
	defer rows.Close()
	for rows.Next() {
		var v File
		if e = rows.Scan(&v.ID, &v.Name, &v.FileType, &v.FileSize, &v.UpdatedAt); e != nil {
			return x, e
		}
		x.Files = append(x.Files, v)
	}
	return x, rows.Err()
}
func (s MySQLStore) CreateFolder(c context.Context, u int64, v FolderInput) (Folder, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO disk_folder (name,parent_id,owner_id,permission_level,create_time,update_time) VALUES (?,?,?,1,NOW(6),NOW(6))", v.Name, v.ParentID, u)
	if e != nil {
		return Folder{}, e
	}
	id, e := r.LastInsertId()
	return Folder{ID: id, Name: v.Name, ParentID: v.ParentID}, e
}
func (s MySQLStore) Upload(c context.Context, u int64, v UploadInput) (File, error) {
	r, e := s.db.ExecContext(c, "INSERT INTO disk_file (name,original_name,file_path,file_size,file_ext,file_type,mime_type,folder_id,owner_id,permission_level,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,1,NOW(6),NOW(6))", v.Name, v.OriginalName, v.FilePath, v.Size, v.FileExt, v.FileType, v.MimeType, v.FolderID, u)
	if e != nil {
		return File{}, e
	}
	id, e := r.LastInsertId()
	return File{ID: id, Name: v.Name}, e
}
func (s MySQLStore) MoveFile(c context.Context, u, id int64, target *int64) error {
	return diskAffected(s.db.ExecContext(c, "UPDATE disk_file SET folder_id=?,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", target, id, u))
}
func (s MySQLStore) MoveFolder(c context.Context, u, id int64, target *int64) error {
	if target != nil && *target == id {
		return ErrNotFound
	}
	return diskAffected(s.db.ExecContext(c, "UPDATE disk_folder SET parent_id=?,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", target, id, u))
}
func (s MySQLStore) DeleteFile(c context.Context, u, id int64) error {
	return diskAffected(s.db.ExecContext(c, "UPDATE disk_file SET delete_time=NOW(6),update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", id, u))
}
func (s MySQLStore) DeleteFolder(c context.Context, u, id int64) error {
	return diskAffected(s.db.ExecContext(c, "UPDATE disk_folder SET delete_time=NOW(6),update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", id, u))
}
func diskAffected(r sql.Result, e error) error {
	if e != nil {
		return e
	}
	n, e := r.RowsAffected()
	if e != nil || n == 0 {
		return ErrNotFound
	}
	return nil
}

var _ Store = MySQLStore{}
