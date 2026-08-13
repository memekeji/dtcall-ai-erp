package contractcore

import (
	"context"
	"database/sql"
	"fmt"
	"strings"
)

type basicDataTable struct {
	table, nameColumn          string
	category, supplier, parent bool
}

var contractBasicTables = map[string]basicDataTable{
	"contract_category": {"basedata_contract_category", "name", false, false, true},
	"product_category":  {"basedata_product_category", "name", false, false, true},
	"service_category":  {"basedata_service_category", "name", false, false, true},
	"purchase_category": {"basedata_purchase_category", "name", false, false, true},
	"product":           {"contract_product", "name", true, false, false},
	"services":          {"contract_services", "title", false, false, false},
	"purchase_item":     {"basedata_purchase_item", "name", true, true, false},
}

func basicTable(kind string) (basicDataTable, error) {
	table, ok := contractBasicTables[kind]
	if !ok {
		return basicDataTable{}, fmt.Errorf("unsupported basic data kind")
	}
	return table, nil
}

func (s MySQLStore) ListBasicData(ctx context.Context, kind, search string) ([]BasicData, int, error) {
	table, err := basicTable(kind)
	if err != nil {
		return nil, 0, err
	}
	where, args := " WHERE 1=1", []any{}
	if kind == "product" || kind == "services" {
		where += " AND delete_time IS NULL"
	}
	if search != "" {
		where += " AND (" + table.nameColumn + " LIKE ? OR code LIKE ?)"
		term := "%" + search + "%"
		args = append(args, term, term)
	}
	var count int
	if err = s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM "+table.table+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	query := basicListQuery(kind, table) + where + " ORDER BY " + basicDataOrder(kind, table.nameColumn)
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []BasicData{}
	for rows.Next() {
		var item BasicData
		if err = scanBasicData(rows, kind, &item); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) ChildrenBasicData(ctx context.Context, kind string, parentID int64) ([]BasicData, error) {
	table, err := basicTable(kind)
	if err != nil {
		return nil, err
	}
	if !table.parent {
		return []BasicData{}, nil
	}
	rows, err := s.db.QueryContext(ctx, basicListQuery(kind, table)+" WHERE parent_id=? AND is_active=1 ORDER BY "+basicDataOrder(kind, table.nameColumn), parentID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []BasicData{}
	for rows.Next() {
		var item BasicData
		if err = scanBasicData(rows, kind, &item); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func basicListQuery(kind string, table basicDataTable) string {
	if kind == "product" {
		return "SELECT id,name,code,'',0,COALESCE(cate_id,0),0,'','',specs,unit,CAST(price AS CHAR),0,remark,'','',0,1,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM contract_product"
	}
	if kind == "services" {
		return "SELECT id,title,code,title,0,0,0,'','', '',unit,CAST(price AS CHAR),0,remark,'','',0,1,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i:%s') FROM contract_services"
	}
	if kind == "purchase_item" {
		return "SELECT i.id,i.name,i.code,'',0,COALESCE(i.category_id,0),COALESCE(i.supplier_id,0),COALESCE(c.name,''),COALESCE(s.name,''),i.specification,i.unit,COALESCE(CAST(i.reference_price AS CHAR),''),0,i.description,'','',0,i.is_active,DATE_FORMAT(i.created_at,'%Y-%m-%d %H:%i:%s') FROM basedata_purchase_item i LEFT JOIN basedata_purchase_category c ON c.id=i.category_id LEFT JOIN basedata_supplier s ON s.id=i.supplier_id"
	}
	return "SELECT id,name,code,'',COALESCE(parent_id,0),0,0,'','', '', '', '',0,description,'',COALESCE(template_path,''),sort_order,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s') FROM " + table.table
}
func basicDataOrder(kind, nameColumn string) string {
	if kind == "product" || kind == "services" || kind == "purchase_item" {
		return nameColumn + ",id"
	}
	return "sort_order," + nameColumn + ",id"
}
func scanBasicData(rows *sql.Rows, kind string, item *BasicData) error {
	return rows.Scan(&item.ID, &item.Name, &item.Code, &item.Title, &item.ParentID, &item.CategoryID, &item.SupplierID, &item.Category, &item.Supplier, &item.Specification, &item.Unit, &item.Price, &item.Duration, &item.Description, &item.Requirements, &item.TemplatePath, &item.SortOrder, &item.Active, &item.CreatedAt)
}
func (s MySQLStore) CreateBasicData(ctx context.Context, kind string, input BasicDataInput) (BasicData, error) {
	table, err := basicTable(kind)
	if err != nil {
		return BasicData{}, err
	}
	query, args := basicInsert(kind, table, input)
	result, err := s.db.ExecContext(ctx, query, args...)
	if err != nil {
		return BasicData{}, err
	}
	id, err := result.LastInsertId()
	return BasicData{ID: id, Name: input.Name, Title: input.Title, Code: input.Code}, err
}
func (s MySQLStore) UpdateBasicData(ctx context.Context, kind string, id int64, input BasicDataInput) error {
	table, err := basicTable(kind)
	if err != nil {
		return err
	}
	query, args := basicUpdate(kind, table, input)
	args = append(args, id)
	return affected(s.db.ExecContext(ctx, query, args...))
}
func (s MySQLStore) DeleteBasicData(ctx context.Context, kind string, id int64) error {
	table, err := basicTable(kind)
	if err != nil {
		return err
	}
	query := "DELETE FROM " + table.table + " WHERE id=?"
	if kind == "product" || kind == "services" {
		query = "UPDATE " + table.table + " SET delete_time=NOW(6) WHERE id=? AND delete_time IS NULL"
	}
	return affected(s.db.ExecContext(ctx, query, id))
}
func basicInsert(kind string, table basicDataTable, in BasicDataInput) (string, []any) {
	if kind == "product" {
		return "INSERT INTO contract_product(name,code,cate_id,specs,unit,price,remark,create_time,update_time) VALUES(?,?,NULLIF(?,0),?,?,?,?,NOW(6),NOW(6))", []any{in.Name, in.Code, in.CategoryID, in.Specification, in.Unit, in.Price, in.Description}
	}
	if kind == "services" {
		return "INSERT INTO contract_services(title,code,unit,price,remark,create_time,update_time) VALUES(?,?,?,?,?,NOW(6),NOW(6))", []any{in.Title, in.Code, in.Unit, in.Price, in.Description}
	}
	if kind == "purchase_item" {
		return "INSERT INTO basedata_purchase_item(name,code,category_id,specification,unit,reference_price,supplier_id,description,is_active,created_at) VALUES(?,?,?,?,?,?,NULLIF(?,0),?,?,NOW(6))", []any{in.Name, in.Code, in.CategoryID, in.Specification, in.Unit, nullString(in.Price), in.SupplierID, in.Description, in.Active}
	}
	return "INSERT INTO " + table.table + "(name,code,parent_id,description,template_path,sort_order,is_active,created_at) VALUES(?,?,NULLIF(?,0),?,?,?, ?,NOW(6))", []any{in.Name, in.Code, in.ParentID, in.Description, in.TemplatePath, in.SortOrder, in.Active}
}
func basicUpdate(kind string, table basicDataTable, in BasicDataInput) (string, []any) {
	if kind == "product" {
		return "UPDATE contract_product SET name=?,code=?,cate_id=NULLIF(?,0),specs=?,unit=?,price=?,remark=?,update_time=NOW(6) WHERE id=? AND delete_time IS NULL", []any{in.Name, in.Code, in.CategoryID, in.Specification, in.Unit, in.Price, in.Description}
	}
	if kind == "services" {
		return "UPDATE contract_services SET title=?,code=?,unit=?,price=?,remark=?,update_time=NOW(6) WHERE id=? AND delete_time IS NULL", []any{in.Title, in.Code, in.Unit, in.Price, in.Description}
	}
	if kind == "purchase_item" {
		return "UPDATE basedata_purchase_item SET name=?,code=?,category_id=?,specification=?,unit=?,reference_price=?,supplier_id=NULLIF(?,0),description=?,is_active=? WHERE id=?", []any{in.Name, in.Code, in.CategoryID, in.Specification, in.Unit, nullString(in.Price), in.SupplierID, in.Description, in.Active}
	}
	return "UPDATE " + table.table + " SET name=?,code=?,parent_id=NULLIF(?,0),description=?,template_path=?,sort_order=?,is_active=? WHERE id=?", []any{in.Name, in.Code, in.ParentID, in.Description, in.TemplatePath, in.SortOrder, in.Active}
}
func nullString(value string) any {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	return value
}

var _ BasicDataStore = MySQLStore{}
