-- Composite index used by the deterministic resource scheduling and gantt queries.
ALTER TABLE production_task
  ADD KEY idx_production_task_schedule_window (status, plan_start_time, plan_end_time, equipment_id, procedure_id);
