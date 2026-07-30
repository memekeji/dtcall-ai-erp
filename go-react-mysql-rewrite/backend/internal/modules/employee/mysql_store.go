package employee

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) List(ctx context.Context, f Filter) ([]Employee, int64, error) {
	where, args := employeeWhere(f)
	var count int64
	if e := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM mimu_admin a"+where, args...).Scan(&count); e != nil {
		return nil, 0, e
	}
	qargs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	q := `SELECT a.id,a.username,a.name,COALESCE(a.job_number,''),COALESCE(a.mobile,''),COALESCE(a.email,''),COALESCE(a.thumb,''),COALESCE(d.name,''),COALESCE(a.position_name,''),COALESCE(a.type,''),a.status,a.entry_time,a.create_time,a.last_login_time FROM mimu_admin a LEFT JOIN department_department d ON d.id=a.did` + where + ` ORDER BY a.id DESC LIMIT ? OFFSET ?`
	rows, e := s.db.QueryContext(ctx, q, qargs...)
	if e != nil {
		return nil, 0, e
	}
	defer rows.Close()
	out := []Employee{}
	for rows.Next() {
		var v Employee
		var entry, created, login int64
		if e = rows.Scan(&v.ID, &v.Username, &v.Name, &v.JobNumber, &v.Mobile, &v.Email, &v.Thumb, &v.DepartmentName, &v.PositionName, &v.Type, &v.Status, &entry, &created, &login); e != nil {
			return nil, 0, e
		}
		v.EntryAt = unix(entry)
		v.CreatedAt = unix(created)
		v.LastLoginAt = unix(login)
		out = append(out, v)
	}
	return out, count, rows.Err()
}

func (s MySQLStore) Get(ctx context.Context, id int64) (Employee, error) {
	const query = `SELECT a.id,a.username,a.name,COALESCE(a.job_number,''),COALESCE(a.mobile,''),COALESCE(a.email,''),COALESCE(a.thumb,''),COALESCE(d.name,''),COALESCE(a.position_name,''),COALESCE(a.type,''),a.status,a.entry_time,a.create_time,a.last_login_time,a.did,a.pid,a.position_id,a.sex,COALESCE(a.sip_account,''),COALESCE(a.sip_password,''),COALESCE(a.desc,'') FROM mimu_admin a LEFT JOIN department_department d ON d.id=a.did WHERE a.id=?`
	v, err := scanEmployee(s.db.QueryRowContext(ctx, query, id))
	if errors.Is(err, sql.ErrNoRows) {
		return Employee{}, ErrNotFound
	}
	if err != nil {
		return Employee{}, err
	}
	v.SecondaryDepartmentIDs, err = s.secondaryDepartmentIDs(ctx, id)
	return v, err
}

func (s MySQLStore) Create(ctx context.Context, v Input) (Employee, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Employee{}, err
	}
	defer func() { _ = tx.Rollback() }()
	now := time.Now().Unix()
	const query = `INSERT INTO mimu_admin (password,is_superuser,username,first_name,last_name,is_active,date_joined,userid,pwd,salt,name,email,sip_account,sip_password,mobile,sex,nickname,thumb,theme,did,pid,position_id,position_name,position_rank,type,is_staff,job_number,birthday,age,work_date,work_location,native_place,nation,home_address,current_address,contact,contact_mobile,resident_type,resident_place,graduate_school,graduate_day,political,marital_status,idcard,education,speciality,social_account,medical_account,provident_account,bank_account,bank_info,file_ids,desc,is_hide,entry_time,create_time,update_time,last_login_time,login_num,last_login_ip,is_lock,auth_did,auth_dids,son_dids,status) VALUES (?,0,?,'','',1,NOW(),'',?,'',?,?,?,?,?,?,'',?,'white',?,?,?,?,0,?,1,?,0,0,0,'','','','','','',0,'','',0,1,1,'','','','','','','','','',NULL,0,?,?,?,0,0,'',0,0,'','',?)`
	result, err := tx.ExecContext(ctx, query,
		v.Password, v.Username, v.Password, v.Name, v.Email, nullable(v.SipAccount), nullable(v.SipPassword), v.Mobile, v.Sex, v.Thumb,
		v.DepartmentID, v.ManagerID, v.PositionID, v.PositionName, v.Type, v.JobNumber, v.EntryAt.Unix(), now, now, v.Status,
	)
	if err != nil {
		return Employee{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Employee{}, err
	}
	if err = replaceSecondaryDepartments(ctx, tx, id, v.SecondaryDepartmentIDs); err != nil {
		return Employee{}, err
	}
	if err = tx.Commit(); err != nil {
		return Employee{}, err
	}
	return s.Get(ctx, id)
}

