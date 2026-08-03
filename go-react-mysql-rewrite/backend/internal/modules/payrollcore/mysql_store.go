package payrollcore

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListPeriods(ctx context.Context) ([]Period, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT p.id,p.year,p.month,p.name,CAST(p.work_days AS CHAR),CAST(p.leave_deduction_rate AS CHAR),CAST(p.overtime_hour_rate AS CHAR),p.status,COUNT(sl.id) FROM payroll_period p LEFT JOIN payroll_payslip sl ON sl.period_id=p.id GROUP BY p.id ORDER BY p.year DESC,p.month DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Period{}
	for rows.Next() {
		var item Period
		if err = rows.Scan(&item.ID, &item.Year, &item.Month, &item.Name, &item.WorkDays, &item.LeaveDeductionRate, &item.OvertimeHourRate, &item.Status, &item.PayslipCount); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) CreatePeriod(ctx context.Context, input PeriodInput) (Period, error) {
	result, err := s.db.ExecContext(ctx, `INSERT INTO payroll_period(name,year,month,work_days,leave_deduction_rate,overtime_hour_rate) VALUES(?,?,?,?,?,?)`, input.Name, input.Year, input.Month, input.WorkDays, input.LeaveDeductionRate, input.OvertimeHourRate)
	if err != nil {
		return Period{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Period{}, err
	}
	return s.period(ctx, id)
}
func (s MySQLStore) GeneratePayslips(ctx context.Context, periodID int64) (int, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	var period Period
	if err = tx.QueryRowContext(ctx, `SELECT id,year,month,name,CAST(work_days AS CHAR),CAST(leave_deduction_rate AS CHAR),CAST(overtime_hour_rate AS CHAR),status FROM payroll_period WHERE id=? FOR UPDATE`, periodID).Scan(&period.ID, &period.Year, &period.Month, &period.Name, &period.WorkDays, &period.LeaveDeductionRate, &period.OvertimeHourRate, &period.Status); err != nil {
		return 0, err
	}
	if period.Status == PeriodLocked {
		return 0, errors.New("工资期间已锁定")
	}
	rows, err := tx.QueryContext(ctx, `SELECT a.id,COALESCE(NULLIF(a.name,''),a.username,''),COALESCE(a.did,0),COALESCE(a.position_name,''),COALESCE(CAST(c.salary AS CHAR),'0'),COALESCE(CAST(r.reward_amount AS CHAR),'0'),COALESCE(CAST(r.punishment_amount AS CHAR),'0') FROM mimu_admin a LEFT JOIN user_employee_contract c ON c.employee_id=a.id AND c.status='active' LEFT JOIN (SELECT employee_id,SUM(CASE WHEN type='reward' THEN amount ELSE 0 END) reward_amount,SUM(CASE WHEN type='punishment' THEN amount ELSE 0 END) punishment_amount FROM user_reward_punishment WHERE YEAR(effective_date)=? AND MONTH(effective_date)=? GROUP BY employee_id) r ON r.employee_id=a.id WHERE a.status=1 ORDER BY a.id`, period.Year, period.Month)
	if err != nil {
		return 0, err
	}
	defer rows.Close()
	count := 0
	for rows.Next() {
		var input EmployeePayrollInput
		if err = rows.Scan(&input.EmployeeID, &input.EmployeeName, &input.DepartmentID, &input.PositionName, &input.BaseSalary, &input.RewardAmount, &input.PunishmentAmount); err != nil {
			return 0, err
		}
		item, calcErr := CalculatePayslip(period, input)
		if calcErr != nil {
			return 0, calcErr
		}
		summary := payrollSummary(item)
		_, err = tx.ExecContext(ctx, `INSERT INTO payroll_payslip(period_id,employee_id,department_id,position_name,base_salary,leave_days,leave_deduction,overtime_hours,overtime_amount,reward_amount,punishment_amount,gross_salary,net_salary,smart_summary,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON DUPLICATE KEY UPDATE department_id=IF(status='draft',VALUES(department_id),department_id),position_name=IF(status='draft',VALUES(position_name),position_name),base_salary=IF(status='draft',VALUES(base_salary),base_salary),leave_days=IF(status='draft',VALUES(leave_days),leave_days),leave_deduction=IF(status='draft',VALUES(leave_deduction),leave_deduction),overtime_hours=IF(status='draft',VALUES(overtime_hours),overtime_hours),overtime_amount=IF(status='draft',VALUES(overtime_amount),overtime_amount),reward_amount=IF(status='draft',VALUES(reward_amount),reward_amount),punishment_amount=IF(status='draft',VALUES(punishment_amount),punishment_amount),gross_salary=IF(status='draft',VALUES(gross_salary),gross_salary),net_salary=IF(status='draft',VALUES(net_salary),net_salary),smart_summary=IF(status='draft',VALUES(smart_summary),smart_summary)`, item.PeriodID, item.EmployeeID, item.DepartmentID, item.PositionName, item.BaseSalary, item.LeaveDays, item.LeaveDeduction, item.OvertimeHours, item.OvertimeAmount, item.RewardAmount, item.PunishmentAmount, item.GrossSalary, item.NetSalary, summary, item.Status)
		if err != nil {
			return 0, err
		}
		count++
	}
	if err = rows.Err(); err != nil {
		return 0, err
	}
	if _, err = tx.ExecContext(ctx, `UPDATE payroll_period SET status='generated',generated_at=COALESCE(generated_at,NOW(6)) WHERE id=?`, periodID); err != nil {
		return 0, err
	}
	return count, tx.Commit()
}
func (s MySQLStore) ListPayslips(ctx context.Context, periodID int64) ([]Payslip, error) {
	where, args := "", []any{}
	if periodID > 0 {
		where, args = " WHERE sl.period_id=?", []any{periodID}
	}
	rows, err := s.db.QueryContext(ctx, `SELECT sl.id,sl.period_id,sl.employee_id,sl.department_id,COALESCE(NULLIF(a.name,''),a.username,''),sl.position_name,CAST(sl.base_salary AS CHAR),CAST(sl.leave_days AS CHAR),CAST(sl.leave_deduction AS CHAR),CAST(sl.overtime_hours AS CHAR),CAST(sl.overtime_amount AS CHAR),CAST(sl.reward_amount AS CHAR),CAST(sl.punishment_amount AS CHAR),CAST(sl.gross_salary AS CHAR),CAST(sl.net_salary AS CHAR),sl.status,sl.smart_summary FROM payroll_payslip sl LEFT JOIN mimu_admin a ON a.id=sl.employee_id`+where+` ORDER BY sl.period_id DESC,sl.employee_id`, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []Payslip{}
	for rows.Next() {
		var item Payslip
		if err = rows.Scan(&item.ID, &item.PeriodID, &item.EmployeeID, &item.DepartmentID, &item.EmployeeName, &item.PositionName, &item.BaseSalary, &item.LeaveDays, &item.LeaveDeduction, &item.OvertimeHours, &item.OvertimeAmount, &item.RewardAmount, &item.PunishmentAmount, &item.GrossSalary, &item.NetSalary, &item.Status, &item.SmartSummary); err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) MarkPaid(ctx context.Context, id int64) error {
	result, err := s.db.ExecContext(ctx, `UPDATE payroll_payslip SET status='paid',paid_at=NOW(6) WHERE id=? AND status<>'paid'`, id)
	if err != nil {
		return err
	}
	count, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if count == 0 {
		return errors.New("工资单不存在或已发放")
	}
	return nil
}
func (s MySQLStore) period(ctx context.Context, id int64) (Period, error) {
	var item Period
	err := s.db.QueryRowContext(ctx, `SELECT id,year,month,name,CAST(work_days AS CHAR),CAST(leave_deduction_rate AS CHAR),CAST(overtime_hour_rate AS CHAR),status FROM payroll_period WHERE id=?`, id).Scan(&item.ID, &item.Year, &item.Month, &item.Name, &item.WorkDays, &item.LeaveDeductionRate, &item.OvertimeHourRate, &item.Status)
	return item, err
}
func payrollSummary(item Payslip) string {
	fields := []string{}
	if item.LeaveDays != "0.00" {
		fields = append(fields, "请假 "+item.LeaveDays+" 天，扣款 "+item.LeaveDeduction+" 元")
	}
	if item.OvertimeHours != "0.00" {
		fields = append(fields, "加班 "+item.OvertimeHours+" 小时，计入 "+item.OvertimeAmount+" 元")
	}
	if item.RewardAmount != "0.00" {
		fields = append(fields, "奖励 "+item.RewardAmount+" 元已计入")
	}
	if len(fields) == 0 {
		return "本期工资无异常波动"
	}
	return strings.Join(fields, "；")
}

var _ Store = MySQLStore{}
var _ = fmt.Sprintf
