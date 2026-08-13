package officeassets

import (
	"context"
	"database/sql"
	"fmt"
	"strconv"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListCategories(ctx context.Context, q ListQuery) (Page[Category], error) {
	where, args := " WHERE is_deleted=0", []any{}
	if q.Keyword != "" {
		where += " AND (name LIKE ? OR code LIKE ?)"
		args = append(args, "%"+q.Keyword+"%", "%"+q.Keyword+"%")
	}
	if q.Status != "" {
		where += " AND is_active=?"
		args = append(args, q.Status == "1" || strings.EqualFold(q.Status, "true"))
	}
	var total int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM system_asset_category"+where, args...).Scan(&total); err != nil {
		return Page[Category]{}, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,code,name,COALESCE(parent_id,0),COALESCE(description,''),sort_order,is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i') FROM system_asset_category"+where+" ORDER BY created_at DESC LIMIT ? OFFSET ?", append(args, q.PageSize, (q.Page-1)*q.PageSize)...)
	if err != nil {
		return Page[Category]{}, err
	}
	defer rows.Close()
	items := []Category{}
	for rows.Next() {
		var x Category
		var active int
		if err = rows.Scan(&x.ID, &x.Code, &x.Name, &x.ParentID, &x.Description, &x.SortOrder, &active, &x.CreateTime); err != nil {
			return Page[Category]{}, err
		}
		x.Active = active == 1
		items = append(items, x)
	}
	return Page[Category]{Items: items, Total: total}, rows.Err()
}
func (s MySQLStore) SaveCategory(ctx context.Context, x Category) (Category, error) {
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_asset_category SET code=?,name=?,parent_id=NULLIF(?,0),description=?,sort_order=?,is_active=? WHERE id=? AND is_deleted=0", x.Code, x.Name, x.ParentID, x.Description, x.SortOrder, x.Active, x.ID)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_asset_category(code,name,parent_id,description,sort_order,is_active) VALUES(?,?,NULLIF(?,0),?,?,?)", x.Code, x.Name, x.ParentID, x.Description, x.SortOrder, x.Active)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteCategory(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_asset_category", id)
}
func (s MySQLStore) ListBrands(ctx context.Context, q ListQuery) (Page[Brand], error) {
	where, args := " WHERE is_deleted=0", []any{}
	if q.Keyword != "" {
		where += " AND (name LIKE ? OR code LIKE ?)"
		args = append(args, "%"+q.Keyword+"%", "%"+q.Keyword+"%")
	}
	if q.Status != "" {
		where += " AND is_active=?"
		args = append(args, q.Status == "1" || strings.EqualFold(q.Status, "true"))
	}
	var total int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM system_asset_brand"+where, args...).Scan(&total); err != nil {
		return Page[Brand]{}, err
	}
	rows, err := s.db.QueryContext(ctx, "SELECT id,code,name,COALESCE(description,''),COALESCE(logo,''),is_active,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i') FROM system_asset_brand"+where+" ORDER BY created_at DESC LIMIT ? OFFSET ?", append(args, q.PageSize, (q.Page-1)*q.PageSize)...)
	if err != nil {
		return Page[Brand]{}, err
	}
	defer rows.Close()
	items := []Brand{}
	for rows.Next() {
		var x Brand
		var active int
		if err = rows.Scan(&x.ID, &x.Code, &x.Name, &x.Description, &x.Logo, &active, &x.CreateTime); err != nil {
			return Page[Brand]{}, err
		}
		x.Active = active == 1
		items = append(items, x)
	}
	return Page[Brand]{Items: items, Total: total}, rows.Err()
}
func (s MySQLStore) SaveBrand(ctx context.Context, x Brand) (Brand, error) {
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_asset_brand SET code=?,name=?,description=?,logo=?,is_active=? WHERE id=? AND is_deleted=0", x.Code, x.Name, x.Description, x.Logo, x.Active, x.ID)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_asset_brand(code,name,description,logo,is_active) VALUES(?,?,?,?,?)", x.Code, x.Name, x.Description, x.Logo, x.Active)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteBrand(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_asset_brand", id)
}
func (s MySQLStore) NextAssetNumber(ctx context.Context, year int) (string, error) {
	prefix := fmt.Sprintf("ZC%d", year)
	var number sql.NullString
	if e := s.db.QueryRowContext(ctx, "SELECT asset_number FROM system_asset WHERE asset_number LIKE ? ORDER BY asset_number DESC LIMIT 1", prefix+"%").Scan(&number); e != nil && e != sql.ErrNoRows {
		return "", e
	}
	next := 1
	if number.Valid {
		tail := strings.TrimPrefix(number.String, prefix)
		if n, e := strconv.Atoi(tail); e == nil {
			next = n + 1
		}
	}
	return fmt.Sprintf("%s%04d", prefix, next), nil
}
func (s MySQLStore) ListAssets(ctx context.Context) ([]Asset, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT a.id,a.asset_number,a.name,COALESCE(a.category_id,0),COALESCE(c.name,''),COALESCE(a.brand_id,0),COALESCE(b.name,''),COALESCE(a.model,''),COALESCE(a.specification,''),DATE_FORMAT(a.purchase_date,'%Y-%m-%d'),CAST(a.purchase_price AS CHAR),COALESCE(a.supplier,''),a.warranty_period,COALESCE(a.location,''),COALESCE(a.responsible_person_id,0),COALESCE(a.department_id,0),a.status,COALESCE(a.description,'') FROM system_asset a LEFT JOIN system_asset_category c ON c.id=a.category_id LEFT JOIN system_asset_brand b ON b.id=a.brand_id WHERE a.is_deleted=0 ORDER BY a.created_at DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []Asset{}
	for rows.Next() {
		var x Asset
		if e = rows.Scan(&x.ID, &x.AssetNumber, &x.Name, &x.CategoryID, &x.CategoryName, &x.BrandID, &x.BrandName, &x.Model, &x.Specification, &x.PurchaseDate, &x.PurchasePrice, &x.Supplier, &x.WarrantyPeriod, &x.Location, &x.ResponsibleID, &x.DepartmentID, &x.Status, &x.Description); e != nil {
			return nil, e
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveAsset(ctx context.Context, x Asset) (Asset, error) {
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_asset SET asset_number=?,name=?,category_id=NULLIF(?,0),brand_id=NULLIF(?,0),model=?,specification=?,purchase_date=?,purchase_price=?,supplier=?,warranty_period=?,location=?,responsible_person_id=NULLIF(?,0),department_id=NULLIF(?,0),status=?,description=? WHERE id=? AND is_deleted=0", x.AssetNumber, x.Name, x.CategoryID, x.BrandID, x.Model, x.Specification, x.PurchaseDate, x.PurchasePrice, x.Supplier, x.WarrantyPeriod, x.Location, x.ResponsibleID, x.DepartmentID, x.Status, x.Description, x.ID)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_asset(asset_number,name,category_id,brand_id,model,specification,purchase_date,purchase_price,supplier,warranty_period,location,responsible_person_id,department_id,status,description) VALUES(?,?,NULLIF(?,0),NULLIF(?,0),?,?,?,?,?,?,?,NULLIF(?,0),NULLIF(?,0),?,?)", x.AssetNumber, x.Name, x.CategoryID, x.BrandID, x.Model, x.Specification, x.PurchaseDate, x.PurchasePrice, x.Supplier, x.WarrantyPeriod, x.Location, x.ResponsibleID, x.DepartmentID, x.Status, x.Description)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteAsset(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_asset", id)
}

func (s MySQLStore) ListRepairs(ctx context.Context) ([]Repair, error) {
	return s.repairs(ctx, " WHERE r.is_deleted=0", nil)
}
func (s MySQLStore) repairs(ctx context.Context, where string, args []any) ([]Repair, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT r.id,COALESCE(r.asset_id,0),COALESCE(a.name,''),r.reporter_id,COALESCE(r.repair_person_id,0),r.fault_description,COALESCE(r.repair_description,''),COALESCE(CAST(r.repair_cost AS CHAR),''),r.status,DATE_FORMAT(r.report_time,'%Y-%m-%d %H:%i:%s'),COALESCE(DATE_FORMAT(r.start_time,'%Y-%m-%d %H:%i:%s'),''),COALESCE(DATE_FORMAT(r.complete_time,'%Y-%m-%d %H:%i:%s'),'') FROM system_asset_repair r LEFT JOIN system_asset a ON a.id=r.asset_id"+where+" ORDER BY r.report_time DESC", args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []Repair{}
	for rows.Next() {
		var x Repair
		if e = rows.Scan(&x.ID, &x.AssetID, &x.AssetName, &x.ReporterID, &x.RepairPersonID, &x.FaultDescription, &x.RepairDescription, &x.RepairCost, &x.Status, &x.ReportTime, &x.StartTime, &x.CompleteTime); e != nil {
			return nil, e
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveRepair(ctx context.Context, x Repair) (Repair, error) {
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_asset_repair SET asset_id=?,repair_person_id=NULLIF(?,0),fault_description=?,repair_description=?,repair_cost=NULLIF(?,''),status=? WHERE id=? AND is_deleted=0", x.AssetID, x.RepairPersonID, x.FaultDescription, x.RepairDescription, x.RepairCost, x.Status, x.ID)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_asset_repair(asset_id,reporter_id,repair_person_id,fault_description,repair_description,repair_cost,status) VALUES(?,?,NULLIF(?,0),?,?,NULLIF(?,''),?)", x.AssetID, x.ReporterID, x.RepairPersonID, x.FaultDescription, x.RepairDescription, x.RepairCost, x.Status)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) CompleteRepair(ctx context.Context, id int64) (Repair, error) {
	r, e := s.db.ExecContext(ctx, "UPDATE system_asset_repair SET status='completed',complete_time=NOW() WHERE id=? AND is_deleted=0", id)
	if e != nil {
		return Repair{}, e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return Repair{}, sql.ErrNoRows
	}
	items, e := s.repairs(ctx, " WHERE r.id=? AND r.is_deleted=0", []any{id})
	if e != nil || len(items) == 0 {
		if e == nil {
			e = sql.ErrNoRows
		}
		return Repair{}, e
	}
	return items[0], nil
}
func (s MySQLStore) DeleteRepair(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_asset_repair", id)
}
func (s MySQLStore) ListVehicles(ctx context.Context) ([]Vehicle, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,license_plate,brand,model,color,COALESCE(engine_number,''),COALESCE(frame_number,''),DATE_FORMAT(purchase_date,'%Y-%m-%d'),CAST(purchase_price AS CHAR),COALESCE(driver_id,0),status,COALESCE(DATE_FORMAT(insurance_expire,'%Y-%m-%d'),''),COALESCE(DATE_FORMAT(annual_inspection,'%Y-%m-%d'),''),COALESCE(description,'') FROM system_vehicle WHERE is_deleted=0 ORDER BY created_at DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []Vehicle{}
	for rows.Next() {
		var x Vehicle
		if e = rows.Scan(&x.ID, &x.LicensePlate, &x.Brand, &x.Model, &x.Color, &x.EngineNumber, &x.FrameNumber, &x.PurchaseDate, &x.PurchasePrice, &x.DriverID, &x.Status, &x.InsuranceExpire, &x.AnnualInspection, &x.Description); e != nil {
			return nil, e
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveVehicle(ctx context.Context, x Vehicle) (Vehicle, error) {
	args := []any{x.LicensePlate, x.Brand, x.Model, x.Color, x.EngineNumber, x.FrameNumber, x.PurchaseDate, x.PurchasePrice, x.DriverID, x.Status, x.InsuranceExpire, x.AnnualInspection, x.Description}
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_vehicle SET license_plate=?,brand=?,model=?,color=?,engine_number=?,frame_number=?,purchase_date=?,purchase_price=?,driver_id=NULLIF(?,0),status=?,insurance_expire=NULLIF(?,''),annual_inspection=NULLIF(?,''),description=? WHERE id=? AND is_deleted=0", append(args, x.ID)...)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_vehicle(license_plate,brand,model,color,engine_number,frame_number,purchase_date,purchase_price,driver_id,status,insurance_expire,annual_inspection,description) VALUES(?,?,?,?,?,?,?,?,NULLIF(?,0),?,NULLIF(?,''),NULLIF(?,''),?)", args...)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteVehicle(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_vehicle", id)
}
func (s MySQLStore) ListMaintenance(ctx context.Context) ([]VehicleMaintenance, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,vehicle_id,maintenance_type,DATE_FORMAT(maintenance_date,'%Y-%m-%d'),mileage,CAST(cost AS CHAR),service_provider,description,COALESCE(DATE_FORMAT(next_maintenance,'%Y-%m-%d'),''),operator_id FROM system_vehicle_maintenance WHERE is_deleted=0 ORDER BY maintenance_date DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []VehicleMaintenance{}
	for rows.Next() {
		var x VehicleMaintenance
		if e = rows.Scan(&x.ID, &x.VehicleID, &x.MaintenanceType, &x.MaintenanceDate, &x.Mileage, &x.Cost, &x.ServiceProvider, &x.Description, &x.NextMaintenance, &x.OperatorID); e != nil {
			return nil, e
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveMaintenance(ctx context.Context, x VehicleMaintenance) (VehicleMaintenance, error) {
	args := []any{x.VehicleID, x.MaintenanceType, x.MaintenanceDate, x.Mileage, x.Cost, x.ServiceProvider, x.Description, x.NextMaintenance, x.OperatorID}
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_vehicle_maintenance SET vehicle_id=?,maintenance_type=?,maintenance_date=?,mileage=?,cost=?,service_provider=?,description=?,next_maintenance=NULLIF(?,''),operator_id=? WHERE id=? AND is_deleted=0", append(args, x.ID)...)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_vehicle_maintenance(vehicle_id,maintenance_type,maintenance_date,mileage,cost,service_provider,description,next_maintenance,operator_id) VALUES(?,?,?,?,?,?,?,NULLIF(?,''),?)", args...)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteMaintenance(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_vehicle_maintenance", id)
}
func (s MySQLStore) ListFees(ctx context.Context) ([]VehicleFee, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,vehicle_id,fee_type,CAST(amount AS CHAR),DATE_FORMAT(fee_date,'%Y-%m-%d'),COALESCE(description,''),COALESCE(payment_method,''),operator_id FROM system_vehicle_fee WHERE is_deleted=0 ORDER BY fee_date DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []VehicleFee{}
	for rows.Next() {
		var x VehicleFee
		if e = rows.Scan(&x.ID, &x.VehicleID, &x.FeeType, &x.Amount, &x.FeeDate, &x.Description, &x.PaymentMethod, &x.OperatorID); e != nil {
			return nil, e
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveFee(ctx context.Context, x VehicleFee) (VehicleFee, error) {
	args := []any{x.VehicleID, x.FeeType, x.Amount, x.FeeDate, x.Description, x.PaymentMethod, x.OperatorID}
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_vehicle_fee SET vehicle_id=?,fee_type=?,amount=?,fee_date=?,description=?,payment_method=?,operator_id=? WHERE id=? AND is_deleted=0", append(args, x.ID)...)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_vehicle_fee(vehicle_id,fee_type,amount,fee_date,description,payment_method,operator_id) VALUES(?,?,?,?,?,?,?)", args...)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteFee(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_vehicle_fee", id)
}
func (s MySQLStore) ListOil(ctx context.Context) ([]VehicleOil, error) {
	rows, e := s.db.QueryContext(ctx, "SELECT id,vehicle_id,COALESCE(oil_type,''),CAST(oil_amount AS CHAR),CAST(oil_cost AS CHAR),mileage,DATE_FORMAT(oil_date,'%Y-%m-%d'),COALESCE(gas_station,''),COALESCE(description,''),operator_id FROM system_vehicle_oil WHERE is_deleted=0 ORDER BY oil_date DESC")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	items := []VehicleOil{}
	for rows.Next() {
		var x VehicleOil
		if e = rows.Scan(&x.ID, &x.VehicleID, &x.OilType, &x.OilAmount, &x.OilCost, &x.Mileage, &x.OilDate, &x.GasStation, &x.Description, &x.OperatorID); e != nil {
			return nil, e
		}
		items = append(items, x)
	}
	return items, rows.Err()
}
func (s MySQLStore) SaveOil(ctx context.Context, x VehicleOil) (VehicleOil, error) {
	args := []any{x.VehicleID, x.OilType, x.OilAmount, x.OilCost, x.Mileage, x.OilDate, x.GasStation, x.Description, x.OperatorID}
	if x.ID > 0 {
		r, e := s.db.ExecContext(ctx, "UPDATE system_vehicle_oil SET vehicle_id=?,oil_type=?,oil_amount=?,oil_cost=?,mileage=?,oil_date=?,gas_station=?,description=?,operator_id=? WHERE id=? AND is_deleted=0", append(args, x.ID)...)
		if e != nil {
			return x, e
		}
		if n, _ := r.RowsAffected(); n == 0 {
			return x, sql.ErrNoRows
		}
		return x, nil
	}
	r, e := s.db.ExecContext(ctx, "INSERT INTO system_vehicle_oil(vehicle_id,oil_type,oil_amount,oil_cost,mileage,oil_date,gas_station,description,operator_id) VALUES(?,?,?,?,?,?,?,?,?)", args...)
	if e == nil {
		x.ID, _ = r.LastInsertId()
	}
	return x, e
}
func (s MySQLStore) DeleteOil(ctx context.Context, id int64) error {
	return softDelete(ctx, s.db, "system_vehicle_oil", id)
}
func softDelete(ctx context.Context, db *sql.DB, table string, id int64) error {
	r, e := db.ExecContext(ctx, "UPDATE "+table+" SET is_deleted=1,deleted_at=NOW(6) WHERE id=? AND is_deleted=0", id)
	if e != nil {
		return e
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
