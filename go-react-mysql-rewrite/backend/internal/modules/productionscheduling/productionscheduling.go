// Package productionscheduling exposes deterministic, explainable production scheduling.
package productionscheduling

import (
	"context"
	"sort"
	"time"
)

type Filter struct {
	Start time.Time
	End   time.Time
}

type Task struct {
	ID             int64     `json:"id"`
	PlanID         int64     `json:"plan_id"`
	Name           string    `json:"name"`
	Code           string    `json:"code"`
	Priority       int       `json:"priority"`
	Quantity       float64   `json:"quantity"`
	StandardHours  float64   `json:"standard_hours"`
	EquipmentID    int64     `json:"equipment_id"`
	EquipmentName  string    `json:"equipment_name"`
	ProcedureID    int64     `json:"procedure_id"`
	ProcedureName  string    `json:"procedure_name"`
	PlanStart      time.Time `json:"plan_start"`
	PlanEnd        time.Time `json:"plan_end"`
	DueDate        time.Time `json:"due_date"`
	Status         int       `json:"status"`
	CompletedRatio float64   `json:"completed_ratio"`
}

type ScheduledTask struct {
	TaskID         int64     `json:"task_id"`
	PlanID         int64     `json:"plan_id"`
	TaskName       string    `json:"task_name"`
	TaskCode       string    `json:"task_code"`
	ScheduledStart time.Time `json:"scheduled_start"`
	ScheduledEnd   time.Time `json:"scheduled_end"`
	DurationHours  float64   `json:"duration_hours"`
	EquipmentID    int64     `json:"equipment_id"`
	EquipmentName  string    `json:"equipment_name"`
	Priority       int       `json:"priority"`
	Quantity       float64   `json:"quantity"`
	Status         int       `json:"status"`
}

type ScheduleResult struct {
	Strategy       string          `json:"strategy"`
	ScheduledTasks []ScheduledTask `json:"scheduled_tasks"`
	Unscheduled    []Task          `json:"unscheduled_tasks"`
	StartTime      time.Time       `json:"start_time"`
	EndTime        time.Time       `json:"end_time"`
	Score          float64         `json:"optimization_score"`
	Message        string          `json:"message"`
}

type Bottleneck struct {
	EquipmentID     int64   `json:"equipment_id,omitempty"`
	EquipmentName   string  `json:"equipment_name,omitempty"`
	ProcedureID     int64   `json:"procedure_id,omitempty"`
	ProcedureName   string  `json:"procedure_name,omitempty"`
	TaskCount       int     `json:"task_count"`
	TotalHours      float64 `json:"total_hours"`
	UtilizationRate float64 `json:"utilization_rate"`
}

type BottleneckAnalysis struct {
	Equipment   []Bottleneck `json:"bottleneck_equipment"`
	Procedures  []Bottleneck `json:"bottleneck_procedures"`
	Suggestions []string     `json:"suggestions"`
}

type Simulation struct {
	PlanID              int64           `json:"plan_id"`
	ScheduledTasks      []ScheduledTask `json:"tasks"`
	TotalEstimatedTime  float64         `json:"total_estimated_time"`
	EstimatedCompletion time.Time       `json:"estimated_completion_date"`
	Feasibility         bool            `json:"feasibility"`
	Issues              []string        `json:"issues"`
}

type GanttTask struct {
	ID          int64     `json:"id"`
	Name        string    `json:"name"`
	Code        string    `json:"code"`
	Start       time.Time `json:"start"`
	End         time.Time `json:"end"`
	Progress    float64   `json:"progress"`
	Equipment   string    `json:"equipment"`
	StatusClass string    `json:"custom_class"`
}

type DeliveryPrediction struct {
	PlanID          int64    `json:"plan_id"`
	PredictedRate   float64  `json:"predicted_rate"`
	Confidence      float64  `json:"confidence"`
	PredictedDate   string   `json:"predicted_date"`
	Status          string   `json:"status"`
	Factors         []string `json:"factors"`
	Recommendations []string `json:"recommendations"`
}

type Store interface {
	Pending(context.Context, Filter) ([]Task, error)
}

func Optimize(tasks []Task, start, end time.Time, strategy string) ScheduleResult {
	ordered := append([]Task(nil), tasks...)
	sortTasks(ordered, strategy, start)
	result := ScheduleResult{Strategy: normalizedStrategy(strategy), StartTime: start, EndTime: end, ScheduledTasks: []ScheduledTask{}, Unscheduled: []Task{}}
	current := start
	for _, task := range ordered {
		duration := estimateDuration(task)
		finish := current.Add(time.Duration(duration * float64(time.Hour)))
		if !end.IsZero() && finish.After(end) {
			result.Unscheduled = append(result.Unscheduled, task)
			continue
		}
		result.ScheduledTasks = append(result.ScheduledTasks, scheduled(task, current, finish))
		current = finish
	}
	result.Score = optimizationScore(result.ScheduledTasks, tasks)
	if len(result.ScheduledTasks) == 0 {
		result.Message = "暂无可排程的任务"
	} else {
		result.Message = "排程完成，成功排程"
	}
	return result
}