func (s MySQLStore) Update(ctx context.Context, id int64, v Input) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	sets := []string{"username=?", "name=?", "email=?", "mobile=?", "sex=?", "thumb=?", "did=?", "pid=?", "position_id=?", "position_name=?", "type=?", "job_number=?", "status=?", "entry_time=?", "sip_account=?", "update_time=?", "desc=?"}
	args := []any{v.Username, v.Name, v.Email, v.Mobile, v.Sex, v.Thumb, v.DepartmentID, v.ManagerID, v.PositionID, v.PositionName, v.Type, v.JobNumber, v.Status, v.EntryAt.Unix(), nullable(v.SipAccount), time.Now().Unix(), nullable(v.Remark)}
	if v.SipPassword != "" {
		sets = append(sets, "sip_password=?")
		args = append(args, v.SipPassword)
	}
	if v.Password != "" {
		sets = append(sets, "pwd=?", "password=?")
		args = append(args, v.Password, v.Password)
	}
	args = append(args, id)
	result, err := tx.ExecContext(ctx, "UPDATE mimu_admin SET "+strings.Join(sets, ",")+" WHERE id=?", args...)
	if err != nil {
		return err
	}
	changed, _ := result.RowsAffected()
	if changed == 0 {
		return ErrNotFound
	}
	if err = replaceSecondaryDepartments(ctx, tx, id, v.SecondaryDepartmentIDs); err != nil {
		return err
	}
	return tx.Commit()
}

func (s MySQLStore) DeleteMany(ctx context.Context, ids []int64) (int64, error) {
	if len(ids) == 0 {
		return 0, nil
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer func() { _ = tx.Rollback() }()
	placeholders, args := inArguments(ids)
	if _, err = tx.ExecContext(ctx, "DELETE FROM admin_secondary_departments WHERE admin_id IN ("+placeholders+")", args...); err != nil {
		return 0, err
	}
	result, err := tx.ExecContext(ctx, "DELETE FROM mimu_admin WHERE id IN ("+placeholders+")", args...)
	if err != nil {
		return 0, err
	}
	count, _ := result.RowsAffected()
	return count, tx.Commit()
}

func (s MySQLStore) SetStatus(ctx context.Context, id int64, status int) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_admin SET status=?,update_time=? WHERE id=?", status, time.Now().Unix(), id)
	if err != nil {
		return err
	}
	count, _ := result.RowsAffected()
	if count == 0 {
		return ErrNotFound
	}
	return nil
}

func (s MySQLStore) ResetPassword(ctx context.Context, id int64, encoded string) error {
	result, err := s.db.ExecContext(ctx, "UPDATE mimu_admin SET pwd=?,password=?,update_time=? WHERE id=?", encoded, encoded, time.Now().Unix(), id)
	if err != nil {
		return err
	}
	count, _ := result.RowsAffected()
	if count == 0 {
		return ErrNotFound
	}
	return nil
}

