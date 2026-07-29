package inventorycategory

import (
	"context"
	"database/sql"
	"errors"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

const categorySelect = "SELECT c.id,c.name,c.code,c.category_type,COALESCE(c.parent_id,0),COALESCE(p.name,''),c.description,c.status,c.sort,DATE_FORMAT(c.create_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(c.update_time,'%Y-%m-%d %H:%i:%s') FROM inventory_category c LEFT JOIN inventory_category p ON p.id=c.parent_id"

func (s MySQLStore) List(ctx context.Context) ([]Category, error) {
	rows, err := s.db.QueryContext(ctx, categorySelect+" ORDER BY c.code")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Category{}
	for rows.Next() {
		item, err := scanCategory(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}

func (s MySQLStore) Get(ctx context.Context, id int64) (Category, error) {
	item, err := scanCategory(s.db.QueryRowContext(ctx, categorySelect+" WHERE c.id=?", id))
	if errors.Is(err, sql.ErrNoRows) {
		return Category{}, ErrNotFound
	}
	return item, err
}

func (s MySQLStore) Create(ctx context.Context, input Input) (Category, error) {
	result, err := s.db.ExecContext(ctx, "INSERT INTO inventory_category (name,code,category_type,parent_id,description,status,sort,create_time,update_time) VALUES (?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.CategoryType, nullableID(input.ParentID), input.Description, input.Status, input.Sort)
	if err != nil {
		return Category{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Category{}, err
	}
	return s.Get(ctx, id)
}

func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	if input.ParentID > 0 && !s.parentExists(ctx, input.ParentID) {
		return ErrNotFound
	}
	result, err := s.db.ExecContext(ctx, "UPDATE inventory_category SET name=?,code=?,category_type=?,parent_id=?,description=?,status=?,sort=?,update_time=NOW(6) WHERE id=?", input.Name, input.Code, input.CategoryType, nullableID(input.ParentID), input.Description, input.Status, input.Sort, id)
	if err != nil {
		return err
	}
	changed, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if changed == 0 {
		return ErrNotFound
	}
	return nil
}

func (s MySQLStore) Delete(ctx context.Context, id int64) error {
	if !s.exists(ctx, "SELECT id FROM inventory_category WHERE id=?", id) {
		return ErrNotFound
	}
	if s.exists(ctx, "SELECT id FROM inventory_category WHERE parent_id=? LIMIT 1", id) {
		return ErrHasChildren
	}
	if s.exists(ctx, "SELECT id FROM inventory_item WHERE category_id=? LIMIT 1", id) {
		return ErrHasItems
	}
	_, err := s.db.ExecContext(ctx, "DELETE FROM inventory_category WHERE id=?", id)
	return err
}

func (s MySQLStore) exists(ctx context.Context, query string, id int64) bool {
	var value int64
	return s.db.QueryRowContext(ctx, query, id).Scan(&value) == nil
}
func (s MySQLStore) parentExists(ctx context.Context, id int64) bool {
	return s.exists(ctx, "SELECT id FROM inventory_category WHERE id=?", id)
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}

type categoryScanner interface{ Scan(...any) error }

func scanCategory(scanner categoryScanner) (Category, error) {
	var item Category
	err := scanner.Scan(&item.ID, &item.Name, &item.Code, &item.CategoryType, &item.ParentID, &item.ParentName, &item.Description, &item.Status, &item.Sort, &item.CreateTime, &item.UpdateTime)
	return item, err
}

var _ Store = MySQLStore{}