func Bottlenecks(tasks []Task, _, _ time.Time) BottleneckAnalysis {
	byEquipment := map[int64]Bottleneck{}
	byProcedure := map[int64]Bottleneck{}
	for _, task := range tasks {
		duration := estimateDuration(task)
		if task.EquipmentID > 0 {
			item := byEquipment[task.EquipmentID]
			item.EquipmentID, item.EquipmentName = task.EquipmentID, task.EquipmentName
			item.TaskCount++
			item.TotalHours += duration
			byEquipment[task.EquipmentID] = item
		}
		if task.ProcedureID > 0 {
			item := byProcedure[task.ProcedureID]
			item.ProcedureID, item.ProcedureName = task.ProcedureID, task.ProcedureName
			item.TaskCount++
			item.TotalHours += duration
			byProcedure[task.ProcedureID] = item
		}
	}
	result := BottleneckAnalysis{Equipment: orderedBottlenecks(byEquipment), Procedures: orderedBottlenecks(byProcedure), Suggestions: []string{}}
	for index := range result.Equipment {
		result.Equipment[index].UtilizationRate = round(min(result.Equipment[index].TotalHours/160*100, 100))
	}
	if len(result.Equipment) > 3 {
		result.Equipment = result.Equipment[:3]
	}
	if len(result.Procedures) > 5 {
		result.Procedures = result.Procedures[:5]
	}
	if len(result.Equipment) > 0 && result.Equipment[0].UtilizationRate >= 80 {
		result.Suggestions = append(result.Suggestions, "建议为高负荷设备安排维护窗口或追加产能")
	}
	if len(result.Procedures) > 0 {
		result.Suggestions = append(result.Suggestions, "建议优先平衡任务数最多的工序")
	}
	return result
}

func Simulate(planID int64, tasks []Task, start time.Time) Simulation {
	planTasks := filterPlan(planID, tasks)
	result := Simulation{PlanID: planID, ScheduledTasks: []ScheduledTask{}, Feasibility: true, Issues: []string{}}
	if len(planTasks) == 0 {
		result.Feasibility = false
		result.Issues = append(result.Issues, "该计划暂无待执行的任务")
		return result
	}
	schedule := Optimize(planTasks, start, time.Time{}, "fifo")
	result.ScheduledTasks = schedule.ScheduledTasks
	for _, task := range schedule.ScheduledTasks {
		result.TotalEstimatedTime += task.DurationHours
	}
	result.EstimatedCompletion = schedule.ScheduledTasks[len(schedule.ScheduledTasks)-1].ScheduledEnd
	if due := planTasks[0].DueDate; !due.IsZero() && dateAfter(result.EstimatedCompletion, due) {
		result.Feasibility = false
		result.Issues = append(result.Issues, "预计完成时间晚于计划交期")
	}
	return result
}

func Gantt(tasks []Task) []GanttTask {
	items := make([]GanttTask, 0, len(tasks))
	for _, task := range tasks {
		end := task.PlanEnd
		if end.IsZero() {
			end = task.PlanStart.Add(time.Duration(estimateDuration(task) * float64(time.Hour)))
		}
		items = append(items, GanttTask{ID: task.ID, Name: task.Name, Code: task.Code, Start: task.PlanStart, End: end, Progress: task.CompletedRatio, Equipment: equipmentName(task), StatusClass: statusClass(task.Status)})
	}
	sort.SliceStable(items, func(i, j int) bool { return items[i].Start.Before(items[j].Start) })
	return items
}

func PredictDelivery(planID int64, tasks []Task, now time.Time) DeliveryPrediction {
	planTasks := filterPlan(planID, tasks)
	result := DeliveryPrediction{PlanID: planID, Factors: []string{}, Recommendations: []string{}}
	if len(planTasks) == 0 {
		result.Status = "unknown"
		result.Recommendations = append(result.Recommendations, "计划暂无任务，无法预测交期")
		return result
	}
	simulation := Simulate(planID, planTasks, now)
	result.PredictedDate = simulation.EstimatedCompletion.Format(time.RFC3339)
	completed, running := 0, 0
	for _, task := range planTasks {
		if task.Status == 3 {
			completed++
		}
		if task.Status == 2 {
			running++
		}
	}
	result.PredictedRate = round(float64(completed)/float64(len(planTasks))*70 + float64(running)/float64(len(planTasks))*30)
	result.Confidence = round(min(55+float64(len(planTasks))*5, 90))
	due := planTasks[0].DueDate
	if due.IsZero() || !dateAfter(simulation.EstimatedCompletion, due) {
		result.Status = "on_time"
		result.Factors = append(result.Factors, "当前排程预计可按期完成")
	} else {
		result.Status = "delayed"
		result.Factors = append(result.Factors, "当前排程预计晚于计划交期")
		result.Recommendations = append(result.Recommendations, "建议优先安排关键路径任务或追加资源")
	}
	return result
}

