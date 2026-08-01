package productiondata

import "context"

type Collection struct {
	ID             int64    `json:"id"`
	TaskID         int64    `json:"task_id"`
	TaskCode       string   `json:"task_code"`
	EquipmentID    int64    `json:"equipment_id"`
	EquipmentName  string   `json:"equipment_name"`
	ParameterName  string   `json:"parameter_name"`
	ParameterValue float64  `json:"parameter_value"`
	Unit           string   `json:"unit"`
	StandardMin    *float64 `json:"standard_min"`
	StandardMax    *float64 `json:"standard_max"`
	IsNormal       bool     `json:"is_normal"`
	CollectTime    string   `json:"collect_time"`
}

type CollectionInput struct {
	TaskID         int64    `json:"task_id"`
	EquipmentID    int64    `json:"equipment_id"`
	ParameterName  string   `json:"parameter_name"`
	ParameterValue float64  `json:"parameter_value"`
	Unit           string   `json:"unit"`
	StandardMin    *float64 `json:"standard_min"`
	StandardMax    *float64 `json:"standard_max"`
	IsNormal       bool     `json:"is_normal"`
	CollectTime    string   `json:"collect_time"`
}

type SOP struct {
	ID                 int64  `json:"id"`
	Name               string `json:"name"`
	Code               string `json:"code"`
	ProcedureID        int64  `json:"procedure_id"`
	ProcedureName      string `json:"procedure_name"`
	Version            string `json:"version"`
	Content            string `json:"content"`
	SafetyRequirements string `json:"safety_requirements"`
	QualityStandards   string `json:"quality_standards"`
	ToolsRequired      string `json:"tools_required"`
	FilePath           string `json:"file_path"`
	Status             bool   `json:"status"`
	CreateTime         string `json:"create_time"`
}

type SOPInput struct {
	Name               string `json:"name"`
	Code               string `json:"code"`
	ProcedureID        int64  `json:"procedure_id"`
	Version            string `json:"version"`
	Content            string `json:"content"`
	SafetyRequirements string `json:"safety_requirements"`
	QualityStandards   string `json:"quality_standards"`
	ToolsRequired      string `json:"tools_required"`
	FilePath           string `json:"file_path"`
	Status             bool   `json:"status"`
}

type Store interface {
	ListCollections(context.Context) ([]Collection, error)
	CreateCollection(context.Context, CollectionInput) (int64, error)
	UpdateCollection(context.Context, int64, CollectionInput) error
	DeleteCollection(context.Context, int64) error
	ListSOPs(context.Context) ([]SOP, error)
	CreateSOP(context.Context, SOPInput) (int64, error)
	UpdateSOP(context.Context, int64, SOPInput) error
	DeleteSOP(context.Context, int64) error
	CopySOP(context.Context, int64) (int64, error)
}
