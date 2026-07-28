package employee

import (
	"context"
	"errors"
	"net/http"
	"time"
)

var ErrNotFound = errors.New("employee not found")

type Employee struct {
	ID                                                                                                                   int64
	Username, Name, JobNumber, Mobile, Email, Thumb, DepartmentName, PositionName, Type, SipAccount, SipPassword, Remark string
	DepartmentID, ManagerID, PositionID                                                                                  int64
	Sex, Status                                                                                                          int
	SecondaryDepartmentIDs                                                                                               []int64
	EntryAt, CreatedAt, LastLoginAt                                                                                      time.Time
}
type Filter struct {
	Page, Limit  int
	Keyword      string
	DepartmentID int64
	Status       *int
}
type Input struct {
	Username, Password, Name, Email, Mobile, Thumb, PositionName, Type, JobNumber, SipAccount, SipPassword, Remark string
	DepartmentID, ManagerID, PositionID                                                                            int64
	SecondaryDepartmentIDs                                                                                         []int64
	Sex, Status                                                                                                    int
	EntryAt                                                                                                        time.Time
}
type EmployeeFile struct {
	EmployeeID                                                               int64
	IDCard, BirthDate, Gender, Nationality, NativePlace, Address             string
	Education, GraduateSchool, Major, GraduationDate, MaritalStatus          string
	EmergencyContact, EmergencyPhone, BankAccount, BankName                  string
	SocialSecurityNumber, HousingFundNumber, WorkExperience, Skills, Remarks string
}
type Transfer struct {
	ID, EmployeeID, FromDepartmentID, ToDepartmentID int64
	EmployeeName, FromDepartment, ToDepartment       string
	FromPosition, ToPosition, Reason, Date, Status   string
	CreatedAt                                        time.Time
}
type Dimission struct {
	ID, EmployeeID                                                      int64
	EmployeeName, Type, Reason, ApplyDate, Date, Status, HandoverPerson string
	CreatedAt                                                           time.Time
}
type RewardPunishment struct {
	ID, EmployeeID                               int64
	EmployeeName, Type, Level, Title, Reason     string
	Amount, EffectiveDate, ExecutorName, Remarks string
	CreatedAt                                    time.Time
}
type Care struct {
	ID, EmployeeID                                           int64
	EmployeeName, CareType, Title, Content, CareDate, Amount string
	ExecutorName, Remarks                                    string
	CreatedAt                                                time.Time
}
type Contract struct {
	ID, EmployeeID, DepartmentID                                   int64
	EmployeeName, ContractType, ContractNumber, StartDate, EndDate string
	Salary, Position, DepartmentName, Status, Remarks              string
	CreatedAt                                                      time.Time
}
type RecordFilter struct {
	Page, Limit int
	EmployeeID  int64
	Status      string
}
type RewardFilter struct {
	Page, Limit int
	EmployeeID  int64
	Type        string
}
type CareFilter struct {
	Page, Limit                             int
	EmployeeName, CareType, CareDate, Month string
}
type RewardInput struct {
	EmployeeID, ExecutorID                                     int64
	Type, Level, Title, Reason, Amount, EffectiveDate, Remarks string
}
type CareInput struct {
	EmployeeID, ExecutorID                              int64
	CareType, Title, Content, CareDate, Amount, Remarks string
}
type ContractInput struct {
	EmployeeID, DepartmentID                                 int64
	ContractType, ContractNumber, StartDate, EndDate, Salary string
	Position, Remarks                                        string
}
type Store interface {
	List(context.Context, Filter) ([]Employee, int64, error)
	Get(context.Context, int64) (Employee, error)
	Create(context.Context, Input) (Employee, error)
	Update(context.Context, int64, Input) error
	DeleteMany(context.Context, []int64) (int64, error)
	SetStatus(context.Context, int64, int) error
	ResetPassword(context.Context, int64, string) error
	EmployeeFile(context.Context, int64) (EmployeeFile, error)
	Transfers(context.Context, RecordFilter) ([]Transfer, int64, error)
	Dimissions(context.Context, RecordFilter) ([]Dimission, int64, error)
	Rewards(context.Context, RewardFilter) ([]RewardPunishment, int64, error)
	CreateReward(context.Context, RewardInput) (RewardPunishment, error)
	UpdateReward(context.Context, int64, RewardInput) error
	DeleteReward(context.Context, int64) error
	Cares(context.Context, CareFilter) ([]Care, int64, error)
	CreateCare(context.Context, CareInput) (Care, error)
	UpdateCare(context.Context, int64, CareInput) error
	DeleteCare(context.Context, int64) error
	Contracts(context.Context, RecordFilter) ([]Contract, int64, error)
	Contract(context.Context, int64) (Contract, error)
	CreateContract(context.Context, ContractInput) (Contract, error)
	UpdateContract(context.Context, int64, ContractInput) error
	DeleteContract(context.Context, int64) error
}
type Authorizer interface {
	Require(string, http.Handler) http.Handler
}