func (s MySQLStore) EmployeeFile(ctx context.Context, employeeID int64) (EmployeeFile, error) {
	const query = `SELECT employee_id,id_card,DATE_FORMAT(birth_date,'%Y-%m-%d'),gender,nationality,native_place,address,education,graduate_school,major,COALESCE(DATE_FORMAT(graduation_date,'%Y-%m-%d'),''),marital_status,emergency_contact,emergency_phone,bank_account,bank_name,social_security_number,housing_fund_number,work_experience,skills,remarks FROM user_employee_file WHERE employee_id=?`
	var v EmployeeFile
	err := s.db.QueryRowContext(ctx, query, employeeID).Scan(&v.EmployeeID, &v.IDCard, &v.BirthDate, &v.Gender, &v.Nationality, &v.NativePlace, &v.Address, &v.Education, &v.GraduateSchool, &v.Major, &v.GraduationDate, &v.MaritalStatus, &v.EmergencyContact, &v.EmergencyPhone, &v.BankAccount, &v.BankName, &v.SocialSecurityNumber, &v.HousingFundNumber, &v.WorkExperience, &v.Skills, &v.Remarks)
	if errors.Is(err, sql.ErrNoRows) {
		return EmployeeFile{}, ErrNotFound
	}
	return v, err
}

