package productiondatapipeline

import "context"

type Source struct {
	ID                 int64  `json:"id"`
	Name               string `json:"name"`
	Code               string `json:"code"`
	SourceType         string `json:"source_type"`
	Description        string `json:"description"`
	EndpointURL        string `json:"endpoint_url"`
	Host               string `json:"host"`
	Port               *int   `json:"port"`
	AuthType           string `json:"auth_type"`
	Username           string `json:"username"`
	Password           string `json:"password"`
	APIKey             string `json:"api_key"`
	Token              string `json:"token"`
	RequestMethod      string `json:"request_method"`
	RequestHeaders     string `json:"request_headers"`
	RequestParams      string `json:"request_params"`
	RequestBody        string `json:"request_body"`
	Timeout            int    `json:"timeout"`
	RetryCount         int    `json:"retry_count"`
	CollectionInterval int    `json:"collection_interval"`
	IsActive           bool   `json:"is_active"`
	LastCollectionTime string `json:"last_collection_time"`
	LastSuccessTime    string `json:"last_success_time"`
	ErrorCount         int    `json:"error_count"`
	LastError          string `json:"last_error"`
	CreatorID          *int64 `json:"creator_id"`
	CreateTime         string `json:"create_time"`
	UpdateTime         string `json:"update_time"`
}
type SourceInput struct {
	Name               string `json:"name"`
	Code               string `json:"code"`
	SourceType         string `json:"source_type"`
	Description        string `json:"description"`
	EndpointURL        string `json:"endpoint_url"`
	Host               string `json:"host"`
	Port               *int   `json:"port"`
	AuthType           string `json:"auth_type"`
	Username           string `json:"username"`
	Password           string `json:"password"`
	APIKey             string `json:"api_key"`
	Token              string `json:"token"`
	RequestMethod      string `json:"request_method"`
	RequestHeaders     string `json:"request_headers"`
	RequestParams      string `json:"request_params"`
	RequestBody        string `json:"request_body"`
	Timeout            int    `json:"timeout"`
	RetryCount         int    `json:"retry_count"`
	CollectionInterval int    `json:"collection_interval"`
	IsActive           bool   `json:"is_active"`
	CreatorID          *int64 `json:"creator_id"`
}

type Mapping struct {
	ID              int64    `json:"id"`
	DataSourceID    int64    `json:"data_source_id"`
	DataSourceName  string   `json:"data_source_name"`
	Name            string   `json:"name"`
	SourcePath      string   `json:"source_path"`
	FieldType       string   `json:"field_type"`
	TransformType   string   `json:"transform_type"`
	TransformParams string   `json:"transform_params"`
	IsRequired      bool     `json:"is_required"`
	MinValue        *float64 `json:"min_value"`
	MaxValue        *float64 `json:"max_value"`
	RegexPattern    string   `json:"regex_pattern"`
	DefaultValue    string   `json:"default_value"`
	TargetTable     string   `json:"target_table"`
	TargetField     string   `json:"target_field"`
	Sort            int      `json:"sort"`
	IsActive        bool     `json:"is_active"`
	CreateTime      string   `json:"create_time"`
	UpdateTime      string   `json:"update_time"`
}
type MappingInput struct {
	DataSourceID    int64    `json:"data_source_id"`
	Name            string   `json:"name"`
	SourcePath      string   `json:"source_path"`
	FieldType       string   `json:"field_type"`
	TransformType   string   `json:"transform_type"`
	TransformParams string   `json:"transform_params"`
	IsRequired      bool     `json:"is_required"`
	MinValue        *float64 `json:"min_value"`
	MaxValue        *float64 `json:"max_value"`
	RegexPattern    string   `json:"regex_pattern"`
	DefaultValue    string   `json:"default_value"`
	TargetTable     string   `json:"target_table"`
	TargetField     string   `json:"target_field"`
	Sort            int      `json:"sort"`
	IsActive        bool     `json:"is_active"`
}

