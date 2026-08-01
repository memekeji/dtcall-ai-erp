package productionscheduling

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func date(value string) time.Time {
	parsed, err := time.Parse(time.RFC3339, value)
	if err != nil {
		panic(err)
	}
	return parsed
}

func sampleTasks() []Task {
	return []Task{
		{ID: 1, Code: "T-1", Name: "普通任务", PlanID: 1, Priority: 3, Quantity: 100, StandardHours: 2, EquipmentID: 1, EquipmentName: "设备A", ProcedureID: 1, ProcedureName: "切削", PlanStart: date("2026-08-01T08:00:00Z"), DueDate: date("2026-08-05T00:00:00Z")},
		{ID: 2, Code: "T-2", Name: "紧急任务", PlanID: 2, Priority: 1, Quantity: 100, StandardHours: 1, EquipmentID: 2, EquipmentName: "设备B", ProcedureID: 2, ProcedureName: "装配", PlanStart: date("2026-08-01T08:00:00Z"), DueDate: date("2026-08-02T00:00:00Z")},
		{ID: 3, Code: "T-3", Name: "短任务", PlanID: 3, Priority: 2, Quantity: 50, StandardHours: 1, EquipmentID: 1, EquipmentName: "设备A", ProcedureID: 1, ProcedureName: "切削", PlanStart: date("2026-08-01T08:00:00Z"), DueDate: date("2026-08-06T00:00:00Z")},
	}
}

func TestOptimizeOrdersTasksByStrategyAndProducesNonOverlappingSchedule(t *testing.T) {
	start := date("2026-08-01T08:00:00Z")
	result := Optimize(sampleTasks(), start, start.Add(24*time.Hour), "edd")
	if len(result.ScheduledTasks) != 3 {
		t.Fatalf("scheduled %d tasks", len(result.ScheduledTasks))
	}
	if result.ScheduledTasks[0].TaskID != 2 {
		t.Fatalf("EDD should schedule earliest due task first: %#v", result.ScheduledTasks)
	}
	for index := 1; index < len(result.ScheduledTasks); index++ {
		if result.ScheduledTasks[index].ScheduledStart.Before(result.ScheduledTasks[index-1].ScheduledEnd) {
			t.Fatal("scheduled work overlaps")
		}
	}
	priority := Optimize(sampleTasks(), start, start.Add(24*time.Hour), "priority")
	if priority.ScheduledTasks[0].TaskID != 2 {
		t.Fatal("priority strategy must schedule priority 1 task first")
	}
}

func TestBottleneckSimulationGanttAndDeliveryPrediction(t *testing.T) {
	tasks := sampleTasks()
	analysis := Bottlenecks(tasks, date("2026-08-01T00:00:00Z"), date("2026-08-31T23:59:59Z"))
	if len(analysis.Equipment) != 2 || analysis.Equipment[0].EquipmentID != 1 {
		t.Fatalf("expected equipment A bottleneck first: %#v", analysis.Equipment)
	}
	simulation := Simulate(1, tasks, date("2026-08-01T08:00:00Z"))
	if simulation.PlanID != 1 || len(simulation.ScheduledTasks) != 1 {
		t.Fatalf("unexpected simulation: %#v", simulation)
	}
	if len(Gantt(tasks)) != 3 {
		t.Fatal("gantt should expose each task")
	}
	prediction := PredictDelivery(1, tasks, date("2026-08-01T08:00:00Z"))
	if prediction.PlanID != 1 || prediction.PredictedDate == "" || prediction.Status != "on_time" {
		t.Fatalf("unexpected delivery prediction: %#v", prediction)
	}
}

type schedulingStore struct{}

func (schedulingStore) Pending(context.Context, Filter) ([]Task, error) { return sampleTasks(), nil }

func TestHandlerExposesLegacySchedulingAndDeliveryEndpoints(t *testing.T) {
	mux := http.NewServeMux()
	NewHandler(schedulingStore{}).Register(mux)
	for _, path := range []string{
		"/production/api/scheduling/optimize/?strategy=edd&start_date=2026-08-01&end_date=2026-08-03",
		"/production/api/scheduling/bottleneck/?start_date=2026-08-01&end_date=2026-08-31",
		"/production/api/scheduling/simulation/1/?start_date=2026-08-01",
		"/production/api/scheduling/gantt/?start_date=2026-08-01&end_date=2026-08-31",
		"/production/api/delivery/prediction/1/?start_date=2026-08-01",
	} {
		recorder := httptest.NewRecorder()
		mux.ServeHTTP(recorder, httptest.NewRequest(http.MethodGet, path, nil))
		if recorder.Code != http.StatusOK || !strings.Contains(recorder.Body.String(), `"code":0`) {
			t.Fatalf("%s: %d %s", path, recorder.Code, recorder.Body.String())
		}
	}
}