func (s MySQLStore) Transfers(ctx context.Context, f RecordFilter) ([]Transfer, int64, error) {
	where, args := recordWhere(f, "t")
	var count int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM user_employee_transfer t"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	rows, err := s.db.QueryContext(ctx, `SELECT t.id,t.employee_id,COALESCE(NULLIF(a.name,''),a.username,''),t.from_department_id,fd.name,t.to_department_id,td.name,t.from_position,t.to_position,t.transfer_reason,DATE_FORMAT(t.transfer_date,'%Y-%m-%d'),t.status,t.created_at FROM user_employee_transfer t JOIN mimu_admin a ON a.id=t.employee_id JOIN department_department fd ON fd.id=t.from_department_id JOIN department_department td ON td.id=t.to_department_id`+where+` ORDER BY t.created_at DESC LIMIT ? OFFSET ?`, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Transfer{}
	for rows.Next() {
		var v Transfer
		if err = rows.Scan(&v.ID, &v.EmployeeID, &v.EmployeeName, &v.FromDepartmentID, &v.FromDepartment, &v.ToDepartmentID, &v.ToDepartment, &v.FromPosition, &v.ToPosition, &v.Reason, &v.Date, &v.Status, &v.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, v)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) Dimissions(ctx context.Context, f RecordFilter) ([]Dimission, int64, error) {
	where, args := recordWhere(f, "d")
	var count int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM user_employee_dimission d"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	rows, err := s.db.QueryContext(ctx, `SELECT d.id,d.employee_id,COALESCE(NULLIF(a.name,''),a.username,''),d.dimission_type,d.dimission_reason,DATE_FORMAT(d.apply_date,'%Y-%m-%d'),DATE_FORMAT(d.dimission_date,'%Y-%m-%d'),d.status,COALESCE(NULLIF(h.name,''),h.username,''),d.created_at FROM user_employee_dimission d JOIN mimu_admin a ON a.id=d.employee_id LEFT JOIN mimu_admin h ON h.id=d.handover_person_id`+where+` ORDER BY d.created_at DESC LIMIT ? OFFSET ?`, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Dimission{}
	for rows.Next() {
		var v Dimission
		if err = rows.Scan(&v.ID, &v.EmployeeID, &v.EmployeeName, &v.Type, &v.Reason, &v.ApplyDate, &v.Date, &v.Status, &v.HandoverPerson, &v.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, v)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) Rewards(ctx context.Context, f RewardFilter) ([]RewardPunishment, int64, error) {
	where, args := rewardWhere(f)
	var count int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM user_reward_punishment r"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	query := `SELECT r.id,r.employee_id,COALESCE(NULLIF(a.name,''),a.username,''),r.type,r.level,r.title,r.reason,COALESCE(CAST(r.amount AS CHAR),''),DATE_FORMAT(r.effective_date,'%Y-%m-%d'),COALESCE(NULLIF(e.name,''),e.username,''),r.remarks,r.created_at FROM user_reward_punishment r JOIN mimu_admin a ON a.id=r.employee_id JOIN mimu_admin e ON e.id=r.executor_id` + where + ` ORDER BY r.created_at DESC LIMIT ? OFFSET ?`
	rows, err := s.db.QueryContext(ctx, query, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []RewardPunishment{}
	for rows.Next() {
		var v RewardPunishment
		if err = rows.Scan(&v.ID, &v.EmployeeID, &v.EmployeeName, &v.Type, &v.Level, &v.Title, &v.Reason, &v.Amount, &v.EffectiveDate, &v.ExecutorName, &v.Remarks, &v.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, v)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) CreateReward(ctx context.Context, v RewardInput) (RewardPunishment, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO user_reward_punishment (employee_id,type,level,title,reason,amount,effective_date,executor_id,remarks,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,NOW(),NOW())`, v.EmployeeID, v.Type, v.Level, v.Title, v.Reason, nullable(v.Amount), v.EffectiveDate, v.ExecutorID, v.Remarks)
	if err != nil {
		return RewardPunishment{}, err
	}
	id, err := result.LastInsertId()
	return RewardPunishment{ID: id}, err
}

func (s MySQLStore) UpdateReward(ctx context.Context, id int64, v RewardInput) error {
	result, err := s.db.ExecContext(ctx, `UPDATE user_reward_punishment SET employee_id=?,type=?,level=?,title=?,reason=?,amount=?,effective_date=?,remarks=?,updated_at=NOW() WHERE id=?`, v.EmployeeID, v.Type, v.Level, v.Title, v.Reason, nullable(v.Amount), v.EffectiveDate, v.Remarks, id)
	return affected(result, err)
}
func (s MySQLStore) DeleteReward(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM user_reward_punishment WHERE id=?", id)
	return affected(result, err)
}

func (s MySQLStore) Cares(ctx context.Context, f CareFilter) ([]Care, int64, error) {
	join, where, args := careWhere(f)
	var count int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM user_employee_care c"+join+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	query := `SELECT c.id,c.employee_id,COALESCE(NULLIF(a.name,''),a.username,''),c.care_type,c.title,c.content,DATE_FORMAT(c.care_date,'%Y-%m-%d'),COALESCE(CAST(c.amount AS CHAR),''),COALESCE(NULLIF(e.name,''),e.username,''),c.remarks,c.created_at FROM user_employee_care c` + join + where + ` ORDER BY c.created_at DESC LIMIT ? OFFSET ?`
	rows, err := s.db.QueryContext(ctx, query, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Care{}
	for rows.Next() {
		var v Care
		if err = rows.Scan(&v.ID, &v.EmployeeID, &v.EmployeeName, &v.CareType, &v.Title, &v.Content, &v.CareDate, &v.Amount, &v.ExecutorName, &v.Remarks, &v.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, v)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) CreateCare(ctx context.Context, v CareInput) (Care, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO user_employee_care (employee_id,care_type,title,content,care_date,amount,executor_id,remarks,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,NOW(),NOW())`, v.EmployeeID, v.CareType, v.Title, v.Content, v.CareDate, nullable(v.Amount), v.ExecutorID, v.Remarks)
	if err != nil {
		return Care{}, err
	}
	id, err := result.LastInsertId()
	return Care{ID: id}, err
}

func (s MySQLStore) UpdateCare(ctx context.Context, id int64, v CareInput) error {
	result, err := s.db.ExecContext(ctx, `UPDATE user_employee_care SET employee_id=?,care_type=?,title=?,content=?,care_date=?,amount=?,remarks=?,updated_at=NOW() WHERE id=?`, v.EmployeeID, v.CareType, v.Title, v.Content, v.CareDate, nullable(v.Amount), v.Remarks, id)
	return affected(result, err)
}
func (s MySQLStore) DeleteCare(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM user_employee_care WHERE id=?", id)
	return affected(result, err)
}

func (s MySQLStore) Contracts(ctx context.Context, f RecordFilter) ([]Contract, int64, error) {
	where, args := recordWhere(f, "c")
	var count int64
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM user_employee_contract c"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	queryArgs := append(append([]any{}, args...), f.Limit, (f.Page-1)*f.Limit)
	query := `SELECT c.id,c.employee_id,c.department_id,COALESCE(NULLIF(a.name,''),a.username,''),c.contract_type,c.contract_number,DATE_FORMAT(c.start_date,'%Y-%m-%d'),DATE_FORMAT(c.end_date,'%Y-%m-%d'),CAST(c.salary AS CHAR),c.position,d.name,c.status,c.remarks,c.created_at FROM user_employee_contract c JOIN mimu_admin a ON a.id=c.employee_id JOIN department_department d ON d.id=c.department_id` + where + ` ORDER BY c.created_at DESC LIMIT ? OFFSET ?`
	rows, err := s.db.QueryContext(ctx, query, queryArgs...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Contract{}
	for rows.Next() {
		var v Contract
		if err = rows.Scan(&v.ID, &v.EmployeeID, &v.DepartmentID, &v.EmployeeName, &v.ContractType, &v.ContractNumber, &v.StartDate, &v.EndDate, &v.Salary, &v.Position, &v.DepartmentName, &v.Status, &v.Remarks, &v.CreatedAt); err != nil {
			return nil, 0, err
		}
		items = append(items, v)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) Contract(ctx context.Context, id int64) (Contract, error) {
	const query = `SELECT c.id,c.employee_id,c.department_id,COALESCE(NULLIF(a.name,''),a.username,''),c.contract_type,c.contract_number,DATE_FORMAT(c.start_date,'%Y-%m-%d'),DATE_FORMAT(c.end_date,'%Y-%m-%d'),CAST(c.salary AS CHAR),c.position,d.name,c.status,c.remarks,c.created_at FROM user_employee_contract c JOIN mimu_admin a ON a.id=c.employee_id JOIN department_department d ON d.id=c.department_id WHERE c.id=?`
	var v Contract
	err := s.db.QueryRowContext(ctx, query, id).Scan(&v.ID, &v.EmployeeID, &v.DepartmentID, &v.EmployeeName, &v.ContractType, &v.ContractNumber, &v.StartDate, &v.EndDate, &v.Salary, &v.Position, &v.DepartmentName, &v.Status, &v.Remarks, &v.CreatedAt)
	if errors.Is(err, sql.ErrNoRows) {
		return Contract{}, ErrNotFound
	}
	return v, err
}

func (s MySQLStore) CreateContract(ctx context.Context, v ContractInput) (Contract, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO user_employee_contract (employee_id,contract_type,contract_number,start_date,end_date,salary,position,department_id,status,remarks,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?, 'active',?,NOW(),NOW())`, v.EmployeeID, v.ContractType, v.ContractNumber, v.StartDate, v.EndDate, v.Salary, v.Position, v.DepartmentID, v.Remarks)
	if err != nil {
		return Contract{}, err
	}
	id, err := result.LastInsertId()
	return Contract{ID: id}, err
}

func (s MySQLStore) UpdateContract(ctx context.Context, id int64, v ContractInput) error {
	result, err := s.db.ExecContext(ctx, `UPDATE user_employee_contract SET employee_id=?,contract_type=?,contract_number=?,start_date=?,end_date=?,salary=?,position=?,department_id=?,remarks=?,updated_at=NOW() WHERE id=?`, v.EmployeeID, v.ContractType, v.ContractNumber, v.StartDate, v.EndDate, v.Salary, v.Position, v.DepartmentID, v.Remarks, id)
	return affected(result, err)
}
func (s MySQLStore) DeleteContract(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, "DELETE FROM user_employee_contract WHERE id=?", id)
	return affected(result, err)
}

func recordWhere(f RecordFilter, alias string) (string, []any) {
	terms, args := []string{}, []any{}
	if f.EmployeeID > 0 {
		terms = append(terms, alias+".employee_id=?")
		args = append(args, f.EmployeeID)
	}
	if f.Status != "" {
		terms = append(terms, alias+".status=?")
		args = append(args, f.Status)
	}
	if len(terms) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(terms, " AND "), args
}

func rewardWhere(f RewardFilter) (string, []any) {
	terms, args := []string{}, []any{}
	if f.EmployeeID > 0 {
		terms, args = append(terms, "r.employee_id=?"), append(args, f.EmployeeID)
	}
	if f.Type != "" {
		terms, args = append(terms, "r.type=?"), append(args, f.Type)
	}
	if len(terms) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(terms, " AND "), args
}

func careWhere(f CareFilter) (string, string, []any) {
	join := " JOIN mimu_admin a ON a.id=c.employee_id JOIN mimu_admin e ON e.id=c.executor_id"
	terms, args := []string{}, []any{}
	if f.EmployeeName != "" {
		terms, args = append(terms, "a.username LIKE ?"), append(args, "%"+f.EmployeeName+"%")
	}
	if f.CareType != "" {
		terms, args = append(terms, "c.care_type=?"), append(args, f.CareType)
	}
	if f.CareDate != "" {
		terms, args = append(terms, "c.care_date=?"), append(args, f.CareDate)
	}
	if f.Month != "" && f.CareType == "birthday" {
		join += " JOIN user_employee_file f ON f.employee_id=c.employee_id"
		terms, args = append(terms, "MONTH(f.birth_date)=?"), append(args, f.Month)
	}
	if len(terms) == 0 {
		return join, "", args
	}
	return join, " WHERE " + strings.Join(terms, " AND "), args
}

func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return ErrNotFound
	}
	return nil
}

type employeeScanner interface{ Scan(...any) error }

func scanEmployee(row employeeScanner) (Employee, error) {
	var v Employee
	var entry, created, login int64
	err := row.Scan(&v.ID, &v.Username, &v.Name, &v.JobNumber, &v.Mobile, &v.Email, &v.Thumb, &v.DepartmentName, &v.PositionName, &v.Type, &v.Status, &entry, &created, &login, &v.DepartmentID, &v.ManagerID, &v.PositionID, &v.Sex, &v.SipAccount, &v.SipPassword, &v.Remark)
	v.EntryAt, v.CreatedAt, v.LastLoginAt = unix(entry), unix(created), unix(login)
	return v, err
}

func (s MySQLStore) secondaryDepartmentIDs(ctx context.Context, id int64) ([]int64, error) {
	rows, err := s.db.QueryContext(ctx, "SELECT department_id FROM admin_secondary_departments WHERE admin_id=? ORDER BY department_id", id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ids := []int64{}
	for rows.Next() {
		var departmentID int64
		if err = rows.Scan(&departmentID); err != nil {
			return nil, err
		}
		ids = append(ids, departmentID)
	}
	return ids, rows.Err()
}

func replaceSecondaryDepartments(ctx context.Context, tx *sql.Tx, employeeID int64, departmentIDs []int64) error {
	if _, err := tx.ExecContext(ctx, "DELETE FROM admin_secondary_departments WHERE admin_id=?", employeeID); err != nil {
		return err
	}
	seen := make(map[int64]struct{}, len(departmentIDs))
	for _, departmentID := range departmentIDs {
		if departmentID <= 0 {
			continue
		}
		if _, ok := seen[departmentID]; ok {
			continue
		}
		seen[departmentID] = struct{}{}
		if _, err := tx.ExecContext(ctx, "INSERT INTO admin_secondary_departments (admin_id,department_id) VALUES (?,?)", employeeID, departmentID); err != nil {
			return err
		}
	}
	return nil
}

func inArguments(ids []int64) (string, []any) {
	parts, args := make([]string, len(ids)), make([]any, len(ids))
	for index, id := range ids {
		parts[index], args[index] = "?", id
	}
	return strings.Join(parts, ","), args
}

func nullable(value string) any {
	if value == "" {
		return nil
	}
	return value
}
func employeeWhere(f Filter) (string, []any) {
	terms := []string{}
	args := []any{}
	if f.Keyword != "" {
		terms = append(terms, "(a.username LIKE ? OR a.name LIKE ? OR a.job_number LIKE ? OR a.mobile LIKE ?)")
		for i := 0; i < 4; i++ {
			args = append(args, "%"+f.Keyword+"%")
		}
	}
	if f.DepartmentID > 0 {
		terms = append(terms, "a.did=?")
		args = append(args, f.DepartmentID)
	}
	if f.Status != nil {
		terms = append(terms, "a.status=?")
		args = append(args, *f.Status)
	}
	if len(terms) == 0 {
		return "", args
	}
	return " WHERE " + strings.Join(terms, " AND "), args
}
func unix(v int64) time.Time {
	if v <= 0 {
		return time.Time{}
	}
	return time.Unix(v, 0)
}

var _ Store = MySQLStore{}
