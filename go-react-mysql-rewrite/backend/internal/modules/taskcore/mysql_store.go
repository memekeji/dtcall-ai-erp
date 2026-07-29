package taskcore

import (
	"context"
	"database/sql"
	"time"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) ListTasks(ctx context.Context, userID int64, filter TaskFilter) ([]Task, int, error) {
	where, args := taskScope(userID, filter)
	var total int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(DISTINCT t.id) FROM task t"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	query := "SELECT DISTINCT t.id,t.title,t.description,t.status,t.priority,t.progress,COALESCE(t.project_id,0),COALESCE(t.assignee_id,0),COALESCE(t.creator_id,0),COALESCE(t.start_date,''),COALESCE(t.end_date,''),t.estimated_hours,t.actual_hours,DATE_FORMAT(t.create_time,'%Y-%m-%d %H:%i'),COALESCE(assignee.username,''),COALESCE(creator.username,'') FROM task t LEFT JOIN mimu_admin assignee ON assignee.id=t.assignee_id LEFT JOIN mimu_admin creator ON creator.id=t.creator_id" + where + " ORDER BY t.create_time DESC LIMIT ? OFFSET ?"
	rows, err := s.db.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Task{}
	for rows.Next() {
		var item Task
		if err := rows.Scan(&item.ID, &item.Title, &item.Description, &item.Status, &item.Priority, &item.Progress, &item.ProjectID, &item.AssigneeID, &item.CreatorID, &item.StartDate, &item.EndDate, &item.EstimatedHours, &item.ActualHours, &item.CreateTime, &item.AssigneeName, &item.CreatorName); err != nil {
			return nil, 0, err
		}
		item.StatusDisplay, item.PriorityDisplay = taskStatus(item.Status), taskPriority(item.Priority)
		item.ProjectName = "无项目"
		if item.AssigneeName == "" {
			item.AssigneeName = "未分配"
		}
		item.IsOverdue = item.Status != 3 && item.Status != 5 && item.EndDate != "" && item.EndDate < time.Now().Format("2006-01-02")
		items = append(items, item)
	}
	return items, total, rows.Err()
}

func (s MySQLStore) DetailTask(ctx context.Context, userID, id int64) (Task, error) {
	where, args := taskScope(userID, TaskFilter{})
	where += " AND t.id=?"
	args = append(args, id)
	query := "SELECT DISTINCT t.id,t.title,t.description,t.status,t.priority,t.progress,COALESCE(t.project_id,0),COALESCE(t.assignee_id,0),COALESCE(t.creator_id,0),COALESCE(t.start_date,''),COALESCE(t.end_date,''),t.estimated_hours,t.actual_hours,DATE_FORMAT(t.create_time,'%Y-%m-%d %H:%i'),COALESCE(assignee.username,''),COALESCE(creator.username,'') FROM task t LEFT JOIN mimu_admin assignee ON assignee.id=t.assignee_id LEFT JOIN mimu_admin creator ON creator.id=t.creator_id" + where
	row := s.db.QueryRowContext(ctx, query, args...)
	var item Task
	err := row.Scan(&item.ID, &item.Title, &item.Description, &item.Status, &item.Priority, &item.Progress, &item.ProjectID, &item.AssigneeID, &item.CreatorID, &item.StartDate, &item.EndDate, &item.EstimatedHours, &item.ActualHours, &item.CreateTime, &item.AssigneeName, &item.CreatorName)
	if err != nil {
		return Task{}, err
	}
	item.StatusDisplay, item.PriorityDisplay, item.ProjectName = taskStatus(item.Status), taskPriority(item.Priority), "无项目"
	if item.AssigneeName == "" {
		item.AssigneeName = "未分配"
	}
	item.IsOverdue = item.Status != 3 && item.Status != 5 && item.EndDate != "" && item.EndDate < time.Now().Format("2006-01-02")
	return item, nil
}

