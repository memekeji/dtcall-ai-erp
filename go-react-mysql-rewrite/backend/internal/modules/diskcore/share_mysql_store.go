package diskcore

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"strings"
	"time"
)

type folderAccess struct {
	parentID *int64
	ownerID  int64
	public   bool
	direct   bool
	level    int
}

type shareRecord struct {
	Share
	password string
	expired  bool
	visitors string
}

func (s MySQLStore) ListShared(ctx context.Context, userID int64, parentID *int64) (Listing, error) {
	access, err := s.sharedFolderAccess(ctx, userID)
	if err != nil {
		return Listing{}, err
	}
	items := Listing{Folders: []Folder{}, Files: []File{}}
	rows, err := s.db.QueryContext(ctx, `SELECT f.id,f.name,f.parent_id,DATE_FORMAT(f.update_time,'%Y-%m-%d %H:%i:%s') FROM disk_folder f WHERE f.delete_time IS NULL ORDER BY f.name`)
	if err != nil {
		return items, err
	}
	for rows.Next() {
		var item Folder
		if err = rows.Scan(&item.ID, &item.Name, &item.ParentID, &item.UpdatedAt); err != nil {
			rows.Close()
			return items, err
		}
		meta := access[item.ID]
		if meta.ownerID != userID && diskSameID(item.ParentID, parentID) && diskFolderLevel(item.ID, access, map[int64]bool{}) > 0 {
			items.Folders = append(items.Folders, item)
		}
	}
	if err = rows.Err(); err != nil {
		rows.Close()
		return items, err
	}
	rows.Close()
	deptID, err := s.userDepartment(ctx, userID)
	if err != nil {
		return items, err
	}
	rows, err = s.db.QueryContext(ctx, `SELECT f.id,f.name,f.original_name,f.file_type,f.file_size,f.folder_id,DATE_FORMAT(f.update_time,'%Y-%m-%d %H:%i:%s'),COALESCE(NULLIF(a.name,''),a.username,''),f.owner_id,f.is_public,
		EXISTS(SELECT 1 FROM disk_file_shared_user su WHERE su.file_id=f.id AND su.user_id=?),
		EXISTS(SELECT 1 FROM disk_file_shared_department sd WHERE sd.file_id=f.id AND sd.department_id=?)
		FROM disk_file f LEFT JOIN mimu_admin a ON a.id=f.owner_id WHERE f.delete_time IS NULL ORDER BY f.update_time DESC`, userID, nullableID(deptID))
	if err != nil {
		return items, err
	}
	defer rows.Close()
	for rows.Next() {
		var item File
		var ownerID int64
		var public, directUser, directDept bool
		if err = rows.Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &item.FileSize, &item.FolderID, &item.UpdatedAt, &item.Owner, &ownerID, &public, &directUser, &directDept); err != nil {
			return items, err
		}
		if ownerID == userID || !diskSameID(item.FolderID, parentID) {
			continue
		}
		if public || directUser || directDept || (item.FolderID != nil && diskFolderLevel(*item.FolderID, access, map[int64]bool{}) > 0) {
			items.Files = append(items.Files, item)
		}
	}
	return items, rows.Err()
}

