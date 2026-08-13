package crmleads

import (
	"context"
	"database/sql"
	"errors"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Lead, int, error) {
	where, args := scopedWhere(userID)
	if filter.Search != "" {
		term := "%" + filter.Search + "%"
		where += " AND (l.company_name LIKE ? OR l.contact_name LIKE ? OR l.phone LIKE ? OR l.email LIKE ? OR l.product_interest LIKE ?)"
		args = append(args, term, term, term, term, term)
	}
	if validStatus(filter.Status) {
		where += " AND l.status=?"
		args = append(args, filter.Status)
	}
	if filter.OwnerID > 0 {
		where += " AND l.owner_id=?"
		args = append(args, filter.OwnerID)
	}
	if filter.DepartmentID > 0 {
		where += " AND l.department_id=?"
		args = append(args, filter.DepartmentID)
	}
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM crm_lead l"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, leadSelect+where+" ORDER BY l.created_at DESC,l.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Lead{}
	for rows.Next() {
		item, err := scanLead(rows)
		if err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Get(ctx context.Context, userID, id int64) (Lead, error) {
	where, args := scopedWhere(userID)
	args = append(args, id)
	return scanLead(s.db.QueryRowContext(ctx, leadSelect+where+" AND l.id=?", args...))
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Lead, error) {
	departmentID, err := s.departmentID(ctx, userID)
	if err != nil {
		return Lead{}, err
	}
	result, err := s.db.ExecContext(ctx, `INSERT INTO crm_lead(company_name,contact_name,position,phone,email,source,source_detail,industry,company_size,product_interest,score,owner_id,department_id,next_follow_at,created_by_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,NULLIF(?,''),?)`, input.CompanyName, input.ContactName, input.Position, input.Phone, input.Email, input.Source, input.SourceDetail, input.Industry, input.CompanySize, input.ProductInterest, input.Score, userID, nullableID(departmentID), input.NextFollowAt, userID)
	if err != nil {
		return Lead{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Lead{}, err
	}
	return s.Get(ctx, userID, id)
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) (Lead, error) {
	where, args := scopedWhere(userID)
	args = append([]any{input.CompanyName, input.ContactName, input.Position, input.Phone, input.Email, input.Source, input.SourceDetail, input.Industry, input.CompanySize, input.ProductInterest, input.Score, nullableTime(input.NextFollowAt)}, args...)
	args = append(args, id)
	result, err := s.db.ExecContext(ctx, `UPDATE crm_lead l SET company_name=?,contact_name=?,position=?,phone=?,email=?,source=?,source_detail=?,industry=?,company_size=?,product_interest=?,score=?,next_follow_at=?`+where+" AND l.id=?", args...)
	if err != nil {
		return Lead{}, err
	}
	affected, _ := result.RowsAffected()
	if affected == 0 {
		return Lead{}, ErrNotFound
	}
	return s.Get(ctx, userID, id)
}
func (s MySQLStore) Duplicates(ctx context.Context, userID, id int64) ([]Lead, error) {
	source, err := s.Get(ctx, userID, id)
	if err != nil {
		return nil, err
	}
	where, args := scopedWhere(userID)
	clauses := []string{}
	if source.Phone != "" {
		clauses = append(clauses, "l.phone=?")
		args = append(args, source.Phone)
	}
	if source.Email != "" {
		clauses = append(clauses, "l.email=?")
		args = append(args, source.Email)
	}
	if source.CompanyName != "" && source.ContactName != "" {
		clauses = append(clauses, "(l.company_name=? AND l.contact_name=?)")
		args = append(args, source.CompanyName, source.ContactName)
	}
	if len(clauses) == 0 {
		return []Lead{}, nil
	}
	args = append(args, id)
	rows, err := s.db.QueryContext(ctx, leadSelect+where+" AND l.id<>? AND ("+strings.Join(clauses, " OR ")+") ORDER BY l.created_at DESC,l.id DESC LIMIT 50", args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Lead{}
	for rows.Next() {
		item, err := scanLead(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) Assign(ctx context.Context, userID int64, ids []int64, ownerID, departmentID int64) ([]ActionResult, error) {
	if !s.activeUser(ctx, ownerID) || !s.activeDepartment(ctx, departmentID) {
		return failureResults(ids, "负责人或部门不存在或已停用"), nil
	}
	results := make([]ActionResult, 0, len(ids))
	for _, id := range ids {
		where, args := scopedWhere(userID)
		args = append([]any{ownerID, departmentID}, args...)
		args = append(args, id)
		result, err := s.db.ExecContext(ctx, `UPDATE crm_lead l SET owner_id=?,department_id=?,status=IF(status='new','assigned',status),last_activity_at=NOW(6)`+where+" AND l.id=? AND l.status NOT IN ('invalid','converted')", args...)
		if err != nil {
			return nil, err
		}
		affected, _ := result.RowsAffected()
		if affected == 0 {
			results = append(results, ActionResult{ID: id, Message: "线索不存在、无权访问或处于终态"})
			continue
		}
		results = append(results, ActionResult{ID: id, OK: true, Message: "已分配"})
	}
	return results, nil
}
func (s MySQLStore) Invalidate(ctx context.Context, userID int64, ids []int64, reason string) ([]ActionResult, error) {
	results := make([]ActionResult, 0, len(ids))
	for _, id := range ids {
		where, args := scopedWhere(userID)
		args = append([]any{reason}, args...)
		args = append(args, id)
		result, err := s.db.ExecContext(ctx, `UPDATE crm_lead l SET status='invalid',invalid_reason=?,last_activity_at=NOW(6)`+where+" AND l.id=? AND l.status NOT IN ('invalid','converted')", args...)
		if err != nil {
			return nil, err
		}
		affected, _ := result.RowsAffected()
		if affected == 0 {
			results = append(results, ActionResult{ID: id, Message: "线索不存在、无权访问或处于终态"})
			continue
		}
		results = append(results, ActionResult{ID: id, OK: true, Message: "已作废"})
	}
	return results, nil
}
func (s MySQLStore) Convert(ctx context.Context, userID, id int64) (Conversion, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Conversion{}, err
	}
	defer tx.Rollback()
	where, args := scopedWhere(userID)
	args = append(args, id)
	lead, err := scanLead(tx.QueryRowContext(ctx, leadSelect+where+" AND l.id=? FOR UPDATE", args...))
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return Conversion{}, ErrNotFound
		}
		return Conversion{}, err
	}
	if lead.Status == StatusConverted {
		var customerID, contactID int64
		if err = tx.QueryRowContext(ctx, "SELECT converted_customer_id,converted_contact_id FROM crm_lead WHERE id=?", id).Scan(&customerID, &contactID); err != nil {
			return Conversion{}, err
		}
		return Conversion{LeadID: id, CustomerID: customerID, ContactID: contactID}, tx.Commit()
	}
	if lead.Status != StatusQualified {
		return Conversion{}, errors.New("只有已确认线索可以转化")
	}
	if lead.CompanyName == "" {
		return Conversion{}, errors.New("B2B 线索转化必须提供企业名称")
	}
	if lead.Phone == "" && lead.Email == "" {
		return Conversion{}, errors.New("线索转化必须提供手机号或邮箱")
	}
	var customerID int64
	err = tx.QueryRowContext(ctx, "SELECT id FROM mimu_customer WHERE name=? AND delete_time=0 LIMIT 1 FOR UPDATE", lead.CompanyName).Scan(&customerID)
	if errors.Is(err, sql.ErrNoRows) {
		result, insertErr := tx.ExecContext(ctx, "INSERT INTO mimu_customer(name,admin_id,belong_uid,belong_did,content,market,remark,create_time,update_time,delete_time) VALUES(?,?,?,?,?,'','',NOW(6),NOW(6),0)", lead.CompanyName, userID, nullableID(lead.OwnerID), nullableID(lead.DepartmentID), "由 CRM 线索转化")
		if insertErr != nil {
			return Conversion{}, insertErr
		}
		customerID, err = result.LastInsertId()
	}
	if err != nil {
		return Conversion{}, err
	}
	var contactID int64
	err = tx.QueryRowContext(ctx, "SELECT id FROM mimu_customer_contact WHERE customer_id=? AND ((?<>'' AND phone=?) OR (?<>'' AND email=?)) LIMIT 1 FOR UPDATE", customerID, lead.Phone, lead.Phone, lead.Email, lead.Email).Scan(&contactID)
	if errors.Is(err, sql.ErrNoRows) {
		isPrimary := 0
		var count int
		if err = tx.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_customer_contact WHERE customer_id=?", customerID).Scan(&count); err != nil {
			return Conversion{}, err
		}
		if count == 0 {
			isPrimary = 1
		}
		result, insertErr := tx.ExecContext(ctx, "INSERT INTO mimu_customer_contact(customer_id,contact_person,phone,is_primary,position,email,create_time,update_time) VALUES(?,?,?,?,?,?,NOW(6),NOW(6))", customerID, lead.ContactName, lead.Phone, isPrimary, nullString(lead.Position), nullString(lead.Email))
		if insertErr != nil {
			return Conversion{}, insertErr
		}
		contactID, err = result.LastInsertId()
	}
	if err != nil {
		return Conversion{}, err
	}
	if _, err = tx.ExecContext(ctx, "UPDATE crm_lead SET status='converted',converted_at=NOW(6),converted_customer_id=?,converted_contact_id=?,last_activity_at=NOW(6) WHERE id=?", customerID, contactID, id); err != nil {
		return Conversion{}, err
	}
	if err = tx.Commit(); err != nil {
		return Conversion{}, err
	}
	return Conversion{LeadID: id, CustomerID: customerID, ContactID: contactID}, nil
}
func (s MySQLStore) departmentID(ctx context.Context, userID int64) (int64, error) {
	var id int64
	err := s.db.QueryRowContext(ctx, "SELECT did FROM mimu_admin WHERE id=? AND status=1", userID).Scan(&id)
	return id, err
}
func (s MySQLStore) activeUser(ctx context.Context, id int64) bool {
	var count int
	return s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_admin WHERE id=? AND status=1", id).Scan(&count) == nil && count == 1
}
func (s MySQLStore) activeDepartment(ctx context.Context, id int64) bool {
	var count int
	return s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM department_department WHERE id=? AND status=1", id).Scan(&count) == nil && count == 1
}
func scopedWhere(userID int64) (string, []any) {
	return " WHERE l.deleted_at IS NULL AND (l.owner_id=? OR l.department_id=(SELECT did FROM mimu_admin WHERE id=? AND status=1))", []any{userID, userID}
}
func scanLead(scanner interface{ Scan(...any) error }) (Lead, error) {
	var item Lead
	err := scanner.Scan(&item.ID, &item.CompanyName, &item.ContactName, &item.Position, &item.Phone, &item.Email, &item.Source, &item.SourceDetail, &item.Industry, &item.CompanySize, &item.ProductInterest, &item.Status, &item.Score, &item.OwnerID, &item.OwnerName, &item.DepartmentID, &item.DepartmentName, &item.NextFollowAt, &item.LastActivityAt, &item.CreatedAt, &item.InvalidReason)
	item.StatusLabel = statusLabel(item.Status)
	return item, err
}
func failureResults(ids []int64, message string) []ActionResult {
	out := make([]ActionResult, 0, len(ids))
	for _, id := range ids {
		out = append(out, ActionResult{ID: id, Message: message})
	}
	return out
}
func nullableID(id int64) any {
	if id == 0 {
		return nil
	}
	return id
}
func nullString(value string) any {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	return value
}
func nullableTime(value string) any {
	if strings.TrimSpace(value) == "" {
		return nil
	}
	return value
}
func validStatus(value string) bool {
	return map[string]bool{StatusNew: true, StatusAssigned: true, StatusContacted: true, StatusNurturing: true, StatusQualified: true, StatusInvalid: true, StatusConverted: true}[value]
}

const leadSelect = `SELECT l.id,l.company_name,l.contact_name,l.position,l.phone,l.email,l.source,l.source_detail,l.industry,l.company_size,l.product_interest,l.status,l.score,COALESCE(l.owner_id,0),COALESCE(NULLIF(a.name,''),a.username,'未分配'),COALESCE(l.department_id,0),COALESCE(d.name,'未分配'),COALESCE(DATE_FORMAT(l.next_follow_at,'%Y-%m-%d %H:%i'),''),COALESCE(DATE_FORMAT(l.last_activity_at,'%Y-%m-%d %H:%i'),''),DATE_FORMAT(l.created_at,'%Y-%m-%d %H:%i'),l.invalid_reason FROM crm_lead l LEFT JOIN mimu_admin a ON a.id=l.owner_id LEFT JOIN department_department d ON d.id=l.department_id`

var _ Store = MySQLStore{}
