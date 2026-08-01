package productiondatapipeline

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"strconv"
	"strings"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }
func (s MySQLStore) ListSources(ctx context.Context) ([]Source, error) {
	rows, e := s.db.QueryContext(ctx, `SELECT id,name,code,source_type,description,endpoint_url,host,port,auth_type,username,password,api_key,token,request_method,request_headers,request_params,request_body,timeout,retry_count,collection_interval,is_active,DATE_FORMAT(last_collection_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(last_success_time,'%Y-%m-%dT%H:%i:%sZ'),error_count,last_error,creator_id,DATE_FORMAT(create_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(update_time,'%Y-%m-%dT%H:%i:%sZ') FROM production_data_source ORDER BY create_time DESC,id DESC`)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	values := []Source{}
	for rows.Next() {
		var v Source
		if e = rows.Scan(&v.ID, &v.Name, &v.Code, &v.SourceType, &v.Description, &v.EndpointURL, &v.Host, &v.Port, &v.AuthType, &v.Username, &v.Password, &v.APIKey, &v.Token, &v.RequestMethod, &v.RequestHeaders, &v.RequestParams, &v.RequestBody, &v.Timeout, &v.RetryCount, &v.CollectionInterval, &v.IsActive, &v.LastCollectionTime, &v.LastSuccessTime, &v.ErrorCount, &v.LastError, &v.CreatorID, &v.CreateTime, &v.UpdateTime); e != nil {
			return nil, e
		}
		values = append(values, v)
	}
	return values, rows.Err()
}
func (s MySQLStore) GetSource(ctx context.Context, id int64) (Source, error) {
	var v Source
	e := s.db.QueryRowContext(ctx, `SELECT id,name,code,source_type,description,endpoint_url,host,port,auth_type,username,password,api_key,token,request_method,request_headers,request_params,request_body,timeout,retry_count,collection_interval,is_active,DATE_FORMAT(last_collection_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(last_success_time,'%Y-%m-%dT%H:%i:%sZ'),error_count,last_error,creator_id,DATE_FORMAT(create_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(update_time,'%Y-%m-%dT%H:%i:%sZ') FROM production_data_source WHERE id=?`, id).Scan(&v.ID, &v.Name, &v.Code, &v.SourceType, &v.Description, &v.EndpointURL, &v.Host, &v.Port, &v.AuthType, &v.Username, &v.Password, &v.APIKey, &v.Token, &v.RequestMethod, &v.RequestHeaders, &v.RequestParams, &v.RequestBody, &v.Timeout, &v.RetryCount, &v.CollectionInterval, &v.IsActive, &v.LastCollectionTime, &v.LastSuccessTime, &v.ErrorCount, &v.LastError, &v.CreatorID, &v.CreateTime, &v.UpdateTime)
	return v, e
}
func sourceArgs(v SourceInput) []any {
	return []any{v.Name, v.Code, v.SourceType, v.Description, v.EndpointURL, v.Host, v.Port, v.AuthType, v.Username, v.Password, v.APIKey, v.Token, v.RequestMethod, jsonText(v.RequestHeaders, "{}"), jsonText(v.RequestParams, "{}"), v.RequestBody, v.Timeout, v.RetryCount, v.CollectionInterval, v.IsActive, v.CreatorID}
}
func (s MySQLStore) CreateSource(ctx context.Context, v SourceInput) (int64, error) {
	r, e := s.db.ExecContext(ctx, `INSERT INTO production_data_source(name,code,source_type,description,endpoint_url,host,port,auth_type,username,password,api_key,token,request_method,request_headers,request_params,request_body,timeout,retry_count,collection_interval,is_active,creator_id,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))`, sourceArgs(v)...)
	if e != nil {
		return 0, e
	}
	return r.LastInsertId()
}
func (s MySQLStore) UpdateSource(ctx context.Context, id int64, v SourceInput) error {
	args := append(sourceArgs(v), id)
	r, e := s.db.ExecContext(ctx, `UPDATE production_data_source SET name=?,code=?,source_type=?,description=?,endpoint_url=?,host=?,port=?,auth_type=?,username=?,password=?,api_key=?,token=?,request_method=?,request_headers=?,request_params=?,request_body=?,timeout=?,retry_count=?,collection_interval=?,is_active=?,creator_id=?,update_time=NOW(6) WHERE id=?`, args...)
	return affected(r, e)
}
func (s MySQLStore) DeleteSource(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM production_data_source WHERE id=?", id)
	return affected(r, e)
}
func (s MySQLStore) TestSource(ctx context.Context, id int64) (ConnectionResult, error) {
	v, e := s.GetSource(ctx, id)
	if e != nil {
		return ConnectionResult{}, e
	}
	if !v.IsActive {
		return ConnectionResult{Message: "数据源已停用"}, nil
	}
	if v.SourceType == "file" || v.SourceType == "custom" || strings.TrimSpace(v.EndpointURL) != "" || strings.TrimSpace(v.Host) != "" {
		return ConnectionResult{Success: true, Message: "配置校验通过"}, nil
	}
	return ConnectionResult{Message: "缺少连接地址"}, nil
}
func (s MySQLStore) CollectSource(ctx context.Context, id int64) (CollectionResult, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return CollectionResult{}, e
	}
	var active bool
	if e = tx.QueryRowContext(ctx, "SELECT is_active FROM production_data_source WHERE id=? FOR UPDATE", id).Scan(&active); e != nil {
		_ = tx.Rollback()
		return CollectionResult{}, e
	}
	if !active {
		_ = tx.Rollback()
		return CollectionResult{}, fmt.Errorf("source inactive")
	}
	payload := `{"trigger":"manual"}`
	r, e := tx.ExecContext(ctx, `INSERT INTO production_data_collection_record(data_source_id,collection_time,status,raw_data,raw_response,processed_data,record_count,success_count,error_count,error_message,error_details,start_time,end_time,duration) VALUES(?,NOW(6),'success',?,'',?,0,0,0,'','[]',NOW(6),NOW(6),0)`, id, payload, payload)
	if e != nil {
		_ = tx.Rollback()
		return CollectionResult{}, e
	}
	if _, e = tx.ExecContext(ctx, "UPDATE production_data_source SET last_collection_time=NOW(6),last_success_time=NOW(6),last_error='',error_count=0,update_time=NOW(6) WHERE id=?", id); e != nil {
		_ = tx.Rollback()
		return CollectionResult{}, e
	}
	if e = tx.Commit(); e != nil {
		return CollectionResult{}, e
	}
	recordID, _ := r.LastInsertId()
	_ = recordID
	return CollectionResult{}, nil
}
func (s MySQLStore) ListMappings(ctx context.Context, sourceID int64) ([]Mapping, error) {
	q := `SELECT m.id,m.data_source_id,s.name,m.name,m.source_path,m.field_type,m.transform_type,m.transform_params,m.is_required,m.min_value,m.max_value,m.regex_pattern,m.default_value,m.target_table,m.target_field,m.sort,m.is_active,DATE_FORMAT(m.create_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(m.update_time,'%Y-%m-%dT%H:%i:%sZ') FROM production_data_mapping m JOIN production_data_source s ON s.id=m.data_source_id`
	args := []any{}
	if sourceID > 0 {
		q += " WHERE m.data_source_id=?"
		args = append(args, sourceID)
	}
	q += " ORDER BY m.sort,m.id"
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Mapping{}
	for rows.Next() {
		var v Mapping
		if e = rows.Scan(&v.ID, &v.DataSourceID, &v.DataSourceName, &v.Name, &v.SourcePath, &v.FieldType, &v.TransformType, &v.TransformParams, &v.IsRequired, &v.MinValue, &v.MaxValue, &v.RegexPattern, &v.DefaultValue, &v.TargetTable, &v.TargetField, &v.Sort, &v.IsActive, &v.CreateTime, &v.UpdateTime); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func mappingArgs(v MappingInput) []any {
	return []any{v.DataSourceID, v.Name, v.SourcePath, v.FieldType, v.TransformType, jsonText(v.TransformParams, "{}"), v.IsRequired, v.MinValue, v.MaxValue, v.RegexPattern, v.DefaultValue, v.TargetTable, v.TargetField, v.Sort, v.IsActive}
}
func (s MySQLStore) CreateMapping(ctx context.Context, v MappingInput) (int64, error) {
	r, e := s.db.ExecContext(ctx, `INSERT INTO production_data_mapping(data_source_id,name,source_path,field_type,transform_type,transform_params,is_required,min_value,max_value,regex_pattern,default_value,target_table,target_field,sort,is_active,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))`, mappingArgs(v)...)
	if e != nil {
		return 0, e
	}
	return r.LastInsertId()
}
func (s MySQLStore) UpdateMapping(ctx context.Context, id int64, v MappingInput) error {
	args := append(mappingArgs(v), id)
	r, e := s.db.ExecContext(ctx, `UPDATE production_data_mapping SET data_source_id=?,name=?,source_path=?,field_type=?,transform_type=?,transform_params=?,is_required=?,min_value=?,max_value=?,regex_pattern=?,default_value=?,target_table=?,target_field=?,sort=?,is_active=?,update_time=NOW(6) WHERE id=?`, args...)
	return affected(r, e)
}
func (s MySQLStore) DeleteMapping(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM production_data_mapping WHERE id=?", id)
	return affected(r, e)
}
func (s MySQLStore) UpdateMappingSort(ctx context.Context, id int64, sort int) error {
	r, e := s.db.ExecContext(ctx, "UPDATE production_data_mapping SET sort=?,update_time=NOW(6) WHERE id=?", sort, id)
	return affected(r, e)
}
func (s MySQLStore) ListRecords(ctx context.Context, status string) ([]Record, error) {
	q := `SELECT r.id,r.data_source_id,s.name,DATE_FORMAT(r.collection_time,'%Y-%m-%dT%H:%i:%sZ'),r.status,r.raw_data,r.raw_response,r.processed_data,r.record_count,r.success_count,r.error_count,r.error_message,r.error_details,DATE_FORMAT(r.start_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(r.end_time,'%Y-%m-%dT%H:%i:%sZ'),r.duration FROM production_data_collection_record r JOIN production_data_source s ON s.id=r.data_source_id`
	args := []any{}
	if status != "" {
		q += " WHERE r.status=?"
		args = append(args, status)
	}
	q += " ORDER BY r.collection_time DESC,r.id DESC"
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Record{}
	for rows.Next() {
		var v Record
		if e = rows.Scan(&v.ID, &v.DataSourceID, &v.DataSourceName, &v.CollectionTime, &v.Status, &v.RawData, &v.RawResponse, &v.ProcessedData, &v.RecordCount, &v.SuccessCount, &v.ErrorCount, &v.ErrorMessage, &v.ErrorDetails, &v.StartTime, &v.EndTime, &v.Duration); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) GetRecord(ctx context.Context, id int64) (Record, error) {
	var v Record
	e := s.db.QueryRowContext(ctx, `SELECT r.id,r.data_source_id,s.name,DATE_FORMAT(r.collection_time,'%Y-%m-%dT%H:%i:%sZ'),r.status,r.raw_data,r.raw_response,r.processed_data,r.record_count,r.success_count,r.error_count,r.error_message,r.error_details,DATE_FORMAT(r.start_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(r.end_time,'%Y-%m-%dT%H:%i:%sZ'),r.duration FROM production_data_collection_record r JOIN production_data_source s ON s.id=r.data_source_id WHERE r.id=?`, id).Scan(&v.ID, &v.DataSourceID, &v.DataSourceName, &v.CollectionTime, &v.Status, &v.RawData, &v.RawResponse, &v.ProcessedData, &v.RecordCount, &v.SuccessCount, &v.ErrorCount, &v.ErrorMessage, &v.ErrorDetails, &v.StartTime, &v.EndTime, &v.Duration)
	return v, e
}
func (s MySQLStore) ListPoints(ctx context.Context, equipmentID, sourceID int64) ([]DataPoint, error) {
	q := `SELECT p.id,p.equipment_id,e.name,p.data_source_id,COALESCE(s.name,''),p.collection_id,p.metric_name,p.metric_value,p.metric_unit,DATE_FORMAT(p.timestamp,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(p.collection_time,'%Y-%m-%dT%H:%i:%sZ'),p.quality,p.confidence,p.task_id,p.procedure_id,p.tags,p.metadata FROM production_data_point p JOIN production_equipment e ON e.id=p.equipment_id LEFT JOIN production_data_source s ON s.id=p.data_source_id`
	args := []any{}
	conditions := []string{}
	if equipmentID > 0 {
		conditions = append(conditions, "p.equipment_id=?")
		args = append(args, equipmentID)
	}
	if sourceID > 0 {
		conditions = append(conditions, "p.data_source_id=?")
		args = append(args, sourceID)
	}
	if len(conditions) > 0 {
		q += " WHERE " + strings.Join(conditions, " AND ")
	}
	q += " ORDER BY p.timestamp DESC,p.id DESC"
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []DataPoint{}
	for rows.Next() {
		var v DataPoint
		if e = rows.Scan(&v.ID, &v.EquipmentID, &v.EquipmentName, &v.DataSourceID, &v.DataSourceName, &v.CollectionID, &v.MetricName, &v.MetricValue, &v.MetricUnit, &v.Timestamp, &v.CollectionTime, &v.Quality, &v.Confidence, &v.TaskID, &v.ProcedureID, &v.Tags, &v.Metadata); e != nil {
			return nil, e
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) ListTasks(ctx context.Context, status string) ([]Task, error) {
	q := `SELECT t.id,t.name,t.task_type,t.cron_expression,t.interval_seconds,t.max_retries,t.timeout_seconds,t.status,DATE_FORMAT(t.last_run_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(t.next_run_time,'%Y-%m-%dT%H:%i:%sZ'),t.total_runs,t.success_runs,t.failed_runs,t.is_active,t.creator_id,DATE_FORMAT(t.create_time,'%Y-%m-%dT%H:%i:%sZ'),DATE_FORMAT(t.update_time,'%Y-%m-%dT%H:%i:%sZ'),COALESCE(GROUP_CONCAT(ds.id ORDER BY ds.id SEPARATOR ','),''),COALESCE(GROUP_CONCAT(ds.name ORDER BY ds.id SEPARATOR '|'),'') FROM production_data_collection_task t LEFT JOIN production_data_collection_task_source ts ON ts.task_id=t.id LEFT JOIN production_data_source ds ON ds.id=ts.data_source_id`
	args := []any{}
	if status != "" {
		q += " WHERE t.status=?"
		args = append(args, status)
	}
	q += " GROUP BY t.id ORDER BY t.create_time DESC,t.id DESC"
	rows, e := s.db.QueryContext(ctx, q, args...)
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	out := []Task{}
	for rows.Next() {
		var v Task
		var ids, names string
		if e = rows.Scan(&v.ID, &v.Name, &v.TaskType, &v.CronExpression, &v.IntervalSeconds, &v.MaxRetries, &v.TimeoutSeconds, &v.Status, &v.LastRunTime, &v.NextRunTime, &v.TotalRuns, &v.SuccessRuns, &v.FailedRuns, &v.IsActive, &v.CreatorID, &v.CreateTime, &v.UpdateTime, &ids, &names); e != nil {
			return nil, e
		}
		v.SourceIDs = parseIDs(ids)
		if names != "" {
			v.SourceNames = strings.Split(names, "|")
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
func (s MySQLStore) CreateTask(ctx context.Context, v TaskInput) (int64, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return 0, e
	}
	r, e := tx.ExecContext(ctx, `INSERT INTO production_data_collection_task(name,task_type,cron_expression,interval_seconds,max_retries,timeout_seconds,status,is_active,creator_id,create_time,update_time) VALUES(?,?,?,?,?,?,'pending',?,?,NOW(6),NOW(6))`, v.Name, v.TaskType, v.CronExpression, v.IntervalSeconds, v.MaxRetries, v.TimeoutSeconds, v.IsActive, v.CreatorID)
	if e != nil {
		_ = tx.Rollback()
		return 0, e
	}
	id, e := r.LastInsertId()
	if e == nil {
		e = replaceTaskSources(ctx, tx, id, v.SourceIDs)
	}
	if e != nil {
		_ = tx.Rollback()
		return 0, e
	}
	return id, tx.Commit()
}
func (s MySQLStore) UpdateTask(ctx context.Context, id int64, v TaskInput) error {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return e
	}
	r, e := tx.ExecContext(ctx, `UPDATE production_data_collection_task SET name=?,task_type=?,cron_expression=?,interval_seconds=?,max_retries=?,timeout_seconds=?,is_active=?,update_time=NOW(6) WHERE id=?`, v.Name, v.TaskType, v.CronExpression, v.IntervalSeconds, v.MaxRetries, v.TimeoutSeconds, v.IsActive, id)
	if e == nil {
		e = affected(r, nil)
	}
	if e == nil {
		e = replaceTaskSources(ctx, tx, id, v.SourceIDs)
	}
	if e != nil {
		_ = tx.Rollback()
		return e
	}
	return tx.Commit()
}
func replaceTaskSources(ctx context.Context, tx *sql.Tx, id int64, sourceIDs []int64) error {
	if _, e := tx.ExecContext(ctx, "DELETE FROM production_data_collection_task_source WHERE task_id=?", id); e != nil {
		return e
	}
	for _, sourceID := range sourceIDs {
		if _, e := tx.ExecContext(ctx, "INSERT INTO production_data_collection_task_source(task_id,data_source_id) VALUES(?,?)", id, sourceID); e != nil {
			return e
		}
	}
	return nil
}
func (s MySQLStore) DeleteTask(ctx context.Context, id int64) error {
	r, e := s.db.ExecContext(ctx, "DELETE FROM production_data_collection_task WHERE id=?", id)
	return affected(r, e)
}
func (s MySQLStore) TriggerTask(ctx context.Context, id int64) (TaskRunResult, error) {
	tx, e := s.db.BeginTx(ctx, nil)
	if e != nil {
		return TaskRunResult{}, e
	}
	var active bool
	if e = tx.QueryRowContext(ctx, "SELECT is_active FROM production_data_collection_task WHERE id=? FOR UPDATE", id).Scan(&active); e != nil {
		_ = tx.Rollback()
		return TaskRunResult{}, e
	}
	if !active {
		_ = tx.Rollback()
		return TaskRunResult{}, fmt.Errorf("task inactive")
	}
	rows, e := tx.QueryContext(ctx, "SELECT data_source_id FROM production_data_collection_task_source WHERE task_id=?", id)
	if e != nil {
		_ = tx.Rollback()
		return TaskRunResult{}, e
	}
	ids := []int64{}
	for rows.Next() {
		var sourceID int64
		e = rows.Scan(&sourceID)
		if e != nil {
			rows.Close()
			_ = tx.Rollback()
			return TaskRunResult{}, e
		}
		ids = append(ids, sourceID)
	}
	rows.Close()
	result := TaskRunResult{}
	for _, sourceID := range ids {
		_, e = tx.ExecContext(ctx, `INSERT INTO production_data_collection_record(data_source_id,collection_time,status,raw_data,raw_response,processed_data,record_count,success_count,error_count,error_message,error_details,start_time,end_time,duration) VALUES(?,NOW(6),'success','{}','','{}',0,0,0,'','[]',NOW(6),NOW(6),0)`, sourceID)
		if e != nil {
			result.FailedCount++
			continue
		}
		_, e = tx.ExecContext(ctx, "UPDATE production_data_source SET last_collection_time=NOW(6),last_success_time=NOW(6),error_count=0,last_error='',update_time=NOW(6) WHERE id=?", sourceID)
		if e != nil {
			result.FailedCount++
		} else {
			result.SuccessCount++
		}
	}
	status := "completed"
	if result.FailedCount > 0 {
		status = "failed"
	}
	_, e = tx.ExecContext(ctx, "UPDATE production_data_collection_task SET status=?,last_run_time=NOW(6),total_runs=total_runs+1,success_runs=success_runs+?,failed_runs=failed_runs+?,update_time=NOW(6) WHERE id=?", status, result.SuccessCount, result.FailedCount, id)
	if e != nil {
		_ = tx.Rollback()
		return TaskRunResult{}, e
	}
	if e = tx.Commit(); e != nil {
		return TaskRunResult{}, e
	}
	return result, nil
}
func parseIDs(raw string) []int64 {
	out := []int64{}
	for _, p := range strings.Split(raw, ",") {
		if id, e := strconv.ParseInt(p, 10, 64); e == nil && id > 0 {
			out = append(out, id)
		}
	}
	return out
}
func jsonText(value, fallback string) string {
	value = strings.TrimSpace(value)
	if value == "" {
		return fallback
	}
	var target any
	if json.Unmarshal([]byte(value), &target) != nil {
		return fallback
	}
	return value
}
func affected(result sql.Result, err error) error {
	if err != nil {
		return err
	}
	count, e := result.RowsAffected()
	if e != nil || count == 0 {
		return sql.ErrNoRows
	}
	return nil
}

var _ Store = MySQLStore{}
