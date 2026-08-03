package payrollcore

import "testing"

func TestCalculatePayslipUsesLegacyPayrollFormula(t *testing.T) {
	item, err := CalculatePayslip(Period{ID: 1, WorkDays: "22", LeaveDeductionRate: "1", OvertimeHourRate: "1.5"}, EmployeePayrollInput{EmployeeID: 2, BaseSalary: "22000", LeaveDays: "1", OvertimeHours: "8", RewardAmount: "100", PunishmentAmount: "50"})
	if err != nil {
		t.Fatal(err)
	}
	if item.LeaveDeduction != "1000.00" || item.OvertimeAmount != "1500.00" || item.GrossSalary != "23600.00" || item.NetSalary != "22550.00" {
		t.Fatalf("unexpected payslip: %#v", item)
	}
}
