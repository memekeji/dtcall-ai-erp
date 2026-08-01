package productionmaterialflow

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"
)

var (
	ErrInvalidStatus           = errors.New("invalid material document status")
	ErrInsufficientStock       = errors.New("insufficient inventory")
	ErrInvalidRequestLink      = errors.New("invalid material request link")
	ErrRequestQuantityExceeded = errors.New("material request available quantity exceeded")
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

type documentConfig struct{ table, itemTable, dateColumn, reasonColumn, prefix, reference string }

func config(kind DocumentType) (documentConfig, error) {
	switch kind {
	case Issue:
		return documentConfig{"production_material_issue", "production_material_issue_item", "issue_date", "", "ISS", "MaterialIssue"}, nil
	case Return:
		return documentConfig{"production_material_return", "production_material_return_item", "return_date", "return_reason", "RET", "MaterialReturn"}, nil
	case Scrap:
		return documentConfig{"production_material_scrap", "production_material_scrap_item", "scrap_date", "scrap_reason", "SCR", "MaterialScrap"}, nil
	default:
		return documentConfig{}, errors.New("invalid material document type")
	}
}

func (s MySQLStore) List(ctx context.Context, kind DocumentType) ([]Document, error) {
	c, err := config(kind)
	if err != nil {
		return nil, err
	}
	reason := "''"
	if c.reasonColumn != "" {
		reason = "d." + c.reasonColumn
	}
	materialIssue := "0"
	materialRequest := "0"
	if kind != Issue {
		materialIssue = "COALESCE(d.material_issue_id,0)"
	} else {
		materialRequest = "COALESCE(d.material_request_id,0)"
	}
	query := fmt.Sprintf("SELECT d.id,d.code,d.production_plan_id,COALESCE(p.name,''),%s,%s,COALESCE(d.warehouse_id,0),COALESCE(w.name,''),DATE_FORMAT(d.%s,'%%Y-%%m-%%d'),d.status,d.total_quantity,d.total_amount,%s,d.description FROM %s d JOIN production_plan p ON p.id=d.production_plan_id LEFT JOIN inventory_warehouse w ON w.id=d.warehouse_id ORDER BY d.create_time DESC,d.id DESC", materialIssue, materialRequest, c.dateColumn, reason, c.table)
	rows, err := s.db.QueryContext(ctx, query)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := []Document{}
	for rows.Next() {
		var x Document
		if err = rows.Scan(&x.ID, &x.Code, &x.ProductionPlanID, &x.ProductionPlanName, &x.MaterialIssueID, &x.MaterialRequestID, &x.WarehouseID, &x.WarehouseName, &x.DocumentDate, &x.Status, &x.TotalQuantity, &x.TotalAmount, &x.Reason, &x.Description); err != nil {
			return nil, err
		}
		x.DocumentType = kind
		x.StatusDisplay = statusDisplay(x.Status, kind)
		result = append(result, x)
	}
	return result, rows.Err()
}

func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	id, err := s.save(ctx, tx, 0, input)
	if err == nil {
		err = tx.Commit()
	}
	return id, err
}
func (s MySQLStore) Update(ctx context.Context, id int64, input Input) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	_, err = s.save(ctx, tx, id, input)
	if err == nil {
		err = tx.Commit()
	}
	return err
}

