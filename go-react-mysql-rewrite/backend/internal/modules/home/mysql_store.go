package home

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, userID int64) ([]QuickMenu, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT m.id,m.title,m.src,m.icon,p.use_count,p.is_pinned,p.pin_sort,p.last_used_at
		FROM user_menu_preference p
		INNER JOIN system_menu m ON m.id=p.menu_id
		INNER JOIN system_module sm ON sm.id=m.module_id
		WHERE p.user_id=? AND m.status=1 AND sm.is_active=1 AND m.src<>'' AND m.src<>'javascript:;'
		ORDER BY p.is_pinned DESC,p.pin_sort ASC,p.use_count DESC,p.last_used_at DESC,p.updated_at DESC,p.id ASC`, userID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	items := []QuickMenu{}
	for rows.Next() {
		item, err := scanQuickMenu(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) GetMenu(ctx context.Context, menuID int64) (QuickMenu, error) {
	row := s.db.QueryRowContext(ctx, `SELECT m.id,m.title,m.src,m.icon,0,0,0,NULL
		FROM system_menu m INNER JOIN system_module sm ON sm.id=m.module_id
		WHERE m.id=? AND m.status=1 AND sm.is_active=1 AND m.src<>'' AND m.src<>'javascript:;'`, menuID)
	item, err := scanQuickMenu(row)
	if errors.Is(err, sql.ErrNoRows) {
		return QuickMenu{}, ErrNotFound
	}
	return item, err
}

func (s MySQLStore) RecordUsage(ctx context.Context, userID, menuID int64) (QuickMenu, error) {
	_, err := s.db.ExecContext(ctx, `INSERT INTO user_menu_preference (user_id,menu_id,use_count,last_used_at,is_pinned,pin_sort,created_at,updated_at)
		VALUES (?,?,1,NOW(),0,0,NOW(),NOW())
		ON DUPLICATE KEY UPDATE use_count=use_count+1,last_used_at=NOW(),updated_at=NOW()`, userID, menuID)
	if err != nil {
		return QuickMenu{}, err
	}
	return s.preference(ctx, userID, menuID)
}

func (s MySQLStore) SetPinned(ctx context.Context, userID, menuID int64, pinned bool) (QuickMenu, error) {
	_, err := s.db.ExecContext(ctx, `INSERT INTO user_menu_preference (user_id,menu_id,use_count,last_used_at,is_pinned,pin_sort,created_at,updated_at)
		VALUES (?,?,0,NOW(),?,0,NOW(),NOW())
		ON DUPLICATE KEY UPDATE is_pinned=VALUES(is_pinned),last_used_at=COALESCE(last_used_at,NOW()),updated_at=NOW()`, userID, menuID, pinned)
	if err != nil {
		return QuickMenu{}, err
	}
	return s.preference(ctx, userID, menuID)
}

func (s MySQLStore) preference(ctx context.Context, userID, menuID int64) (QuickMenu, error) {
	row := s.db.QueryRowContext(ctx, `SELECT m.id,m.title,m.src,m.icon,p.use_count,p.is_pinned,p.pin_sort,p.last_used_at
		FROM user_menu_preference p INNER JOIN system_menu m ON m.id=p.menu_id
		WHERE p.user_id=? AND p.menu_id=?`, userID, menuID)
	item, err := scanQuickMenu(row)
	if errors.Is(err, sql.ErrNoRows) {
		return QuickMenu{}, ErrNotFound
	}
	return item, err
}

type quickMenuScanner interface{ Scan(...any) error }

func scanQuickMenu(row quickMenuScanner) (QuickMenu, error) {
	var item QuickMenu
	var pinned int
	var lastUsedAt sql.NullTime
	err := row.Scan(&item.ID, &item.Title, &item.Src, &item.Icon, &item.UseCount, &pinned, &item.PinSort, &lastUsedAt)
	item.Pinned = pinned == 1
	if lastUsedAt.Valid {
		item.LastUsedAt = lastUsedAt.Time
	}
	return item, err
}

var _ Store = MySQLStore{}
