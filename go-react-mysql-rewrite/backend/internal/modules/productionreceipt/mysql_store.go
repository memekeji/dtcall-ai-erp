package productionreceipt

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"
)

var ErrInvalidStatus = errors.New("invalid product receipt status")

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context) ([]Receipt, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT r.id,r.code,COALESCE(r.completion_report_id,0),COALESCE(c.code,''),r.production_plan_id,COALESCE(p.name,''),DATE_FORMAT(r.receipt_date,'%Y-%m-%d'),r.receipt_quantity,r.storage_location,r.remarks,r.status FROM production_product_receipt r JOIN production_plan p ON p.id=r.production_plan_id LEFT JOIN production_work_completion_report c ON c.id=r.completion_report_id ORDER BY r.create_time DESC,r.id DESC")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := []Receipt{}
	for rows.Next() {
		var value Receipt
		if err = rows.Scan(&value.ID, &value.Code, &value.CompletionReportID, &value.CompletionReportCode, &value.ProductionPlanID, &value.ProductionPlanName, &value.ReceiptDate, &value.ReceiptQuantity, &value.StorageLocation, &value.Remarks, &value.Status); err != nil {
			return nil, err
		}
		value.StatusDisplay = statusDisplay(value.Status)
		result = append(result, value)
	}
	return result, rows.Err()
}

func (s MySQLStore) Create(ctx context.Context, input Input) (int64, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	if err = fillDefaults(ctx, tx, &input); err != nil {
		return 0, err
	}
	if input.ProductionPlanID < 1 || input.ReceiptQuantity <= 0 {
		return 0, errors.New("product receipt defaults incomplete")
	}
	code := input.Code
	if code == "" {
		code = "PRD" + time.Now().Format("20060102150405.000")
	}
	date := input.ReceiptDate
	if date == "" {
		date = time.Now().Format("2006-01-02")
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO production_product_receipt(code,completion_report_id,production_plan_id,receipt_date,receipt_quantity,storage_location,remarks,status,create_time,update_time) VALUES(?,?,?,?,?,?,?,1,NOW(6),NOW(6))", code, nullable(input.CompletionReportID), input.ProductionPlanID, date, input.ReceiptQuantity, input.StorageLocation, input.Remarks)
	if err != nil {
		return 0, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return 0, err
	}
	return id, tx.Commit()
}

func fillDefaults(ctx context.Context, tx *sql.Tx, input *Input) error {
	if input.CompletionReportID == 0 {
		return nil
	}
	var planID int64
	var qualified float64
	var reportDate string
	err := tx.QueryRowContext(ctx, "SELECT t.plan_id,r.qualified_quantity,DATE_FORMAT(r.report_date,'%Y-%m-%d') FROM production_work_completion_report r JOIN production_task t ON t.id=r.production_task_id WHERE r.id=?", input.CompletionReportID).Scan(&planID, &qualified, &reportDate)
	if err != nil {
		return err
	}
	if input.ProductionPlanID == 0 {
		input.ProductionPlanID = planID
	}
	if input.ReceiptQuantity == 0 {
		input.ReceiptQuantity = qualified
	}
	if input.ReceiptDate == "" {
		input.ReceiptDate = reportDate
	}
	return nil
}

func (s MySQLStore) Transition(ctx context.Context, id int64, action string) error {
	switch action {
	case "review":
		return change(ctx, s.db, "UPDATE production_product_receipt SET status=2,update_time=NOW(6) WHERE id=? AND status=1", id)
	case "cancel":
		return change(ctx, s.db, "UPDATE production_product_receipt SET status=4,update_time=NOW(6) WHERE id=? AND status IN (1,2)", id)
	case "execute":
		return s.stockIn(ctx, id)
	default:
		return ErrInvalidStatus
	}
}

func (s MySQLStore) stockIn(ctx context.Context, receiptID int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var code string
	var planID int64
	var quantity float64
	if err = tx.QueryRowContext(ctx, "SELECT code,production_plan_id,receipt_quantity FROM production_product_receipt WHERE id=? AND status=2 FOR UPDATE", receiptID).Scan(&code, &planID, &quantity); err != nil {
		return err
	}
	var productCode, productName string
	var productPrice float64
	if err = tx.QueryRowContext(ctx, "SELECT cp.code,cp.name,cp.price FROM production_plan p JOIN contract_product cp ON cp.id=p.product_id WHERE p.id=?", planID).Scan(&productCode, &productName, &productPrice); err != nil {
		return err
	}
	var itemID int64
	err = tx.QueryRowContext(ctx, "SELECT id FROM inventory_item WHERE code=? AND status=1", productCode).Scan(&itemID)
	if err == sql.ErrNoRows {
		err = tx.QueryRowContext(ctx, "SELECT id FROM inventory_item WHERE name=? AND status=1", productName).Scan(&itemID)
	}
	if err != nil {
		return err
	}
	var warehouse int64
	if err = tx.QueryRowContext(ctx, "SELECT id FROM inventory_warehouse WHERE status=1 ORDER BY is_default DESC,id LIMIT 1").Scan(&warehouse); err != nil {
		return err
	}
	var location sql.NullInt64
	err = tx.QueryRowContext(ctx, "SELECT id FROM inventory_warehouse_location WHERE warehouse_id=? AND status=1 ORDER BY id LIMIT 1", warehouse).Scan(&location)
	if err == sql.ErrNoRows {
		location = sql.NullInt64{}
	} else if err != nil {
		return err
	}
	amount := quantity * productPrice
	stockCode := fmt.Sprintf("FININ-%s", code)
	if len(stockCode) > 50 {
		stockCode = stockCode[:50]
	}
	stock, err := tx.ExecContext(ctx, "INSERT INTO inventory_stock_in(code,stock_in_type,warehouse_id,production_plan_id,total_amount,total_quantity,status,stock_time,remark) VALUES(?, 'production', ?, ?, ?, ?, 3, NOW(6), ?)", stockCode, warehouse, planID, amount, quantity, "生产成品入库："+code)
	if err != nil {
		return err
	}
	stockID, err := stock.LastInsertId()
	if err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_in_item(stock_in_id,item_id,location_id,quantity,unit_cost,amount,remark) VALUES(?,?,?,?,?,?,?)", stockID, itemID, nullable(location.Int64), quantity, productPrice, amount, "成品入库单 "+code); err != nil {
		return err
	}
	before, after, err := upsertBalance(ctx, tx, itemID, warehouse, location.Int64, quantity, productPrice, amount)
	if err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "INSERT INTO inventory_stock_transaction(transaction_type,transaction_code,item_id,warehouse_id,location_id,batch_number,quantity,unit_cost,total_cost,before_quantity,after_quantity,reference_type,reference_id,reference_code,operator_id,remark) VALUES('stock_in',?,?,?,?, '',?,?,?,?,?,'ProductReceipt',?,?,NULL,?)", stockCode, itemID, warehouse, nullable(location.Int64), quantity, productPrice, amount, before, after, receiptID, code, "生产成品入库："+code); err != nil {
		return err
	}
	if err = changeTx(ctx, tx, "UPDATE production_product_receipt SET status=3,update_time=NOW(6) WHERE id=? AND status=2", receiptID); err != nil {
		return err
	}
	return tx.Commit()
}