func (s MySQLStore) save(ctx context.Context, tx *sql.Tx, id int64, input Input) (int64, error) {
	c, err := config(input.DocumentType)
	if err != nil {
		return id, err
	}
	totalQuantity, totalAmount := 0.0, 0.0
	items := make([]Item, len(input.Items))
	for index, line := range input.Items {
		resolved, err := resolveItem(ctx, tx, line)
		if err != nil {
			return id, err
		}
		items[index] = resolved
		totalQuantity += resolved.Quantity
		totalAmount += resolved.Amount
	}
	if input.DocumentType == Issue {
		if err := validateRequestLink(ctx, tx, input.ProductionPlanID, input.MaterialRequestID, items); err != nil {
			return id, err
		}
	}
	code := input.Code
	if code == "" {
		code = c.prefix + time.Now().Format("20060102150405.000")
	}
	date := input.DocumentDate
	if date == "" {
		date = time.Now().Format("2006-01-02")
	}
	if id == 0 {
		var result sql.Result
		if c.reasonColumn == "" {
			result, err = tx.ExecContext(ctx, fmt.Sprintf("INSERT INTO %s(code,material_request_id,production_plan_id,warehouse_id,%s,status,total_quantity,total_amount,description,create_time,update_time) VALUES(?,?,?,?,?,1,?,?,?,NOW(6),NOW(6))", c.table, c.dateColumn), code, nilID(input.MaterialRequestID), input.ProductionPlanID, nilID(input.WarehouseID), date, totalQuantity, totalAmount, input.Description)
		} else {
			result, err = tx.ExecContext(ctx, fmt.Sprintf("INSERT INTO %s(code,material_issue_id,production_plan_id,warehouse_id,%s,status,total_quantity,total_amount,%s,description,create_time,update_time) VALUES(?,?,?,?,?,1,?,?,?,?,NOW(6),NOW(6))", c.table, c.dateColumn, c.reasonColumn), code, nilID(input.MaterialIssueID), input.ProductionPlanID, nilID(input.WarehouseID), date, totalQuantity, totalAmount, input.Reason, input.Description)
		}
		if err != nil {
			return 0, err
		}
		id, err = result.LastInsertId()
		if err != nil {
			return 0, err
		}
	} else {
		var result sql.Result
		if c.reasonColumn == "" {
			result, err = tx.ExecContext(ctx, fmt.Sprintf("UPDATE %s SET code=?,material_request_id=?,production_plan_id=?,warehouse_id=?,%s=?,total_quantity=?,total_amount=?,description=?,update_time=NOW(6) WHERE id=? AND status=1", c.table, c.dateColumn), code, nilID(input.MaterialRequestID), input.ProductionPlanID, nilID(input.WarehouseID), date, totalQuantity, totalAmount, input.Description, id)
		} else {
			result, err = tx.ExecContext(ctx, fmt.Sprintf("UPDATE %s SET code=?,material_issue_id=?,production_plan_id=?,warehouse_id=?,%s=?,total_quantity=?,total_amount=?,%s=?,description=?,update_time=NOW(6) WHERE id=? AND status=1", c.table, c.dateColumn, c.reasonColumn), code, nilID(input.MaterialIssueID), input.ProductionPlanID, nilID(input.WarehouseID), date, totalQuantity, totalAmount, input.Reason, input.Description, id)
		}
		if err != nil {
			return id, err
		}
		if err = changed(result); err != nil {
			return id, err
		}
		if _, err = tx.ExecContext(ctx, "DELETE FROM "+c.itemTable+" WHERE document_id=?", id); err != nil {
			return id, err
		}
	}
	for _, line := range items {
		query, values := fmt.Sprintf("INSERT INTO %s(document_id,item_id,material_name,material_code,specification,unit,quantity,unit_cost,amount,remark) VALUES(?,?,?,?,?,?,?,?,?,?)", c.itemTable), []any{id, line.ItemID, line.ItemName, line.ItemCode, line.Specification, line.Unit, line.Quantity, line.UnitCost, line.Amount, line.Remark}
		if input.DocumentType == Issue {
			query, values = fmt.Sprintf("INSERT INTO %s(document_id,item_id,material_request_item_id,material_name,material_code,specification,unit,quantity,unit_cost,amount,remark) VALUES(?,?,?,?,?,?,?,?,?,?,?)", c.itemTable), []any{id, line.ItemID, nilID(line.MaterialRequestItemID), line.ItemName, line.ItemCode, line.Specification, line.Unit, line.Quantity, line.UnitCost, line.Amount, line.Remark}
		}
		if _, err = tx.ExecContext(ctx, query, values...); err != nil {
			return id, err
		}
	}
	return id, nil
}

func validateRequestLink(ctx context.Context, tx *sql.Tx, planID, requestID int64, items []Item) error {
	if requestID == 0 {
		if anyRequestItemLink(items) {
			return ErrInvalidRequestLink
		}
		return nil
	}
	var requestPlanID int64
	var status int
	if err := tx.QueryRowContext(ctx, "SELECT production_plan_id,status FROM production_material_request WHERE id=? FOR UPDATE", requestID).Scan(&requestPlanID, &status); err != nil {
		return err
	}
	if requestPlanID != planID || status != 2 || !allRequestItemsLinked(items) {
		return ErrInvalidRequestLink
	}
	quantities := map[int64]float64{}
	for _, item := range items {
		quantities[item.MaterialRequestItemID] += item.Quantity
	}
	for requestItemID, quantity := range quantities {
		var linkedRequestID, itemID int64
		var requested, issued float64
		if err := tx.QueryRowContext(ctx, "SELECT material_request_id,item_id,request_quantity,issued_quantity FROM production_material_request_item WHERE id=? FOR UPDATE", requestItemID).Scan(&linkedRequestID, &itemID, &requested, &issued); err != nil {
			return err
		}
		if linkedRequestID != requestID {
			return ErrInvalidRequestLink
		}
		if issued+quantity > requested {
			return ErrRequestQuantityExceeded
		}
		for _, item := range items {
			if item.MaterialRequestItemID == requestItemID && item.ItemID != itemID {
				return ErrInvalidRequestLink
			}
		}
	}
	return nil
}