type Record struct {
	ID             int64    `json:"id"`
	DataSourceID   int64    `json:"data_source_id"`
	DataSourceName string   `json:"data_source_name"`
	CollectionTime string   `json:"collection_time"`
	Status         string   `json:"status"`
	RawData        string   `json:"raw_data"`
	RawResponse    string   `json:"raw_response"`
	ProcessedData  string   `json:"processed_data"`
	RecordCount    int      `json:"record_count"`
	SuccessCount   int      `json:"success_count"`
	ErrorCount     int      `json:"error_count"`
	ErrorMessage   string   `json:"error_message"`
	ErrorDetails   string   `json:"error_details"`
	StartTime      string   `json:"start_time"`
	EndTime        string   `json:"end_time"`
	Duration       *float64 `json:"duration"`
}
type DataPoint struct {
	ID             int64   `json:"id"`
	EquipmentID    int64   `json:"equipment_id"`
	EquipmentName  string  `json:"equipment_name"`
	DataSourceID   *int64  `json:"data_source_id"`
	DataSourceName string  `json:"data_source_name"`
	CollectionID   *int64  `json:"collection_id"`
	MetricName     string  `json:"metric_name"`
	MetricValue    string  `json:"metric_value"`
	MetricUnit     string  `json:"metric_unit"`
	Timestamp      string  `json:"timestamp"`
	CollectionTime string  `json:"collection_time"`
	Quality        string  `json:"quality"`
	Confidence     float64 `json:"confidence"`
	TaskID         *int64  `json:"task_id"`
	ProcedureID    *int64  `json:"procedure_id"`
	Tags           string  `json:"tags"`
	Metadata       string  `json:"metadata"`
}

type Task struct {
	ID              int64    `json:"id"`
	Name            string   `json:"name"`
	TaskType        string   `json:"task_type"`
	SourceIDs       []int64  `json:"source_ids"`
	SourceNames     []string `json:"source_names"`
	CronExpression  string   `json:"cron_expression"`
	IntervalSeconds *int     `json:"interval_seconds"`
	MaxRetries      int      `json:"max_retries"`
	TimeoutSeconds  int      `json:"timeout_seconds"`
	Status          string   `json:"status"`
	LastRunTime     string   `json:"last_run_time"`
	NextRunTime     string   `json:"next_run_time"`
	TotalRuns       int      `json:"total_runs"`
	SuccessRuns     int      `json:"success_runs"`
	FailedRuns      int      `json:"failed_runs"`
	IsActive        bool     `json:"is_active"`
	CreatorID       *int64   `json:"creator_id"`
	CreateTime      string   `json:"create_time"`
	UpdateTime      string   `json:"update_time"`
}
type TaskInput struct {
	Name            string  `json:"name"`
	TaskType        string  `json:"task_type"`
	SourceIDs       []int64 `json:"source_ids"`
	CronExpression  string  `json:"cron_expression"`
	IntervalSeconds *int    `json:"interval_seconds"`
	MaxRetries      int     `json:"max_retries"`
	TimeoutSeconds  int     `json:"timeout_seconds"`
	IsActive        bool    `json:"is_active"`
	CreatorID       *int64  `json:"creator_id"`
}
type ConnectionResult struct {
	Success bool   `json:"success"`
	Message string `json:"message"`
}
type CollectionResult struct {
	RecordCount  int `json:"record_count"`
	SuccessCount int `json:"success_count"`
	ErrorCount   int `json:"error_count"`
}
type TaskRunResult struct {
	SuccessCount int `json:"success_count"`
	FailedCount  int `json:"failed_count"`
}

type Store interface {
	ListSources(context.Context) ([]Source, error)
	GetSource(context.Context, int64) (Source, error)
	CreateSource(context.Context, SourceInput) (int64, error)
	UpdateSource(context.Context, int64, SourceInput) error
	DeleteSource(context.Context, int64) error
	TestSource(context.Context, int64) (ConnectionResult, error)
	CollectSource(context.Context, int64) (CollectionResult, error)
	ListMappings(context.Context, int64) ([]Mapping, error)
	CreateMapping(context.Context, MappingInput) (int64, error)
	UpdateMapping(context.Context, int64, MappingInput) error
	DeleteMapping(context.Context, int64) error
	UpdateMappingSort(context.Context, int64, int) error
	ListRecords(context.Context, string) ([]Record, error)
	GetRecord(context.Context, int64) (Record, error)
	ListPoints(context.Context, int64, int64) ([]DataPoint, error)
	ListTasks(context.Context, string) ([]Task, error)
	CreateTask(context.Context, TaskInput) (int64, error)
	UpdateTask(context.Context, int64, TaskInput) error
	DeleteTask(context.Context, int64) error
	TriggerTask(context.Context, int64) (TaskRunResult, error)
}
