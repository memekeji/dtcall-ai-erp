package payrollcore

import (
	"context"
	"errors"
	"math/big"
	"net/http"
)

const (
	PeriodOpen      = "open"
	PeriodGenerated = "generated"
	PeriodLocked    = "locked"
	PayslipDraft    = "draft"
	PayslipPaid     = "paid"
)

type Period struct {
	ID, Year, Month                                              int64 `json:"id"`
	Name, WorkDays, LeaveDeductionRate, OvertimeHourRate, Status string
	PayslipCount                                                 int64 `json:"payslip_count"`
}
type PeriodInput struct {
	Name, WorkDays, LeaveDeductionRate, OvertimeHourRate string
	Year, Month                                          int64
}
type Payslip struct {
	ID, PeriodID, EmployeeID, DepartmentID                                                                                                                                         int64 `json:"id"`
	EmployeeName, PositionName, BaseSalary, LeaveDays, LeaveDeduction, OvertimeHours, OvertimeAmount, RewardAmount, PunishmentAmount, GrossSalary, NetSalary, Status, SmartSummary string
}
type EmployeePayrollInput struct {
	EmployeeID, DepartmentID                                                                         int64
	EmployeeName, PositionName, BaseSalary, LeaveDays, OvertimeHours, RewardAmount, PunishmentAmount string
}

type Store interface {
	ListPeriods(context.Context) ([]Period, error)
	CreatePeriod(context.Context, PeriodInput) (Period, error)
	GeneratePayslips(context.Context, int64) (int, error)
	ListPayslips(context.Context, int64) ([]Payslip, error)
	MarkPaid(context.Context, int64) error
}
type Handler struct {
	store       Store
	currentUser func(*http.Request) (int64, bool)
}
type Option func(*Handler)

func WithCurrentUser(currentUser func(*http.Request) (int64, bool)) Option {
	return func(handler *Handler) { handler.currentUser = currentUser }
}
func NewHandler(store Store, options ...Option) Handler {
	handler := Handler{store: store}
	for _, option := range options {
		option(&handler)
	}
	return handler
}

func CalculatePayslip(period Period, input EmployeePayrollInput) (Payslip, error) {
	workDays, ok := rat(period.WorkDays)
	if !ok || workDays.Sign() <= 0 {
		return Payslip{}, errors.New("计薪工作日必须大于零")
	}
	base, baseOK := rat(input.BaseSalary)
	leave, leaveOK := rat(defaultZero(input.LeaveDays))
	overtime, overtimeOK := rat(defaultZero(input.OvertimeHours))
	reward, rewardOK := rat(defaultZero(input.RewardAmount))
	punishment, punishmentOK := rat(defaultZero(input.PunishmentAmount))
	leaveRate, leaveRateOK := rat(defaultOne(period.LeaveDeductionRate))
	overtimeRate, overtimeRateOK := rat(defaultOne(period.OvertimeHourRate))
	if !baseOK || base.Sign() < 0 || !leaveOK || leave.Sign() < 0 || !overtimeOK || overtime.Sign() < 0 || !rewardOK || !punishmentOK || !leaveRateOK || !overtimeRateOK {
		return Payslip{}, errors.New("工资参数无效")
	}
	daily := new(big.Rat).Quo(base, workDays)
	leaveDeduction := new(big.Rat).Mul(new(big.Rat).Mul(daily, leave), leaveRate)
	hourly := new(big.Rat).Quo(daily, big.NewRat(8, 1))
	overtimeAmount := new(big.Rat).Mul(new(big.Rat).Mul(hourly, overtime), overtimeRate)
	gross := new(big.Rat).Add(new(big.Rat).Add(base, reward), overtimeAmount)
	net := new(big.Rat).Sub(new(big.Rat).Sub(gross, leaveDeduction), punishment)
	return Payslip{PeriodID: period.ID, EmployeeID: input.EmployeeID, DepartmentID: input.DepartmentID, EmployeeName: input.EmployeeName, PositionName: input.PositionName, BaseSalary: money(base), LeaveDays: money(leave), LeaveDeduction: money(leaveDeduction), OvertimeHours: money(overtime), OvertimeAmount: money(overtimeAmount), RewardAmount: money(reward), PunishmentAmount: money(punishment), GrossSalary: money(gross), NetSalary: money(net), Status: PayslipDraft}, nil
}
func rat(value string) (*big.Rat, bool) { return new(big.Rat).SetString(value) }
func money(value *big.Rat) string       { return value.FloatString(2) }
func defaultZero(value string) string {
	if value == "" {
		return "0"
	}
	return value
}
func defaultOne(value string) string {
	if value == "" {
		return "1"
	}
	return value
}