func estimateDuration(task Task) float64 {
	base := task.StandardHours
	if base <= 0 {
		base = 1
	}
	quantity := task.Quantity / 100
	if quantity <= 0 {
		quantity = 1
	}
	value := base * quantity
	if value < .5 {
		return .5
	}
	return value
}
func scheduled(task Task, start, end time.Time) ScheduledTask {
	return ScheduledTask{TaskID: task.ID, PlanID: task.PlanID, TaskName: task.Name, TaskCode: task.Code, ScheduledStart: start, ScheduledEnd: end, DurationHours: estimateDuration(task), EquipmentID: task.EquipmentID, EquipmentName: equipmentName(task), Priority: task.Priority, Quantity: task.Quantity, Status: task.Status}
}
func equipmentName(task Task) string {
	if task.EquipmentName != "" {
		return task.EquipmentName
	}
	return "待分配"
}
func filterPlan(planID int64, tasks []Task) []Task {
	items := []Task{}
	for _, task := range tasks {
		if task.PlanID == planID {
			items = append(items, task)
		}
	}
	return items
}
func normalizedStrategy(strategy string) string {
	switch strategy {
	case "edd", "priority", "hybrid", "sjf", "fifo":
		return strategy
	default:
		return "fifo"
	}
}
func sortTasks(tasks []Task, strategy string, now time.Time) {
	sort.SliceStable(tasks, func(i, j int) bool {
		a, b := tasks[i], tasks[j]
		switch normalizedStrategy(strategy) {
		case "edd":
			return earlier(a.DueDate, b.DueDate, a.ID, b.ID)
		case "priority":
			if a.Priority != b.Priority {
				return a.Priority < b.Priority
			}
			return earlier(a.DueDate, b.DueDate, a.ID, b.ID)
		case "sjf":
			if estimateDuration(a) != estimateDuration(b) {
				return estimateDuration(a) < estimateDuration(b)
			}
			return a.ID < b.ID
		case "hybrid":
			scoreA, scoreB := hybridScore(a, now), hybridScore(b, now)
			if scoreA != scoreB {
				return scoreA > scoreB
			}
			return a.ID < b.ID
		default:
			return earlier(a.PlanStart, b.PlanStart, a.ID, b.ID)
		}
	})
}
func earlier(a, b time.Time, aid, bid int64) bool {
	if a.IsZero() {
		return false
	}
	if b.IsZero() || a.Before(b) {
		return true
	}
	if a.Equal(b) {
		return aid < bid
	}
	return false
}
func hybridScore(task Task, now time.Time) float64 {
	score := float64(5-task.Priority) * 10
	if task.DueDate.Before(now) {
		score += 50
	} else if task.DueDate.Sub(now) <= 72*time.Hour {
		score += 30
	} else if task.DueDate.Sub(now) <= 168*time.Hour {
		score += 20
	} else {
		score += 10
	}
	return score
}
func optimizationScore(scheduledTasks []ScheduledTask, all []Task) float64 {
	if len(scheduledTasks) == 0 {
		return 0
	}
	late := 0
	for _, task := range scheduledTasks {
		for _, original := range all {
			if original.ID == task.TaskID && !original.DueDate.IsZero() && dateAfter(task.ScheduledEnd, original.DueDate) {
				late++
			}
		}
	}
	score := 100 - float64(late)/float64(len(scheduledTasks))*30
	if len(scheduledTasks) < 10 {
		score -= float64(10-len(scheduledTasks)) * 2
	}
	return round(max(score, 0))
}
func orderedBottlenecks(items map[int64]Bottleneck) []Bottleneck {
	result := make([]Bottleneck, 0, len(items))
	for _, item := range items {
		result = append(result, item)
	}
	sort.Slice(result, func(i, j int) bool {
		if result[i].TotalHours == result[j].TotalHours {
			return result[i].TaskCount > result[j].TaskCount
		}
		return result[i].TotalHours > result[j].TotalHours
	})
	return result
}
func statusClass(status int) string {
	switch status {
	case 1:
		return "task-pending"
	case 2:
		return "task-running"
	case 3:
		return "task-completed"
	default:
		return "task-cancelled"
	}
}
func min(a, b float64) float64 {
	if a < b {
		return a
	}
	return b
}
func max(a, b float64) float64 {
	if a > b {
		return a
	}
	return b
}
func round(value float64) float64 { return float64(int(value*100+0.5)) / 100 }
func startOfDay(value time.Time) time.Time {
	return time.Date(value.Year(), value.Month(), value.Day(), 0, 0, 0, 0, value.Location())
}
func dateAfter(left, right time.Time) bool { return startOfDay(left).After(startOfDay(right)) }
