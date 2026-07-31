package productionstatistics

import (
	"context"
	"time"
)

// Filter controls the same period and department scope accepted by the legacy statistics APIs.
type Filter struct {
	Start        time.Time
	End          time.Time
	DepartmentID int64
	Granularity  string
}

type Period struct {
	Start string `json:"start"`
	End   string `json:"end"`
}

type PlanSummary struct {
	Total          int64   `json:"total"`
	Completed      int64   `json:"completed"`
	Active         int64   `json:"active"`
	Cancelled      int64   `json:"cancelled"`
	CompletionRate float64 `json:"completion_rate"`
}

type TaskSummary struct {
	Total          int64   `json:"total"`
	Completed      int64   `json:"completed"`
	CompletionRate float64 `json:"completion_rate"`
}

type ProductionSummary struct {
	TotalQuantity     float64 `json:"total_quantity"`
	CompletedQuantity float64 `json:"completed_quantity"`
	QualifiedQuantity float64 `json:"qualified_quantity"`
	CompletionRate    float64 `json:"completion_rate"`
	QualityRate       float64 `json:"quality_rate"`
}

type Summary struct {
	Period     Period            `json:"period"`
	Plans      PlanSummary       `json:"plans"`
	Tasks      TaskSummary       `json:"tasks"`
	Production ProductionSummary `json:"production"`
}

type TrendPoint struct {
	Date              string  `json:"date"`
	CompletedCount    int64   `json:"completed_count"`
	CompletedQuantity float64 `json:"completed_quantity"`
	QualifiedQuantity float64 `json:"qualified_quantity"`
	QualityRate       float64 `json:"quality_rate"`
}

type QualitySummary struct {
	TotalChecks          int64   `json:"total_checks"`
	QualifiedChecks      int64   `json:"qualified_checks"`
	UnqualifiedChecks    int64   `json:"unqualified_checks"`
	PendingChecks        int64   `json:"pending_checks"`
	OverallQualityRate   float64 `json:"overall_quality_rate"`
	FirstPassRate        float64 `json:"first_pass_rate"`
	TotalCheckedQuantity float64 `json:"total_checked_quantity"`
	QualifiedQuantity    float64 `json:"qualified_quantity"`
	UnqualifiedQuantity  float64 `json:"unqualified_quantity"`
	DefectRate           float64 `json:"defect_rate"`
}

type DefectDistribution struct {
	Defect string `json:"defect"`
	Count  int64  `json:"count"`
}

type QualityStatistics struct {
	Period             Period               `json:"period"`
	Summary            QualitySummary       `json:"summary"`
	DefectDistribution []DefectDistribution `json:"defect_distribution"`
}

type EquipmentEfficiency struct {
	EquipmentID     int64   `json:"equipment_id"`
	EquipmentName   string  `json:"equipment_name"`
	EquipmentCode   string  `json:"equipment_code"`
	Status          int     `json:"status"`
	StatusDisplay   string  `json:"status_display"`
	TotalTasks      int64   `json:"total_tasks"`
	CompletedTasks  int64   `json:"completed_tasks"`
	TaskHours       float64 `json:"task_hours"`
	UtilizationRate float64 `json:"utilization_rate"`
	OEE             float64 `json:"oee"`
	Availability    float64 `json:"availability"`
	Performance     float64 `json:"performance"`
	Quality         float64 `json:"quality"`
}

type LaborEfficiency struct {
	UserID            int64    `json:"user_id"`
	UserName          string   `json:"user_name"`
	Department        string   `json:"department"`
	CompletedTasks    int64    `json:"completed_tasks"`
	CompletedQuantity float64  `json:"completed_quantity"`
	QualifiedQuantity float64  `json:"qualified_quantity"`
	TotalHours        float64  `json:"total_hours"`
	AvgOutputPerHour  float64  `json:"avg_output_per_hour"`
	QualityRate       float64  `json:"quality_rate"`
	Procedures        []string `json:"procedures"`
}

type CostPart struct {
	Total      float64 `json:"total"`
	Count      int64   `json:"count,omitempty"`
	TotalHours float64 `json:"total_hours,omitempty"`
	HourlyRate float64 `json:"hourly_rate,omitempty"`
}

type CostBreakdown struct {
	Material float64 `json:"material"`
	Labor    float64 `json:"labor"`
	Overhead float64 `json:"overhead"`
}

type CostAnalysis struct {
	Period         Period        `json:"period"`
	MaterialCost   CostPart      `json:"material_cost"`
	LaborCost      CostPart      `json:"labor_cost"`
	OverheadCost   CostPart      `json:"overhead_cost"`
	TotalCost      float64       `json:"total_cost"`
	CompletedUnits float64       `json:"completed_units"`
	UnitCost       float64       `json:"unit_cost"`
	CostBreakdown  CostBreakdown `json:"cost_breakdown"`
}

type DeliveryStatistics struct {
	Period           Period  `json:"period"`
	TotalCompleted   int64   `json:"total_completed"`
	OnTimeCount      int64   `json:"on_time_count"`
	OnTimeRate       float64 `json:"on_time_rate"`
	DelayedCount     int64   `json:"delayed_count"`
	AverageDelayDays float64 `json:"average_delay_days"`
	MaxDelayDays     int64   `json:"max_delay_days"`
}

type Report struct {
	ReportDate          string                `json:"report_date"`
	Period              Period                `json:"period"`
	ProductionSummary   Summary               `json:"production_summary"`
	QualityStatistics   QualityStatistics     `json:"quality_statistics"`
	EquipmentEfficiency []EquipmentEfficiency `json:"equipment_efficiency"`
	LaborEfficiency     []LaborEfficiency     `json:"labor_efficiency"`
	CostAnalysis        CostAnalysis          `json:"cost_analysis"`
	OnTimeDelivery      DeliveryStatistics    `json:"on_time_delivery"`
	ProductionTrend     []TrendPoint          `json:"production_trend"`
}

type Store interface {
	Summary(context.Context, Filter) (Summary, error)
	Trend(context.Context, Filter) ([]TrendPoint, error)
	Quality(context.Context, Filter) (QualityStatistics, error)
	Equipment(context.Context, Filter) ([]EquipmentEfficiency, error)
	Labor(context.Context, Filter) ([]LaborEfficiency, error)
	Cost(context.Context, Filter) (CostAnalysis, error)
	Delivery(context.Context, Filter) (DeliveryStatistics, error)
}