func upsertBalance(ctx context.Context, tx *sql.Tx, itemID, warehouse, location int64, quantity, cost, amount float64) (float64, float64, error) {
	var id int64
	var before, locked float64
	err := tx.QueryRowContext(ctx, "SELECT id,quantity,locked_quantity FROM inventory_inventory WHERE item_id=? AND warehouse_id=? AND location_id <=> ? AND batch_number='' FOR UPDATE", itemID, warehouse, nullable(location)).Scan(&id, &before, &locked)
	if err == sql.ErrNoRows {
		_, err = tx.ExecContext(ctx, "INSERT INTO inventory_inventory(item_id,warehouse_id,location_id,batch_number,quantity,locked_quantity,available_quantity,unit_cost,total_cost,last_movement_date) VALUES(?,?,?,'',?,0,?,?,?,NOW(6))", itemID, warehouse, nullable(location), quantity, quantity, cost, amount)
		return 0, quantity, err
	}
	if err != nil {
		return 0, 0, err
	}
	after := before + quantity
	_, err = tx.ExecContext(ctx, "UPDATE inventory_inventory SET quantity=?,available_quantity=?,unit_cost=?,total_cost=?,last_movement_date=NOW(6) WHERE id=?", after, after-locked, cost, after*cost, id)
	return before, after, err
}

func change(ctx context.Context, db *sql.DB, query string, id int64) error {
	result, err := db.ExecContext(ctx, query, id)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func changeTx(ctx context.Context, tx *sql.Tx, query string, id int64) error {
	result, err := tx.ExecContext(ctx, query, id)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil || count == 0 {
		return ErrInvalidStatus
	}
	return nil
}
func nullable(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func statusDisplay(status int) string {
	return map[int]string{Pending: "待审核", Reviewed: "已审核", Stocked: "已入库", Canceled: "已取消"}[status]
}

var _ Store = MySQLStore{}
