package diskcore

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"path/filepath"
	"strings"
)

var ErrNotFound = errors.New("disk item not found")
var ErrConflict = errors.New("disk item already exists")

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
func (s MySQLStore) ListStarred(c context.Context, u int64) ([]File, error) {
	rows, err := s.db.QueryContext(c, "SELECT id,name,original_name,file_type,file_size,folder_id,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_file WHERE owner_id=? AND delete_time IS NULL AND is_starred=1 ORDER BY update_time DESC", u)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []File{}
	for rows.Next() {
		var item File
		if err = rows.Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &item.FileSize, &item.FolderID, &item.UpdatedAt); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) ListRecycle(c context.Context, u int64) (Listing, error) {
	items := Listing{Folders: []Folder{}, Files: []File{}}
	rows, err := s.db.QueryContext(c, "SELECT id,name,parent_id,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(delete_time,'%Y-%m-%d %H:%i:%s') FROM disk_folder WHERE owner_id=? AND delete_time IS NOT NULL ORDER BY delete_time DESC", u)
	if err != nil {
		return items, err
	}
	for rows.Next() {
		var item Folder
		if err = rows.Scan(&item.ID, &item.Name, &item.ParentID, &item.CreatedAt, &item.UpdatedAt, &item.DeletedAt); err != nil {
			rows.Close()
			return items, err
		}
		items.Folders = append(items.Folders, item)
	}
	if err = rows.Err(); err != nil {
		rows.Close()
		return items, err
	}
	rows.Close()
	rows, err = s.db.QueryContext(c, "SELECT id,name,original_name,file_type,file_size,folder_id,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(delete_time,'%Y-%m-%d %H:%i:%s') FROM disk_file WHERE owner_id=? AND delete_time IS NOT NULL ORDER BY delete_time DESC", u)
	if err != nil {
		return items, err
	}
	defer rows.Close()
	for rows.Next() {
		var item File
		if err = rows.Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &item.FileSize, &item.FolderID, &item.CreatedAt, &item.UpdatedAt, &item.DeletedAt); err != nil {
			return items, err
		}
		items.Files = append(items.Files, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Search(c context.Context, u int64, query, fileType string) ([]SearchResult, error) {
	needle := "%" + query + "%"
	results := []SearchResult{}
	rows, err := s.db.QueryContext(c, "SELECT id,name,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i'),DATE_FORMAT(update_time,'%Y-%m-%d %H:%i'),parent_id FROM disk_folder WHERE owner_id=? AND delete_time IS NULL AND name LIKE ? ORDER BY update_time DESC LIMIT 20", u, needle)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		var item SearchResult
		var parent sql.NullInt64
		if err = rows.Scan(&item.ID, &item.Name, &item.CreatedAt, &item.UpdatedAt, &parent); err != nil {
			rows.Close()
			return nil, err
		}
		if parent.Valid {
			item.Path, err = s.folderPath(c, u, parent.Int64, item.Name)
		} else {
			item.Path = item.Name
		}
		if err != nil {
			rows.Close()
			return nil, err
		}
		item.Type = "folder"
		results = append(results, item)
	}
	if err = rows.Err(); err != nil {
		rows.Close()
		return nil, err
	}
	rows.Close()
	fileSQL := "SELECT id,name,original_name,file_type,file_size,folder_id,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i'),DATE_FORMAT(update_time,'%Y-%m-%d %H:%i') FROM disk_file WHERE owner_id=? AND delete_time IS NULL AND (name LIKE ? OR original_name LIKE ?)"
	args := []any{u, needle, needle}
	if fileType != "" {
		fileSQL += " AND file_type=?"
		args = append(args, fileType)
	}
	fileSQL += " ORDER BY update_time DESC LIMIT 50"
	rows, err = s.db.QueryContext(c, fileSQL, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	for rows.Next() {
		var item SearchResult
		var size int64
		var folderID *int64
		if err = rows.Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &size, &folderID, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, err
		}
		item.Type = "file"
		item.FileSize = diskSizeDisplay(size)
		if folderID == nil {
			item.FolderPath = "根目录"
		} else {
			item.FolderPath, err = s.folderPath(c, u, *folderID, "")
			if err != nil {
				return nil, err
			}
		}
		results = append(results, item)
	}
	return results, rows.Err()
}
func (s MySQLStore) folderPath(c context.Context, u, id int64, suffix string) (string, error) {
	parts := []string{}
	current := id
	seen := map[int64]bool{}
	for current > 0 && !seen[current] {
		seen[current] = true
		var name string
		var parent sql.NullInt64
		err := s.db.QueryRowContext(c, "SELECT name,parent_id FROM disk_folder WHERE id=? AND owner_id=?", current, u).Scan(&name, &parent)
		if err != nil {
			return "", err
		}
		parts = append([]string{name}, parts...)
		if !parent.Valid {
			break
		}
		current = parent.Int64
	}
	path := strings.Join(parts, "/")
	if suffix != "" {
		if path != "" {
			path += "/"
		}
		path += suffix
	}
	return path, nil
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
func (s MySQLStore) PreviewFile(c context.Context, u, id int64) (File, error) {
	var item File
	err := s.db.QueryRowContext(c, `SELECT id,name,original_name,file_type,file_size,file_path,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_file WHERE id=? AND owner_id=? AND delete_time IS NULL`, id, u).
		Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &item.FileSize, &item.FilePath, &item.UpdatedAt)
	if err != nil {
		return File{}, err
	}
	if _, err = s.db.ExecContext(c, `UPDATE disk_file SET view_count=view_count+1,preview_count=preview_count+1,last_preview_time=NOW(6),update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL`, id, u); err != nil {
		return File{}, err
	}
	return item, nil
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
func (s MySQLStore) RenameFile(c context.Context, u, id int64, name string) (File, error) {
	var old string
	if err := s.db.QueryRowContext(c, "SELECT name FROM disk_file WHERE id=? AND owner_id=? AND delete_time IS NULL", id, u).Scan(&old); err != nil {
		return File{}, err
	}
	if filepath.Ext(name) == "" && filepath.Ext(old) != "" {
		name += filepath.Ext(old)
	}
	if err := diskAffected(s.db.ExecContext(c, "UPDATE disk_file SET name=?,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", name, id, u)); err != nil {
		return File{}, err
	}
	return File{ID: id, Name: name}, nil
}
func (s MySQLStore) RenameFolder(c context.Context, u, id int64, name string) (Folder, error) {
	var parent sql.NullInt64
	if err := s.db.QueryRowContext(c, "SELECT parent_id FROM disk_folder WHERE id=? AND owner_id=? AND delete_time IS NULL", id, u).Scan(&parent); err != nil {
		return Folder{}, err
	}
	var duplicate int
	if err := s.db.QueryRowContext(c, "SELECT COUNT(*) FROM disk_folder WHERE owner_id=? AND name=? AND delete_time IS NULL AND id<>? AND (parent_id <=> ?)", u, name, id, nullableInt64(parent)).Scan(&duplicate); err != nil {
		return Folder{}, err
	}
	if duplicate > 0 {
		return Folder{}, ErrConflict
	}
	if err := diskAffected(s.db.ExecContext(c, "UPDATE disk_folder SET name=?,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", name, id, u)); err != nil {
		return Folder{}, err
	}
	var p *int64
	if parent.Valid {
		p = &parent.Int64
	}
	return Folder{ID: id, Name: name, ParentID: p}, nil
}
func (s MySQLStore) RestoreFile(c context.Context, u, id int64) error {
	return diskAffected(s.db.ExecContext(c, "UPDATE disk_file SET delete_time=NULL,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NOT NULL", id, u))
}
func (s MySQLStore) RestoreFolder(c context.Context, u, id int64) error {
	tx, err := s.db.BeginTx(c, nil)
	if err != nil {
		return err
	}
	if err = restoreFolderTree(c, tx, u, id, map[int64]bool{}); err != nil {
		_ = tx.Rollback()
		return err
	}
	return tx.Commit()
}
func restoreFolderTree(c context.Context, tx *sql.Tx, u, id int64, seen map[int64]bool) error {
	if seen[id] {
		return nil
	}
	seen[id] = true
	result, err := tx.ExecContext(c, "UPDATE disk_folder SET delete_time=NULL,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NOT NULL", id, u)
	if err != nil {
		return err
	}
	if n, err := result.RowsAffected(); err != nil {
		return err
	} else if n == 0 {
		return ErrNotFound
	}
	if _, err = tx.ExecContext(c, "UPDATE disk_file SET delete_time=NULL,update_time=NOW(6) WHERE folder_id=? AND owner_id=? AND delete_time IS NOT NULL", id, u); err != nil {
		return err
	}
	rows, err := tx.QueryContext(c, "SELECT id FROM disk_folder WHERE parent_id=? AND owner_id=? AND delete_time IS NOT NULL", id, u)
	if err != nil {
		return err
	}
	children := []int64{}
	for rows.Next() {
		var child int64
		if err = rows.Scan(&child); err != nil {
			rows.Close()
			return err
		}
		children = append(children, child)
	}
	if err = rows.Err(); err != nil {
		rows.Close()
		return err
	}
	rows.Close()
	for _, child := range children {
		if err = restoreFolderTree(c, tx, u, child, seen); err != nil {
			return err
		}
	}
	return nil
}
func (s MySQLStore) ToggleStar(c context.Context, u, id int64) (bool, error) {
	var starred bool
	if err := s.db.QueryRowContext(c, "SELECT is_starred FROM disk_file WHERE id=? AND owner_id=? AND delete_time IS NULL", id, u).Scan(&starred); err != nil {
		return false, err
	}
	starred = !starred
	if err := diskAffected(s.db.ExecContext(c, "UPDATE disk_file SET is_starred=?,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL", starred, id, u)); err != nil {
		return false, err
	}
	return starred, nil
}
func (s MySQLStore) ClearRecycle(c context.Context, u int64) (RecycleCounts, error) {
	tx, err := s.db.BeginTx(c, nil)
	if err != nil {
		return RecycleCounts{}, err
	}
	var counts RecycleCounts
	if err = tx.QueryRowContext(c, "SELECT COUNT(*) FROM disk_file WHERE owner_id=? AND delete_time IS NOT NULL", u).Scan(&counts.Files); err != nil {
		_ = tx.Rollback()
		return counts, err
	}
	if err = tx.QueryRowContext(c, "SELECT COUNT(*) FROM disk_folder WHERE owner_id=? AND delete_time IS NOT NULL", u).Scan(&counts.Folders); err != nil {
		_ = tx.Rollback()
		return counts, err
	}
	if _, err = tx.ExecContext(c, "DELETE FROM disk_file WHERE owner_id=? AND delete_time IS NOT NULL", u); err != nil {
		_ = tx.Rollback()
		return counts, err
	}
	if _, err = tx.ExecContext(c, "DELETE FROM disk_folder WHERE owner_id=? AND delete_time IS NOT NULL", u); err != nil {
		_ = tx.Rollback()
		return counts, err
	}
	if err = tx.Commit(); err != nil {
		return counts, err
	}
	return counts, nil
}
func nullableInt64(v sql.NullInt64) any {
	if v.Valid {
		return v.Int64
	}
	return nil
}
func diskSizeDisplay(size int64) string {
	value := float64(size)
	for _, unit := range []string{"B", "KB", "MB", "GB", "TB"} {
		if value < 1024 {
			return strings.TrimRight(strings.TrimRight(fmt.Sprintf("%.1f %s", value, unit), "0"), ".")
		}
		value /= 1024
	}
	return strings.TrimRight(strings.TrimRight(fmt.Sprintf("%.1f PB", value), "0"), ".")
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