func (s MySQLStore) CreateTask(ctx context.Context, userID int64, input TaskInput) (Task, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Task{}, err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, "INSERT INTO task (title,description,project_id,assignee_id,start_date,end_date,estimated_hours,status,priority,progress,creator_id,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Title, input.Description, nullableID(input.ProjectID), nullableID(input.AssigneeID), input.StartDate, input.EndDate, input.EstimatedHours, input.Status, input.Priority, input.Progress, userID)
	if err != nil {
		return Task{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Task{}, err
	}
	if err = replaceParticipants(ctx, tx, id, input.ParticipantIDs); err != nil {
		return Task{}, err
	}
	if err = tx.Commit(); err != nil {
		return Task{}, err
	}
	return Task{ID: id, Title: input.Title}, nil
}

func (s MySQLStore) UpdateTask(ctx context.Context, userID, id int64, input TaskInput) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, "UPDATE task t SET title=?,description=?,project_id=?,assignee_id=?,start_date=?,end_date=?,estimated_hours=?,status=?,priority=?,progress=?,update_time=NOW(6) WHERE t.id=? AND t.delete_time IS NULL AND "+taskAccessScope(), input.Title, input.Description, nullableID(input.ProjectID), nullableID(input.AssigneeID), input.StartDate, input.EndDate, input.EstimatedHours, input.Status, input.Priority, input.Progress, id, userID, userID, userID)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if affected == 0 {
		return errNotFound
	}
	if err = replaceParticipants(ctx, tx, id, input.ParticipantIDs); err != nil {
		return err
	}
	return tx.Commit()
}

func (s MySQLStore) DeleteTask(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE task SET delete_time=NOW(6),update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND creator_id=?", id, userID)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil {
		return err
	}
	if affected == 0 {
		return errNotFound
	}
	return nil
}

func (s MySQLStore) ListWorkHours(ctx context.Context, userID int64, filter WorkHourFilter) ([]WorkHour, int, error) {
	where := " WHERE " + taskAccessScope()
	args := []any{userID, userID, userID}
	if filter.TaskID > 0 {
		where += " AND wh.task_id=?"
		args = append(args, filter.TaskID)
	}
	if filter.UserID > 0 {
		where += " AND wh.user_id=?"
		args = append(args, filter.UserID)
	}
	if filter.StartDate != "" {
		where += " AND wh.work_date>=?"
		args = append(args, filter.StartDate)
	}
	if filter.EndDate != "" {
		where += " AND wh.work_date<=?"
		args = append(args, filter.EndDate)
	}
	var total int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM work_hour wh JOIN task t ON t.id=wh.task_id"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, "SELECT wh.id,wh.task_id,t.title,COALESCE(wh.user_id,0),COALESCE(admin.username,''),DATE_FORMAT(wh.work_date,'%Y-%m-%d'),wh.hours,wh.description,DATE_FORMAT(wh.create_time,'%Y-%m-%d %H:%i') FROM work_hour wh JOIN task t ON t.id=wh.task_id JOIN mimu_admin admin ON admin.id=wh.user_id"+where+" ORDER BY wh.work_date DESC,wh.create_time DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []WorkHour{}
	for rows.Next() {
		var item WorkHour
		if err := rows.Scan(&item.ID, &item.TaskID, &item.TaskTitle, &item.UserID, &item.UserName, &item.WorkDate, &item.Hours, &item.Description, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, total, rows.Err()
}

func (s MySQLStore) CreateWorkHour(ctx context.Context, userID int64, input WorkHourInput) (WorkHour, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return WorkHour{}, err
	}
	defer tx.Rollback()
	if !taskAccessible(ctx, tx, input.TaskID, userID) {
		return WorkHour{}, errNotFound
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO work_hour (task_id,user_id,work_date,hours,description,create_time,update_time) VALUES (?,?,?,?,?,NOW(6),NOW(6))", input.TaskID, input.UserID, input.WorkDate, input.Hours, input.Description)
	if err != nil {
		return WorkHour{}, err
	}
	if err = refreshActualHours(ctx, tx, input.TaskID); err != nil {
		return WorkHour{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return WorkHour{}, err
	}
	if err = tx.Commit(); err != nil {
		return WorkHour{}, err
	}
	return WorkHour{ID: id, TaskID: input.TaskID}, nil
}

func (s MySQLStore) UpdateWorkHour(ctx context.Context, userID, id int64, input WorkHourInput) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var oldTaskID int64
	if err = tx.QueryRowContext(ctx, "SELECT wh.task_id FROM work_hour wh JOIN task t ON t.id=wh.task_id WHERE wh.id=? AND "+taskAccessScope(), id, userID, userID, userID).Scan(&oldTaskID); err != nil {
		return err
	}
	if !taskAccessible(ctx, tx, input.TaskID, userID) {
		return errNotFound
	}
	if _, err = tx.ExecContext(ctx, "UPDATE work_hour SET task_id=?,user_id=?,work_date=?,hours=?,description=?,update_time=NOW(6) WHERE id=?", input.TaskID, input.UserID, input.WorkDate, input.Hours, input.Description, id); err != nil {
		return err
	}
	if err = refreshActualHours(ctx, tx, oldTaskID); err != nil {
		return err
	}
	if input.TaskID != oldTaskID {
		if err = refreshActualHours(ctx, tx, input.TaskID); err != nil {
			return err
		}
	}
	return tx.Commit()
}

func (s MySQLStore) DeleteWorkHour(ctx context.Context, userID, id int64) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	var taskID int64
	if err = tx.QueryRowContext(ctx, "SELECT wh.task_id FROM work_hour wh JOIN task t ON t.id=wh.task_id WHERE wh.id=? AND "+taskAccessScope(), id, userID, userID, userID).Scan(&taskID); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "DELETE FROM work_hour WHERE id=?", id); err != nil {
		return err
	}
	if err = refreshActualHours(ctx, tx, taskID); err != nil {
		return err
	}
	return tx.Commit()
}