func (s MySQLStore) sharedFolderAccess(ctx context.Context, userID int64) (map[int64]folderAccess, error) {
	deptID, err := s.userDepartment(ctx, userID)
	if err != nil {
		return nil, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT f.id,f.parent_id,f.owner_id,f.is_public,f.permission_level,
		EXISTS(SELECT 1 FROM disk_folder_shared_user su WHERE su.folder_id=f.id AND su.user_id=?),
		EXISTS(SELECT 1 FROM disk_folder_shared_department sd WHERE sd.folder_id=f.id AND sd.department_id=?)
		FROM disk_folder f WHERE f.delete_time IS NULL`, userID, nullableID(deptID))
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := map[int64]folderAccess{}
	for rows.Next() {
		var id, ownerID int64
		var parent sql.NullInt64
		var public, directUser, directDept bool
		var level int
		if err = rows.Scan(&id, &parent, &ownerID, &public, &level, &directUser, &directDept); err != nil {
			return nil, err
		}
		var parentID *int64
		if parent.Valid {
			parentID = &parent.Int64
		}
		items[id] = folderAccess{parentID: parentID, ownerID: ownerID, public: public, direct: directUser || directDept, level: diskPermissionLevel(level)}
	}
	return items, rows.Err()
}

func diskFolderLevel(id int64, items map[int64]folderAccess, seen map[int64]bool) int {
	if seen[id] {
		return 0
	}
	seen[id] = true
	item, ok := items[id]
	if !ok {
		return 0
	}
	if item.public || item.direct {
		return item.level
	}
	if item.parentID != nil {
		return diskFolderLevel(*item.parentID, items, seen)
	}
	return 0
}

func (s MySQLStore) CreateShare(ctx context.Context, userID int64, input ShareInput) (Share, error) {
	if !diskItemType(input.ShareType) || input.ItemID < 1 {
		return Share{}, ErrNotFound
	}
	if err := s.ensureOwner(ctx, userID, input.ShareType, input.ItemID); err != nil {
		return Share{}, err
	}
	if input.ID != nil {
		old, err := s.getShare(ctx, "", *input.ID, userID)
		if err != nil || old.ShareType != input.ShareType || (input.ShareType == "file" && (old.FileID == nil || *old.FileID != input.ItemID)) || (input.ShareType == "folder" && (old.FolderID == nil || *old.FolderID != input.ItemID)) {
			return Share{}, ErrNotFound
		}
		expire := shareExpiry(input.ExpireDays)
		if input.KeepExpireTime {
			expire = old.ExpireTime
		}
		password := shareHash(input.Password)
		if input.KeepPassword {
			password = old.password
		}
		_, err = s.db.ExecContext(ctx, `UPDATE disk_share SET password=?,expire_time=?,permission_type=?,allow_download=?,allow_preview=?,allow_copy=?,allow_screenshot=?,access_limit=?,download_limit=?,is_active=?,update_time=NOW(6) WHERE id=? AND creator_id=?`, password, nullableShareExpiry(expire), input.PermissionType, input.AllowDownload, input.AllowPreview, input.AllowCopy, input.AllowScreenshot, input.AccessLimit, input.DownloadLimit, input.IsActive, *input.ID, userID)
		if err != nil {
			return Share{}, err
		}
		return s.GetExternalShare(ctx, old.ShareCode)
	}
	code, err := s.nextShareCode(ctx)
	if err != nil {
		return Share{}, err
	}
	expire := shareExpiry(input.ExpireDays)
	var fileID, folderID any
	if input.ShareType == "file" {
		fileID = input.ItemID
	} else {
		folderID = input.ItemID
	}
	result, err := s.db.ExecContext(ctx, `INSERT INTO disk_share(share_type,file_id,folder_id,share_code,password,creator_id,expire_time,permission_type,allow_download,allow_preview,allow_copy,allow_screenshot,access_limit,download_limit,is_active,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))`, input.ShareType, fileID, folderID, code, shareHash(input.Password), userID, nullableShareExpiry(expire), input.PermissionType, input.AllowDownload, input.AllowPreview, input.AllowCopy, input.AllowScreenshot, input.AccessLimit, input.DownloadLimit, input.IsActive)
	if err != nil {
		return Share{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Share{}, err
	}
	created, err := s.getShare(ctx, "", id, userID)
	if err != nil {
		return Share{}, err
	}
	created.password = ""
	return created.Share, nil
}

func (s MySQLStore) ListItemShares(ctx context.Context, userID int64, itemType string, itemID int64) ([]Share, error) {
	if !diskItemType(itemType) || itemID < 1 {
		return nil, ErrNotFound
	}
	if err := s.ensureOwner(ctx, userID, itemType, itemID); err != nil {
		return nil, err
	}
	query := `SELECT s.id,s.share_type,s.file_id,s.folder_id,s.share_code,s.password,COALESCE(DATE_FORMAT(s.expire_time,'%Y-%m-%d %H:%i:%s'),''),s.permission_type,s.allow_download,s.allow_preview,s.allow_copy,s.allow_screenshot,s.access_limit,s.access_count,s.download_limit,s.download_count,s.is_active,COALESCE(f.name,fo.name,'') FROM disk_share s LEFT JOIN disk_file f ON f.id=s.file_id LEFT JOIN disk_folder fo ON fo.id=s.folder_id WHERE s.creator_id=? AND s.share_type=? AND s.` + diskItemIDColumn(itemType) + `=? ORDER BY s.is_active DESC,s.create_time DESC`
	rows, err := s.db.QueryContext(ctx, query, userID, itemType, itemID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	shares := []Share{}
	for rows.Next() {
		var record shareRecord
		var fileID, folderID sql.NullInt64
		if err := rows.Scan(&record.ID, &record.ShareType, &fileID, &folderID, &record.ShareCode, &record.password, &record.ExpireTime, &record.PermissionType, &record.AllowDownload, &record.AllowPreview, &record.AllowCopy, &record.AllowScreenshot, &record.AccessLimit, &record.AccessCount, &record.DownloadLimit, &record.DownloadCount, &record.IsActive, &record.ItemName); err != nil {
			return nil, err
		}
		if fileID.Valid {
			record.FileID = &fileID.Int64
		}
		if folderID.Valid {
			record.FolderID = &folderID.Int64
		}
		record.NeedPassword = record.password != ""
		shares = append(shares, record.Share)
	}
	return shares, rows.Err()
}

func (s MySQLStore) ManageShare(ctx context.Context, userID, shareID int64, action string) error {
	if action == "delete" {
		return diskAffected(s.db.ExecContext(ctx, `DELETE FROM disk_share WHERE id=? AND creator_id=?`, shareID, userID))
	}
	active := action == "enable"
	return diskAffected(s.db.ExecContext(ctx, `UPDATE disk_share SET is_active=?,update_time=NOW(6) WHERE id=? AND creator_id=?`, active, shareID, userID))
}

func (s MySQLStore) GetExternalShare(ctx context.Context, code string) (Share, error) {
	record, err := s.getShare(ctx, code, 0, 0)
	if err != nil {
		return Share{}, err
	}
	if !record.IsActive || record.expired {
		return Share{}, ErrNotFound
	}
	record.NeedPassword = record.password != ""
	record.password = ""
	return record.Share, nil
}

func (s MySQLStore) getShare(ctx context.Context, code string, id, creatorID int64) (shareRecord, error) {
	query, args := `SELECT s.id,s.share_type,s.file_id,s.folder_id,s.share_code,s.password,COALESCE(DATE_FORMAT(s.expire_time,'%Y-%m-%d %H:%i:%s'),''),s.permission_type,s.allow_download,s.allow_preview,s.allow_copy,s.allow_screenshot,s.access_limit,s.access_count,s.download_limit,s.download_count,s.is_active,COALESCE(f.name,fo.name,''),IF(s.expire_time IS NOT NULL AND s.expire_time<NOW(6),1,0),s.visitor_ips FROM disk_share s LEFT JOIN disk_file f ON f.id=s.file_id LEFT JOIN disk_folder fo ON fo.id=s.folder_id WHERE `, []any{}
	if code != "" {
		query += "s.share_code=?"
		args = append(args, code)
	} else {
		query += "s.id=? AND s.creator_id=?"
		args = append(args, id, creatorID)
	}
	var result shareRecord
	var fileID, folderID sql.NullInt64
	if err := s.db.QueryRowContext(ctx, query, args...).Scan(&result.ID, &result.ShareType, &fileID, &folderID, &result.ShareCode, &result.password, &result.ExpireTime, &result.PermissionType, &result.AllowDownload, &result.AllowPreview, &result.AllowCopy, &result.AllowScreenshot, &result.AccessLimit, &result.AccessCount, &result.DownloadLimit, &result.DownloadCount, &result.IsActive, &result.ItemName, &result.expired, &result.visitors); err != nil {
		return shareRecord{}, err
	}
	if fileID.Valid {
		result.FileID = &fileID.Int64
	}
	if folderID.Valid {
		result.FolderID = &folderID.Int64
	}
	result.NeedPassword = result.password != ""
	return result, nil
}

func (s MySQLStore) AuthorizeExternalShare(ctx context.Context, code, password, ip, intent string) (Share, error) {
	record, err := s.getShare(ctx, code, 0, 0)
	if err != nil || !record.IsActive || record.expired {
		return Share{}, ErrNotFound
	}
	if record.password != "" && shareCredentialHash(password) != record.password {
		return Share{}, ErrSharePassword
	}
	if intent == "download" && (!record.AllowDownload || (record.DownloadLimit > 0 && record.DownloadCount >= record.DownloadLimit)) {
		return Share{}, ErrNotFound
	}
	if intent == "preview" && !record.AllowPreview {
		return Share{}, ErrNotFound
	}
	if intent == "view" || intent == "download" || intent == "preview" {
		if err = s.recordShareAccess(ctx, record, ip); err != nil {
			return Share{}, err
		}
	}
	record.password = ""
	return record.Share, nil
}

func (s MySQLStore) ListShareFolder(ctx context.Context, share Share, folderID *int64) (Listing, error) {
	if share.ShareType != "folder" || share.FolderID == nil {
		return Listing{}, ErrNotFound
	}
	target := *share.FolderID
	if folderID != nil {
		target = *folderID
		if !s.folderWithinShare(ctx, target, *share.FolderID) {
			return Listing{}, ErrNotFound
		}
	}
	items := Listing{Folders: []Folder{}, Files: []File{}}
	rows, err := s.db.QueryContext(ctx, `SELECT id,name,parent_id,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_folder WHERE parent_id=? AND delete_time IS NULL ORDER BY name`, target)
	if err != nil {
		return items, err
	}
	for rows.Next() {
		var item Folder
		if err = rows.Scan(&item.ID, &item.Name, &item.ParentID, &item.UpdatedAt); err != nil {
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
	rows, err = s.db.QueryContext(ctx, `SELECT id,name,original_name,file_type,file_size,folder_id,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_file WHERE folder_id=? AND delete_time IS NULL ORDER BY update_time DESC`, target)
	if err != nil {
		return items, err
	}
	defer rows.Close()
	for rows.Next() {
		var item File
		if err = rows.Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &item.FileSize, &item.FolderID, &item.UpdatedAt); err != nil {
			return items, err
		}
		items.Files = append(items.Files, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) DownloadShareFile(ctx context.Context, share Share, fileID int64, preview bool) (File, error) {
	if share.ShareType == "file" && (share.FileID == nil || *share.FileID != fileID) {
		return File{}, ErrNotFound
	}
	var item File
	if err := s.db.QueryRowContext(ctx, `SELECT id,name,original_name,file_type,file_size,folder_id,file_path,DATE_FORMAT(update_time,'%Y-%m-%d %H:%i:%s') FROM disk_file WHERE id=? AND delete_time IS NULL`, fileID).Scan(&item.ID, &item.Name, &item.OriginalName, &item.FileType, &item.FileSize, &item.FolderID, &item.FilePath, &item.UpdatedAt); err != nil {
		return File{}, err
	}
	if share.ShareType == "folder" && (share.FolderID == nil || item.FolderID == nil || !s.folderWithinShare(ctx, *item.FolderID, *share.FolderID)) {
		return File{}, ErrNotFound
	}
	return item, nil
}

func (s MySQLStore) RecordShareDownload(ctx context.Context, share Share, fileID int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, `UPDATE disk_share SET download_count=download_count+1,update_time=NOW(6) WHERE id=? AND is_active=1 AND (expire_time IS NULL OR expire_time>=NOW(6)) AND (download_limit=0 OR download_count<download_limit)`, share.ID)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if affected != 1 {
		return ErrNotFound
	}
	if _, err = tx.ExecContext(ctx, `UPDATE disk_file SET download_count=download_count+1,update_time=NOW(6) WHERE id=? AND delete_time IS NULL`, fileID); err != nil {
		return err
	}
	return tx.Commit()
}

func (s MySQLStore) recordShareAccess(ctx context.Context, record shareRecord, ip string) error {
	if ip == "" {
		result, err := s.db.ExecContext(ctx, `UPDATE disk_share SET access_count=access_count+1,update_time=NOW(6) WHERE id=? AND is_active=1 AND (expire_time IS NULL OR expire_time>=NOW(6)) AND (access_limit=0 OR access_count<access_limit)`, record.ID)
		if err != nil {
			return err
		}
		affected, err := result.RowsAffected()
		if err != nil {
			return err
		}
		if affected != 1 {
			return ErrNotFound
		}
		return nil
	}
	if diskVisitorKnown(record.visitors, ip) {
		return nil
	}
	result, err := s.db.ExecContext(ctx, `UPDATE disk_share SET visitor_ips=TRIM(BOTH ',' FROM CONCAT_WS(',',visitor_ips,?)),access_count=access_count+1,update_time=NOW(6) WHERE id=? AND is_active=1 AND (expire_time IS NULL OR expire_time>=NOW(6)) AND FIND_IN_SET(?,visitor_ips)=0 AND (access_limit=0 OR access_count<access_limit)`, ip, record.ID, ip)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if affected == 1 {
		return nil
	}
	// A concurrent request for the same visitor may have recorded it first.
	var visitors string
	var active, expired bool
	err = s.db.QueryRowContext(ctx, `SELECT visitor_ips,is_active,IF(expire_time IS NOT NULL AND expire_time<NOW(6),1,0) FROM disk_share WHERE id=?`, record.ID).Scan(&visitors, &active, &expired)
	if err == nil && active && !expired && diskVisitorKnown(visitors, ip) {
		return nil
	}
	return ErrNotFound
}

func (s MySQLStore) RecordShareAction(ctx context.Context, share Share, action string) (bool, error) {
	column, allowed := "", false
	if action == "copy" {
		column, allowed = "copy_count", share.AllowCopy
	} else if action == "screenshot" {
		column, allowed = "screenshot_count", share.AllowScreenshot
	} else {
		return false, ErrNotFound
	}
	if !allowed {
		column += "_blocked"
	}
	_, err := s.db.ExecContext(ctx, `UPDATE disk_share SET `+column+`=`+column+`+1,update_time=NOW(6) WHERE id=?`, share.ID)
	return allowed, err
}

func (s MySQLStore) SetPublic(ctx context.Context, userID int64, itemType string, itemID int64, public bool) error {
	if err := s.ensureOwner(ctx, userID, itemType, itemID); err != nil {
		return err
	}
	_, err := s.db.ExecContext(ctx, `UPDATE `+diskItemTable(itemType)+` SET is_public=?,update_time=NOW(6) WHERE id=? AND owner_id=? AND delete_time IS NULL`, public, itemID, userID)
	return err
}

func (s MySQLStore) SetUserPermissions(ctx context.Context, userID int64, itemType string, itemID int64, inputs []PermissionInput) error {
	return s.setPermissions(ctx, userID, itemType, itemID, inputs, true)
}
func (s MySQLStore) SetDepartmentPermissions(ctx context.Context, userID int64, itemType string, itemID int64, inputs []PermissionInput) error {
	return s.setPermissions(ctx, userID, itemType, itemID, inputs, false)
}
func (s MySQLStore) setPermissions(ctx context.Context, userID int64, itemType string, itemID int64, inputs []PermissionInput, user bool) error {
	if err := s.ensureOwner(ctx, userID, itemType, itemID); err != nil {
		return err
	}
	link, targetColumn, sourceTable := diskPermissionLink(itemType, user)
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	for _, input := range inputs {
		if input.ID < 1 {
			_ = tx.Rollback()
			return ErrNotFound
		}
		var found bool
		if err = tx.QueryRowContext(ctx, `SELECT EXISTS(SELECT 1 FROM `+sourceTable+` WHERE id=?)`, input.ID).Scan(&found); err != nil || !found {
			_ = tx.Rollback()
			if err != nil {
				return err
			}
			return ErrNotFound
		}
		if _, err = tx.ExecContext(ctx, `INSERT IGNORE INTO `+link+` (`+diskItemIDColumn(itemType)+`,`+targetColumn+`) VALUES(?,?)`, itemID, input.ID); err != nil {
			_ = tx.Rollback()
			return err
		}
		if _, err = tx.ExecContext(ctx, `UPDATE `+diskItemTable(itemType)+` SET permission_level=?,update_time=NOW(6) WHERE id=? AND owner_id=?`, diskPermissionLevel(input.Level), itemID, userID); err != nil {
			_ = tx.Rollback()
			return err
		}
	}
	return tx.Commit()
}

func (s MySQLStore) RemoveUserPermission(ctx context.Context, userID int64, itemType string, itemID, targetID int64) error {
	return s.removePermission(ctx, userID, itemType, itemID, targetID, true)
}
func (s MySQLStore) RemoveDepartmentPermission(ctx context.Context, userID int64, itemType string, itemID, targetID int64) error {
	return s.removePermission(ctx, userID, itemType, itemID, targetID, false)
}
func (s MySQLStore) removePermission(ctx context.Context, userID int64, itemType string, itemID, targetID int64, user bool) error {
	if err := s.ensureOwner(ctx, userID, itemType, itemID); err != nil {
		return err
	}
	link, target, _ := diskPermissionLink(itemType, user)
	return diskAffected(s.db.ExecContext(ctx, `DELETE FROM `+link+` WHERE `+diskItemIDColumn(itemType)+`=? AND `+target+`=?`, itemID, targetID))
}

func (s MySQLStore) ListPermissionUsers(ctx context.Context, userID int64, itemType string, itemID int64) ([]PermissionUser, error) {
	if err := s.ensureOwner(ctx, userID, itemType, itemID); err != nil {
		return nil, err
	}
	permissionLevel, err := s.itemPermissionLevel(ctx, itemType, itemID)
	if err != nil {
		return nil, err
	}
	link, _, _ := diskPermissionLink(itemType, true)
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,a.username,COALESCE(a.name,''),COALESCE(a.did,0),COALESCE(d.name,'无部门') FROM `+link+` x JOIN mimu_admin a ON a.id=x.user_id LEFT JOIN department_department d ON d.id=a.did WHERE x.`+diskItemIDColumn(itemType)+`=? ORDER BY a.id`, itemID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []PermissionUser{}
	for rows.Next() {
		var v PermissionUser
		if err = rows.Scan(&v.ID, &v.Username, &v.Name, &v.DepartmentID, &v.Department); err != nil {
			return nil, err
		}
		v.PermissionLevel = permissionLevel
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) ListDepartmentUsers(ctx context.Context, departmentID int64) ([]PermissionUser, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,a.username,COALESCE(a.name,''),COALESCE(a.did,0),COALESCE(d.name,'无部门') FROM mimu_admin a LEFT JOIN department_department d ON d.id=a.did WHERE a.did=? ORDER BY a.id`, departmentID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []PermissionUser{}
	for rows.Next() {
		var v PermissionUser
		if err = rows.Scan(&v.ID, &v.Username, &v.Name, &v.DepartmentID, &v.Department); err != nil {
			return nil, err
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) ListPermissionDepartments(ctx context.Context, userID int64, itemType string, itemID int64) ([]PermissionDepartment, error) {
	if err := s.ensureOwner(ctx, userID, itemType, itemID); err != nil {
		return nil, err
	}
	permissionLevel, err := s.itemPermissionLevel(ctx, itemType, itemID)
	if err != nil {
		return nil, err
	}
	link, _, _ := diskPermissionLink(itemType, false)
	rows, err := s.db.QueryContext(ctx, `SELECT d.id,d.name FROM `+link+` x JOIN department_department d ON d.id=x.department_id WHERE x.`+diskItemIDColumn(itemType)+`=? ORDER BY d.id`, itemID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []PermissionDepartment{}
	for rows.Next() {
		var v PermissionDepartment
		if err = rows.Scan(&v.ID, &v.Name); err != nil {
			return nil, err
		}
		v.PermissionLevel = permissionLevel
		out = append(out, v)
	}
	return out, rows.Err()
}

func (s MySQLStore) itemPermissionLevel(ctx context.Context, itemType string, itemID int64) (int, error) {
	var level int
	err := s.db.QueryRowContext(ctx, `SELECT permission_level FROM `+diskItemTable(itemType)+` WHERE id=? AND delete_time IS NULL`, itemID).Scan(&level)
	if err != nil {
		return 0, err
	}
	return diskPermissionLevel(level), nil
}

func (s MySQLStore) ensureOwner(ctx context.Context, userID int64, itemType string, itemID int64) error {
	if !diskItemType(itemType) {
		return ErrNotFound
	}
	var found bool
	err := s.db.QueryRowContext(ctx, `SELECT EXISTS(SELECT 1 FROM `+diskItemTable(itemType)+` WHERE id=? AND owner_id=? AND delete_time IS NULL)`, itemID, userID).Scan(&found)
	if err != nil {
		return err
	}
	if !found {
		return ErrNotFound
	}
	return nil
}
func (s MySQLStore) userDepartment(ctx context.Context, userID int64) (*int64, error) {
	var id sql.NullInt64
	err := s.db.QueryRowContext(ctx, `SELECT did FROM mimu_admin WHERE id=?`, userID).Scan(&id)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	if !id.Valid || id.Int64 < 1 {
		return nil, nil
	}
	return &id.Int64, nil
}
func (s MySQLStore) folderWithinShare(ctx context.Context, folderID, rootID int64) bool {
	current := folderID
	seen := map[int64]bool{}
	for current > 0 && !seen[current] {
		if current == rootID {
			return true
		}
		seen[current] = true
		var parent sql.NullInt64
		if s.db.QueryRowContext(ctx, `SELECT parent_id FROM disk_folder WHERE id=? AND delete_time IS NULL`, current).Scan(&parent) != nil {
			return false
		}
		if !parent.Valid {
			return false
		}
		current = parent.Int64
	}
	return false
}
func (s MySQLStore) nextShareCode(ctx context.Context) (string, error) {
	for i := 0; i < 5; i++ {
		raw := make([]byte, 4)
		if _, err := rand.Read(raw); err != nil {
			return "", err
		}
		code := strings.ToUpper(hex.EncodeToString(raw))
		var found bool
		if err := s.db.QueryRowContext(ctx, `SELECT EXISTS(SELECT 1 FROM disk_share WHERE share_code=?)`, code).Scan(&found); err != nil {
			return "", err
		}
		if !found {
			return code, nil
		}
	}
	return "", ErrConflict
}
func shareHash(v string) string {
	if v == "" {
		return ""
	}
	sum := sha256.Sum256([]byte(v))
	return hex.EncodeToString(sum[:])
}
func shareCredentialHash(v string) string {
	if strings.HasPrefix(v, "sha256:") {
		return strings.TrimPrefix(v, "sha256:")
	}
	return shareHash(v)
}
func shareExpiry(days int) string {
	if days <= 0 {
		return ""
	}
	return time.Now().AddDate(0, 0, days).Format("2006-01-02 15:04:05")
}
func nullableShareExpiry(v string) any {
	if v == "" {
		return nil
	}
	return v
}
func diskVisitorKnown(visitors, ip string) bool {
	if ip == "" {
		return false
	}
	for _, v := range strings.Split(visitors, ",") {
		if strings.TrimSpace(v) == ip {
			return true
		}
	}
	return false
}
func diskSameID(a, b *int64) bool {
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	return *a == *b
}
func nullableID(v *int64) any {
	if v == nil {
		return nil
	}
	return *v
}
func diskItemTable(v string) string {
	if v == "folder" {
		return "disk_folder"
	}
	return "disk_file"
}
func diskItemIDColumn(v string) string {
	if v == "folder" {
		return "folder_id"
	}
	return "file_id"
}
func diskPermissionLink(v string, user bool) (string, string, string) {
	suffix, target, source := "department", "department_id", "department_department"
	if user {
		suffix, target, source = "user", "user_id", "mimu_admin"
	}
	return diskItemTable(v) + "_shared_" + suffix, target, source
}

var _ ShareStore = MySQLStore{}