func resolveItem(ctx context.Context, tx *sql.Tx, line Item) (Item, error) {
	var code, name, unit string
	err := tx.QueryRowContext(ctx, "SELECT code,name,unit FROM inventory_item WHERE id=? AND status=1", line.ItemID).Scan(&code, &name, &unit)
	if err != nil {
		return Item{}, err
	}
	line.ItemCode, line.ItemName = code, name
	if line.Unit == "" {
		line.Unit = unit
	}
	line.Amount = line.Quantity * line.UnitCost
	return line, nil
}

func (s MySQLStore) Transition(ctx context.Context, actor, id int64, kind DocumentType, action string) error {
	c, err := config(kind)
	if err != nil {
		return err
	}
	if action == "review" {
		return transitionHeader(ctx, s.db, c.table, id, 2, 1, actor, "approved_by")
	}
	if action == "cancel" {
		result, err := s.db.ExecContext(ctx, "UPDATE "+c.table+" SET status=4,update_time=NOW(6) WHERE id=? AND status IN (1,2)", id)
		if err != nil {
			return err
		}
		return changed(result)
	}
	if action != "execute" {
		return ErrInvalidStatus
	}
	return s.executeKind(ctx, actor, id, kind)
}
func (s MySQLStore) executeKind(ctx context.Context, actor, id int64, kind DocumentType) error {
	c, _ := config(kind)
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var code string
	var warehouse sql.NullInt64
	var status int
	requestID := int64(0)
	headerQuery := "SELECT code,warehouse_id,status FROM " + c.table + " WHERE id=? FOR UPDATE"
	if kind == Issue {
		headerQuery = "SELECT code,warehouse_id,status,COALESCE(material_request_id,0) FROM " + c.table + " WHERE id=? FOR UPDATE"
	}
	if kind == Issue {
		err = tx.QueryRowContext(ctx, headerQuery, id).Scan(&code, &warehouse, &status, &requestID)
	} else {
		err = tx.QueryRowContext(ctx, headerQuery, id).Scan(&code, &warehouse, &status)
	}
	if err != nil {
		return err
	}
	if status != 2 {
		return ErrInvalidStatus
	}
	if !warehouse.Valid {
		err = tx.QueryRowContext(ctx, "SELECT id FROM inventory_warehouse WHERE status=1 ORDER BY is_default DESC,id LIMIT 1").Scan(&warehouse)
		if err != nil {
			return err
		}
	}
	lineQuery := "SELECT item_id,quantity,unit_cost,amount,0 FROM " + c.itemTable + " WHERE document_id=?"
	if kind == Issue {
		lineQuery = "SELECT item_id,quantity,unit_cost,amount,COALESCE(material_request_item_id,0) FROM " + c.itemTable + " WHERE document_id=?"
	}
	rows, err := tx.QueryContext(ctx, lineQuery, id)
	if err != nil {
		return err
	}
	defer rows.Close()
	type executionLine struct {
		itemID, requestItemID int64
		qty, cost, amount     float64
	}
	lines := []executionLine{}
	for rows.Next() {
		var line executionLine
		if err = rows.Scan(&line.itemID, &line.qty, &line.cost, &line.amount, &line.requestItemID); err != nil {
			return err
		}
		lines = append(lines, line)
	}
	if err = rows.Err(); err != nil {
		return err
	}
	if err = rows.Close(); err != nil {
		return err
	}
	if kind == Issue && requestID > 0 {
		linked := make([]Item, len(lines))
		for index, line := range lines {
			linked[index] = Item{ItemID: line.itemID, MaterialRequestItemID: line.requestItemID, Quantity: line.qty}
		}
		var planID int64
		if err = tx.QueryRowContext(ctx, "SELECT production_plan_id FROM production_material_issue WHERE id=?", id).Scan(&planID); err != nil {
			return err
		}
		if err = validateRequestLink(ctx, tx, planID, requestID, linked); err != nil {
			return err
		}
	}
	for _, line := range lines {
		if kind == Return {
			if err = s.stockIn(ctx, tx, code, id, actor, warehouse.Int64, line.itemID, line.qty, line.cost, line.amount, c.reference); err != nil {
				return err
			}
		} else {
			if err = s.stockOut(ctx, tx, code, id, actor, warehouse.Int64, line.itemID, line.qty, line.cost, c.reference); err != nil {
				return err
			}
		}
	}
	if kind == Issue && requestID > 0 {
		for _, line := range lines {
			if _, err = tx.ExecContext(ctx, "UPDATE production_material_request_item SET issued_quantity=issued_quantity+? WHERE id=?", line.qty, line.requestItemID); err != nil {
				return err
			}
		}
		var remaining int
		if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM production_material_request_item WHERE material_request_id=? AND issued_quantity < request_quantity", requestID).Scan(&remaining); err != nil {
			return err
		}
		if remaining == 0 {
			if _, err = tx.ExecContext(ctx, "UPDATE production_material_request SET status=3,update_time=NOW(6) WHERE id=? AND status=2", requestID); err != nil {
				return err
			}
		}
	}
	result, err := tx.ExecContext(ctx, "UPDATE "+c.table+" SET status=3,executed_by=?,executed_time=NOW(6),warehouse_id=?,update_time=NOW(6) WHERE id=? AND status=2", nilID(actor), warehouse.Int64, id)
	if err != nil {
		return err
	}
	if err = changed(result); err != nil {
		return err
	}
	return tx.Commit()
}
func (s MySQLStore) stockIn(ctx context.Context, tx *sql.Tx, code string, documentID, actor, warehouse, itemID int64, qty, cost, amount float64, reference string) error {
	var inventoryID int64
	var before, locked float64
	err := tx.QueryRowContext(ctx, "SELECT id,quantity,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id IS NULL AND batch_number='' FOR UPDATE", itemID, warehouse).Scan(&inventoryID, &before, &locked)
	if err == sql.ErrNoRows {
		result, e := tx.ExecContext(ctx, "INSERT INTO inventory_inventory(item_id,warehouse_id,location_id,batch_number,quantity,locked_quantity,available_quantity,unit_cost,total_cost,last_movement_date)VALUES(?,?,NULL,'',?,0,?,?,?,NOW(6))", itemID, warehouse, qty, qty, cost, amount)
		if e != nil {
			return e
		}
		inventoryID, _ = result.LastInsertId()
		before = 0
	} else if err != nil {
		return err
	} else {
		after := before + qty
		if _, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,unit_cost=?,total_cost=?,last_movement_date=NOW(6) WHERE id=?", after, after-locked, cost, after*cost, inventoryID); err != nil {
			return err
		}
	}
	after := before + qty
	_, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('stock_in',?,?,?,NULL,'',?,?,?,?,?,?,?,?,'')", code, itemID, warehouse, qty, cost, amount, before, after, reference, documentID, code, nilID(actor))
	return err
}
func (s MySQLStore) stockOut(ctx context.Context, tx *sql.Tx, code string, documentID, actor, warehouse, itemID int64, qty, cost float64, reference string) error {
	rows, err := tx.QueryContext(ctx, "SELECT id,quantity,locked_quantity,COALESCE(location_id,0),batch_number,unit_cost FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND available_quantity>0 ORDER BY id FOR UPDATE", itemID, warehouse)
	if err != nil {
		return err
	}
	defer rows.Close()
	type balance struct {
		id               int64
		quantity, locked float64
		location         int64
		batch            string
		unitCost         float64
	}
	values := []balance{}
	available := 0.0
	for rows.Next() {
		var x balance
		if err = rows.Scan(&x.id, &x.quantity, &x.locked, &x.location, &x.batch, &x.unitCost); err != nil {
			return err
		}
		values = append(values, x)
		available += x.quantity - x.locked
	}
	if err = rows.Err(); err != nil {
		return err
	}
	if available < qty {
		return ErrInsufficientStock
	}
	remaining := qty
	for _, x := range values {
		if remaining <= 0 {
			break
		}
		take := remaining
		if take > x.quantity-x.locked {
			take = x.quantity - x.locked
		}
		after := x.quantity - take
		if _, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,total_cost=?,last_movement_date=NOW(6) WHERE id=?", after, after-x.locked, after*x.unitCost, x.id); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark)VALUES('stock_out',?,?,?,?,?,?,?,?,? ,?,?,?,?, '')", code, itemID, warehouse, nilID(x.location), x.batch, -take, cost, -take*cost, x.quantity, after, reference, documentID, code, nilID(actor)); err != nil {
			return err
		}
		remaining -= take
	}
	return nil
}
func transitionHeader(ctx context.Context, db *sql.DB, table string, id int64, target, from int, actor int64, actorColumn string) error {
	result, err := db.ExecContext(ctx, "UPDATE "+table+" SET status=?,"+actorColumn+"=?,update_time=NOW(6) WHERE id=? AND status=?", target, nilID(actor), id, from)
	if err != nil {
		return err
	}
	return changed(result)
}
func changed(result sql.Result) error {
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func nilID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func statusDisplay(status int, _ DocumentType) string {
	return map[int]string{1: "待审核", 2: "已审核", 3: "已执行", 4: "已取消"}[status]
}

var _ Store = MySQLStore{}
