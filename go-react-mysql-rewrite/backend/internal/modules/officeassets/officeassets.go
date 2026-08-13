// Package officeassets preserves legacy fixed-asset and vehicle office routes.
package officeassets

import (
	"context"
	"net/http"
)

type CurrentUser func(*http.Request) (int64, bool)
type Option func(*Handler)

type Page[T any] struct {
	Items []T `json:"data"`
	Total int `json:"count"`
}
type ListQuery struct {
	Keyword, Status string
	Page, PageSize  int
}
type Category struct {
	ID          int64  `json:"id"`
	Code        string `json:"code"`
	Name        string `json:"name"`
	ParentID    int64  `json:"parent_id"`
	Description string `json:"description"`
	SortOrder   int    `json:"sort_order"`
	Active      bool   `json:"is_active"`
	CreateTime  string `json:"create_time"`
}
type Brand struct {
	ID          int64  `json:"id"`
	Code        string `json:"code"`
	Name        string `json:"name"`
	Description string `json:"description"`
	Logo        string `json:"logo"`
	Active      bool   `json:"is_active"`
	CreateTime  string `json:"create_time"`
}
type Asset struct {
	ID             int64  `json:"id"`
	AssetNumber    string `json:"asset_number"`
	Name           string `json:"name"`
	CategoryID     int64  `json:"category_id"`
	CategoryName   string `json:"category_name"`
	BrandID        int64  `json:"brand_id"`
	BrandName      string `json:"brand_name"`
	Model          string `json:"model"`
	Specification  string `json:"specification"`
	PurchaseDate   string `json:"purchase_date"`
	PurchasePrice  string `json:"purchase_price"`
	Supplier       string `json:"supplier"`
	WarrantyPeriod int    `json:"warranty_period"`
	Location       string `json:"location"`
	ResponsibleID  int64  `json:"responsible_person"`
	DepartmentID   int64  `json:"department"`
	Status         string `json:"status"`
	Description    string `json:"description"`
}
type Repair struct {
	ID                int64  `json:"id"`
	AssetID           int64  `json:"asset"`
	AssetName         string `json:"asset_name"`
	ReporterID        int64  `json:"reporter"`
	RepairPersonID    int64  `json:"repair_person"`
	FaultDescription  string `json:"fault_description"`
	RepairDescription string `json:"repair_description"`
	RepairCost        string `json:"repair_cost"`
	Status            string `json:"status"`
	ReportTime        string `json:"report_time"`
	StartTime         string `json:"start_time"`
	CompleteTime      string `json:"complete_time"`
}
type Vehicle struct {
	ID               int64  `json:"id"`
	LicensePlate     string `json:"license_plate"`
	Brand            string `json:"brand"`
	Model            string `json:"model"`
	Color            string `json:"color"`
	EngineNumber     string `json:"engine_number"`
	FrameNumber      string `json:"frame_number"`
	PurchaseDate     string `json:"purchase_date"`
	PurchasePrice    string `json:"purchase_price"`
	DriverID         int64  `json:"driver"`
	Status           string `json:"status"`
	InsuranceExpire  string `json:"insurance_expire"`
	AnnualInspection string `json:"annual_inspection"`
	Description      string `json:"description"`
}
type VehicleMaintenance struct {
	ID              int64  `json:"id"`
	VehicleID       int64  `json:"vehicle"`
	MaintenanceType string `json:"maintenance_type"`
	MaintenanceDate string `json:"maintenance_date"`
	Mileage         int    `json:"mileage"`
	Cost            string `json:"cost"`
	ServiceProvider string `json:"service_provider"`
	Description     string `json:"description"`
	NextMaintenance string `json:"next_maintenance"`
	OperatorID      int64  `json:"operator"`
}
type VehicleFee struct {
	ID            int64  `json:"id"`
	VehicleID     int64  `json:"vehicle"`
	FeeType       string `json:"fee_type"`
	Amount        string `json:"amount"`
	FeeDate       string `json:"fee_date"`
	Description   string `json:"description"`
	PaymentMethod string `json:"payment_method"`
	OperatorID    int64  `json:"operator"`
}
type VehicleOil struct {
	ID          int64  `json:"id"`
	VehicleID   int64  `json:"vehicle"`
	OilType     string `json:"oil_type"`
	OilAmount   string `json:"oil_amount"`
	OilCost     string `json:"oil_cost"`
	Mileage     int    `json:"mileage"`
	OilDate     string `json:"oil_date"`
	GasStation  string `json:"gas_station"`
	Description string `json:"description"`
	OperatorID  int64  `json:"operator"`
}

type Store interface {
	ListCategories(context.Context, ListQuery) (Page[Category], error)
	SaveCategory(context.Context, Category) (Category, error)
	DeleteCategory(context.Context, int64) error
	ListBrands(context.Context, ListQuery) (Page[Brand], error)
	SaveBrand(context.Context, Brand) (Brand, error)
	DeleteBrand(context.Context, int64) error
	NextAssetNumber(context.Context, int) (string, error)
	ListAssets(context.Context) ([]Asset, error)
	SaveAsset(context.Context, Asset) (Asset, error)
	DeleteAsset(context.Context, int64) error
	ListRepairs(context.Context) ([]Repair, error)
	SaveRepair(context.Context, Repair) (Repair, error)
	CompleteRepair(context.Context, int64) (Repair, error)
	DeleteRepair(context.Context, int64) error
	ListVehicles(context.Context) ([]Vehicle, error)
	SaveVehicle(context.Context, Vehicle) (Vehicle, error)
	DeleteVehicle(context.Context, int64) error
	ListMaintenance(context.Context) ([]VehicleMaintenance, error)
	SaveMaintenance(context.Context, VehicleMaintenance) (VehicleMaintenance, error)
	DeleteMaintenance(context.Context, int64) error
	ListFees(context.Context) ([]VehicleFee, error)
	SaveFee(context.Context, VehicleFee) (VehicleFee, error)
	DeleteFee(context.Context, int64) error
	ListOil(context.Context) ([]VehicleOil, error)
	SaveOil(context.Context, VehicleOil) (VehicleOil, error)
	DeleteOil(context.Context, int64) error
}

type Handler struct {
	store       Store
	currentUser CurrentUser
}

func WithCurrentUser(value CurrentUser) Option { return func(h *Handler) { h.currentUser = value } }
func NewHandler(store Store, options ...Option) Handler {
	h := Handler{store: store}
	for _, option := range options {
		option(&h)
	}
	return h
}
