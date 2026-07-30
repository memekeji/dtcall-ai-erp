package menu

import (
	"context"
	"database/sql"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Menu, int64, error) {
	where, args := where(f)
	var total int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM system_menu m"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	rows, err := s.db.QueryContext(ctx, `SELECT m.id,COALESCE(m.pid_id,0),m.module_id,m.title,m.src,m.icon,m.sort,m.status,m.create_time,m.update_time FROM system_menu m`+where+` ORDER BY m.sort,m.id LIMIT ? OFFSET ?`, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Menu{}
	for rows.Next() {
		var item Menu
		if err = rows.Scan(&item.ID, &item.ParentID, &item.ModuleID, &item.Title, &item.Src, &item.Icon, &item.Sort, &item.Status, &item.CreatedAt, &item.UpdatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, total, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, id int64) (Menu, error) {
	var item Menu
	err := s.db.QueryRowContext(ctx, `SELECT id,COALESCE(pid_id,0),module_id,title,src,icon,sort,status,create_time,update_time FROM system_menu WHERE id=?`, id).Scan(&item.ID, &item.ParentID, &item.ModuleID, &item.Title, &item.Src, &item.Icon, &item.Sort, &item.Status, &item.CreatedAt, &item.UpdatedAt)
	if err == sql.ErrNoRows {
		return Menu{}, ErrNotFound
	}
	return item, err
}
func (s MySQLStore) Permissions(ctx context.Context, resource string, groupID, userID int64) ([]Permission, error) {
	selectedQuery, selectedArgs := "SELECT permission_id FROM auth_group_permissions WHERE group_id=?", []any{groupID}
	if groupID <= 0 {
		selectedQuery, selectedArgs = "SELECT agp.permission_id FROM auth_group_permissions agp INNER JOIN mimu_admin_groups mag ON mag.group_id=agp.group_id WHERE mag.admin_id=?", []any{userID}
	}
	query := `SELECT p.id,p.name,p.codename,CONCAT(ct.app_label,'.',p.codename),CASE WHEN selected.permission_id IS NULL THEN 0 ELSE 1 END FROM auth_permission p INNER JOIN django_content_type ct ON ct.id=p.content_type_id LEFT JOIN (` + selectedQuery + `) selected ON selected.permission_id=p.id WHERE ct.app_label='user' AND (p.codename=? OR p.codename LIKE ? OR p.codename LIKE ? OR p.codename LIKE ? ) ORDER BY p.id`
	rows, err := s.db.QueryContext(ctx, query, append(selectedArgs, "view_"+resource, "add_"+resource+"%", "change_"+resource+"%", "delete_"+resource+"%")...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Permission{}
	for rows.Next() {
		var item Permission
		var checked int
		if err = rows.Scan(&item.ID, &item.Name, &item.Codename, &item.FullCodename, &checked); err != nil {
			return nil, err
		}
		item.Checked = checked == 1
		items = append(items, item)
	}
	return items, rows.Err()
}
func where(f Filter) (string, []any) {
	terms, args := []string{}, []any{}
	if f.Keyword != "" {
		terms = append(terms, "(m.title LIKE ? OR m.src LIKE ?)")
		args = append(args, "%"+f.Keyword+"%", "%"+f.Keyword+"%")
	}
	if f.Status != nil {
		terms = append(terms, "m.status=?")
		args = append(args, *f.Status)
	}
	if len(terms) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(terms, " AND "), args
}

var _ Store = MySQLStore{}