func taskScope(userID int64, filter TaskFilter) (string, []any) {
	where := " WHERE t.delete_time IS NULL AND " + taskAccessScope()
	args := []any{userID, userID, userID}
	switch filter.Tab {
	case "1":
		where += " AND t.creator_id=?"
		args = append(args, userID)
	case "2":
		where += " AND t.assignee_id=?"
		args = append(args, userID)
	case "3":
		where += " AND EXISTS (SELECT 1 FROM task_participant tp WHERE tp.task_id=t.id AND tp.user_id=?)"
		args = append(args, userID)
	case "4":
		where += " AND t.end_date<CURDATE() AND t.status IN (1,2)"
	}
	if filter.Status > 0 {
		where += " AND t.status=?"
		args = append(args, filter.Status)
	}
	if filter.Priority > 0 {
		where += " AND t.priority=?"
		args = append(args, filter.Priority)
	}
	if filter.ProjectID > 0 {
		where += " AND t.project_id=?"
		args = append(args, filter.ProjectID)
	}
	if filter.AssigneeID > 0 {
		where += " AND t.assignee_id=?"
		args = append(args, filter.AssigneeID)
	}
	if filter.Search != "" {
		where += " AND (t.title LIKE ? OR t.description LIKE ?)"
		needle := "%" + filter.Search + "%"
		args = append(args, needle, needle)
	}
	return where, args
}
func taskAccessScope() string {
	return "(t.creator_id=? OR t.assignee_id=? OR EXISTS (SELECT 1 FROM task_participant tp WHERE tp.task_id=t.id AND tp.user_id=?))"
}
func taskAccessible(ctx context.Context, tx *sql.Tx, taskID, userID int64) bool {
	var id int64
	return tx.QueryRowContext(ctx, "SELECT t.id FROM task t WHERE t.id=? AND t.delete_time IS NULL AND "+taskAccessScope(), taskID, userID, userID, userID).Scan(&id) == nil
}
func replaceParticipants(ctx context.Context, tx *sql.Tx, taskID int64, users []int64) error {
	if _, err := tx.ExecContext(ctx, "DELETE FROM task_participant WHERE task_id=?", taskID); err != nil {
		return err
	}
	for _, userID := range users {
		if _, err := tx.ExecContext(ctx, "INSERT IGNORE INTO task_participant (task_id,user_id) VALUES (?,?)", taskID, userID); err != nil {
			return err
		}
	}
	return nil
}
func refreshActualHours(ctx context.Context, tx *sql.Tx, taskID int64) error {
	_, err := tx.ExecContext(ctx, "UPDATE task SET actual_hours=COALESCE((SELECT SUM(hours) FROM work_hour WHERE task_id=?),0),update_time=NOW(6) WHERE id=?", taskID, taskID)
	return err
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func taskStatus(value int) string {
	return map[int]string{1: "未开始", 2: "进行中", 3: "已完成", 4: "已延期", 5: "已取消"}[value]
}
func taskPriority(value int) string {
	return map[int]string{1: "低", 2: "中", 3: "高", 4: "紧急"}[value]
}
