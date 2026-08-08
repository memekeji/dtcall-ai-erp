package productionequipment

import "context"

type Equipment struct {
	ID                  int64  `json:"id"`
	Name                string `json:"name"`
	Code                string `json:"code"`
	Model               string `json:"model"`
	Manufacturer        string `json:"manufacturer"`
	Location            string `json:"location"`
	Status              int    `json:"status"`
	StatusDisplay       string `json:"status_display,omitempty"`
	Department          string `json:"department,omitempty"`
	ResponsiblePerson   string `json:"responsible_person,omitempty"`
	ResponsiblePersonID int64  `json:"responsible_person_id"`
	MaintenanceCycle    int    `json:"maintenance_cycle"`
	Description         string `json:"description"`
}
type Input = Equipment
type DataPoint struct {
	MetricName     string  `json:"metric_name,omitempty"`
	MetricValue    string  `json:"metric_value,omitempty"`
	MetricUnit     string  `json:"metric_unit,omitempty"`
	Timestamp      string  `json:"timestamp"`
	Quality        string  `json:"quality,omitempty"`
	ParameterName  string  `json:"parameter_name,omitempty"`
	ParameterValue float64 `json:"parameter_value,omitempty"`
	Unit           string  `json:"unit,omitempty"`
	IsNormal       *bool   `json:"is_normal,omitempty"`
}
type MonitorStatus struct {
	Equipment        Equipment    `json:"equipment"`
	CurrentTask      *MonitorTask `json:"current_task"`
	LatestData       *DataPoint   `json:"latest_data"`
	Alerts           []Alert      `json:"alerts"`
	MonitoringStatus string       `json:"monitoring_status"`
}
type MonitorTask struct {
	ID        int64   `json:"id"`
	Name      string  `json:"name"`
	Code      string  `json:"code"`
	Progress  float64 `json:"progress"`
	Assignee  string  `json:"assignee,omitempty"`
	StartTime string  `json:"start_time"`
}
type OEE struct {
	EquipmentID            int64     `json:"equipment_id"`
	EquipmentName          string    `json:"equipment_name"`
	Period                 OEEPeriod `json:"period"`
	OEE                    float64   `json:"oee"`
	Availability           float64   `json:"availability"`
	Performance            float64   `json:"performance"`
	Quality                float64   `json:"quality"`
	PlannedProductionHours float64   `json:"planned_production_hours"`
	ActualProductionHours  float64   `json:"actual_production_hours"`
	TotalUnits             float64   `json:"total_units"`
	GoodUnits              float64   `json:"good_units"`
	DefectUnits            float64   `json:"defect_units"`
}
type OEEPeriod struct {
	Start string `json:"start"`
	End   string `json:"end"`
	Days  int    `json:"days"`
}
type Progress struct {
	PlanID            int64          `json:"plan_id"`
	TaskID            int64          `json:"task_id"`
	TotalTasks        int            `json:"total_tasks"`
	TotalQuantity     float64        `json:"total_quantity"`
	CompletedQuantity float64        `json:"completed_quantity"`
	QualifiedQuantity float64        `json:"qualified_quantity"`
	ProgressRate      float64        `json:"progress_rate"`
	QualityRate       float64        `json:"quality_rate"`
	StatusCounts      map[string]int `json:"status_counts"`
}
type Alert struct {
	ID               string `json:"id"`
	EquipmentID      int64  `json:"equipment_id"`
	EquipmentName    string `json:"equipment_name"`
	RuleID           string `json:"rule_id"`
	Name             string `json:"name"`
	Message          string `json:"message"`
	Severity         string `json:"severity"`
	Timestamp        string `json:"timestamp"`
	Acknowledged     bool   `json:"acknowledged"`
	AcknowledgedBy   int64  `json:"acknowledged_by"`
	AcknowledgedTime string `json:"acknowledged_time"`
}
type HistoryFilter struct {
	MetricName, StartTime, EndTime string
	Limit                          int
}
type DateRange struct{ Start, End string }
type ProgressFilter struct{ PlanID, TaskID int64 }
type AlertFilter struct {
	EquipmentID         int64
	Severity, TimeRange string
}
type AlertCandidate struct {
	RuleID, Name, Message, Severity string
	CooldownSeconds                 int
}

func defaultAlertCandidates(item MonitorStatus) []AlertCandidate {
	alerts := []AlertCandidate{}
	switch item.Equipment.Status {
	case 3:
		alerts = append(alerts, AlertCandidate{"equipment_offline", "设备离线", "设备已离线", "high", 300})
	case 2:
		alerts = append(alerts, AlertCandidate{"equipment_maintenance", "设备维修中", "设备正在维修", "medium", 600})
	}
	if item.LatestData != nil && item.LatestData.ParameterName == "temperature" && item.LatestData.IsNormal != nil && !*item.LatestData.IsNormal {
		alerts = append(alerts, AlertCandidate{"temperature_high", "温度过高", "设备温度异常", "high", 60})
	}
	if item.CurrentTask != nil && item.CurrentTask.Progress < 50 {
		alerts = append(alerts, AlertCandidate{"production_slow", "生产进度滞后", "生产进度低于预期", "medium", 1800})
	}
	return alerts
}

type Store interface {
	List(context.Context) ([]Equipment, error)
	Create(context.Context, Input) (int64, error)
	Update(context.Context, int64, Input) error
	Delete(context.Context, int64) error
	Monitor(context.Context) ([]MonitorStatus, error)
	Status(context.Context, int64) (MonitorStatus, error)
	History(context.Context, int64, HistoryFilter) ([]DataPoint, error)
	OEE(context.Context, int64, DateRange) (OEE, error)
	Progress(context.Context, ProgressFilter) (Progress, error)
	Alerts(context.Context, AlertFilter) ([]Alert, error)
	Acknowledge(context.Context, string, int64) error
}
