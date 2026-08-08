package projectcore

import (
	"context"
	"database/sql"
)

type MySQLStore struct{ db *sql.DB }

func NewMySQLStore(db *sql.DB) MySQLStore { return MySQLStore{db: db} }

func (s MySQLStore) List(ctx context.Context, userID int64, filter Filter) ([]Project, int, error) {
	where, args := projectScope(userID, filter)
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(DISTINCT p.id) FROM project p"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, projectSelect+where+" ORDER BY p.create_time DESC, p.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []Project{}
	for rows.Next() {
		var item Project
		if err := rows.Scan(&item.ID, &item.Name, &item.Code, &item.Description, &item.CategoryID, &item.CategoryName, &item.CustomerID, &item.CustomerName, &item.ManagerID, &item.ManagerName, &item.DepartmentID, &item.DepartmentName, &item.StartDate, &item.EndDate, &item.Budget, &item.ActualCost, &item.Status, &item.Priority, &item.Progress, &item.TaskTotal, &item.TaskCompleted, &item.TaskProgress, &item.CreateTime); err != nil {
			return nil, 0, err
		}
		item.StatusDisplay, item.PriorityDisplay = statusDisplay(item.Status), priorityDisplay(item.Priority)
		items = append(items, item)
	}
	return items, count, rows.Err()
}
func (s MySQLStore) Detail(ctx context.Context, userID, id int64) (Project, []Member, error) {
	where, args := projectScope(userID, Filter{})
	where += " AND p.id=?"
	args = append(args, id)
	var item Project
	err := s.db.QueryRowContext(ctx, projectSelect+where, args...).Scan(&item.ID, &item.Name, &item.Code, &item.Description, &item.CategoryID, &item.CategoryName, &item.CustomerID, &item.CustomerName, &item.ManagerID, &item.ManagerName, &item.DepartmentID, &item.DepartmentName, &item.StartDate, &item.EndDate, &item.Budget, &item.ActualCost, &item.Status, &item.Priority, &item.Progress, &item.TaskTotal, &item.TaskCompleted, &item.TaskProgress, &item.CreateTime)
	if err != nil {
		return Project{}, nil, err
	}
	item.StatusDisplay, item.PriorityDisplay = statusDisplay(item.Status), priorityDisplay(item.Priority)
	rows, err := s.db.QueryContext(ctx, "SELECT a.id,COALESCE(NULLIF(a.name,''),a.username),a.username FROM project_member pm JOIN mimu_admin a ON a.id=pm.user_id WHERE pm.project_id=? ORDER BY a.id", id)
	if err != nil {
		return Project{}, nil, err
	}
	defer rows.Close()
	members := []Member{}
	for rows.Next() {
		var member Member
		if err := rows.Scan(&member.ID, &member.Name, &member.Username); err != nil {
			return Project{}, nil, err
		}
		members = append(members, member)
	}
	return item, members, rows.Err()
}
func (s MySQLStore) Create(ctx context.Context, userID int64, input Input) (Project, error) {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Project{}, err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, "INSERT INTO project (name,code,description,category_id,customer_id,manager_id,department_id,start_date,end_date,budget,actual_cost,status,priority,progress,creator_id,create_time,update_time) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", input.Name, input.Code, input.Description, nullableID(input.CategoryID), input.CustomerID, nullableID(input.ManagerID), nullableID(input.DepartmentID), input.StartDate, input.EndDate, input.Budget, input.ActualCost, input.Status, input.Priority, input.Progress, userID)
	if err != nil {
		return Project{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Project{}, err
	}
	if err = replaceMembers(ctx, tx, id, input.MemberIDs); err != nil {
		return Project{}, err
	}
	if err = createMainTask(ctx, tx, id, userID, input); err != nil {
		return Project{}, err
	}
	if err = tx.Commit(); err != nil {
		return Project{}, err
	}
	return Project{ID: id, Name: input.Name, Code: input.Code}, nil
}
func (s MySQLStore) Update(ctx context.Context, userID, id int64, input Input) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	result, err := tx.ExecContext(ctx, "UPDATE project SET name=?,code=?,description=?,category_id=?,customer_id=?,manager_id=?,department_id=?,start_date=?,end_date=?,budget=?,actual_cost=?,status=?,priority=?,progress=?,update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND (creator_id=? OR manager_id=?)", input.Name, input.Code, input.Description, nullableID(input.CategoryID), input.CustomerID, nullableID(input.ManagerID), nullableID(input.DepartmentID), input.StartDate, input.EndDate, input.Budget, input.ActualCost, input.Status, input.Priority, input.Progress, id, userID, userID)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected == 0 {
		return sql.ErrNoRows
	}
	if err = replaceMembers(ctx, tx, id, input.MemberIDs); err != nil {
		return err
	}
	return tx.Commit()
}
func (s MySQLStore) Delete(ctx context.Context, userID, id int64) error {
	result, err := s.db.ExecContext(ctx, "UPDATE project SET delete_time=NOW(6),update_time=NOW(6) WHERE id=? AND delete_time IS NULL AND (creator_id=? OR manager_id=?)", id, userID, userID)
	if err != nil {
		return err
	}
	affected, err := result.RowsAffected()
	if err != nil || affected == 0 {
		return sql.ErrNoRows
	}
	return nil
}
func projectScope(userID int64, filter Filter) (string, []any) {
	where, args := " WHERE p.delete_time IS NULL AND (p.creator_id=? OR p.manager_id=? OR EXISTS (SELECT 1 FROM project_member pm WHERE pm.project_id=p.id AND pm.user_id=?))", []any{userID, userID, userID}
	if filter.Status > 0 {
		where += " AND p.status=?"
		args = append(args, filter.Status)
	}
	if filter.CategoryID > 0 {
		where += " AND p.category_id=?"
		args = append(args, filter.CategoryID)
	}
	if filter.ManagerID > 0 {
		where += " AND p.manager_id=?"
		args = append(args, filter.ManagerID)
	}
	if filter.CustomerID > 0 {
		where += " AND p.customer_id=?"
		args = append(args, filter.CustomerID)
	}
	if filter.Search != "" {
		value := "%" + filter.Search + "%"
		where += " AND (p.name LIKE ? OR p.code LIKE ? OR p.description LIKE ?)"
		args = append(args, value, value, value)
	}
	return where, args
}
func replaceMembers(ctx context.Context, tx *sql.Tx, projectID int64, users []int64) error {
	if _, err := tx.ExecContext(ctx, "DELETE FROM project_member WHERE project_id=?", projectID); err != nil {
		return err
	}
	for _, userID := range users {
		if _, err := tx.ExecContext(ctx, "INSERT IGNORE INTO project_member (project_id,user_id) VALUES (?,?)", projectID, userID); err != nil {
			return err
		}
	}
	return nil
}
func createMainTask(ctx context.Context, tx *sql.Tx, projectID, userID int64, input Input) error {
	result, err := tx.ExecContext(ctx, "INSERT INTO task (title,description,project_id,assignee_id,start_date,end_date,estimated_hours,actual_hours,status,priority,progress,creator_id,create_time,update_time) VALUES (?,?,?,?,?,?,0,0,1,?,0,?,NOW(6),NOW(6))", input.Name+" - 主任务", "项目 "+input.Name+" 的主要任务", projectID, nullableID(input.ManagerID), input.StartDate, input.EndDate, input.Priority, userID)
	if err != nil {
		return err
	}
	taskID, err := result.LastInsertId()
	if err != nil {
		return err
	}
	for _, memberID := range input.MemberIDs {
		if _, err = tx.ExecContext(ctx, "INSERT IGNORE INTO task_participant (task_id,user_id) VALUES (?,?)", taskID, memberID); err != nil {
			return err
		}
	}
	return nil
}
func nullableID(value int64) any {
	if value == 0 {
		return nil
	}
	return value
}
func statusDisplay(value int) string {
	return map[int]string{0: "未设置", 1: "未开始", 2: "进行中", 3: "已完成", 4: "已关闭", 5: "已暂停"}[value]
}
func priorityDisplay(value int) string {
	return map[int]string{1: "低", 2: "中", 3: "高", 4: "紧急"}[value]
}

const projectSelect = `SELECT DISTINCT p.id,p.name,p.code,p.description,COALESCE(p.category_id,0),COALESCE(pc.name,''),p.customer_id,COALESCE(c.name,''),COALESCE(p.manager_id,0),COALESCE(NULLIF(manager.name,''),manager.username,''),COALESCE(p.department_id,0),COALESCE(d.name,''),DATE_FORMAT(p.start_date,'%Y-%m-%d'),DATE_FORMAT(p.end_date,'%Y-%m-%d'),CAST(p.budget AS CHAR),CAST(p.actual_cost AS CHAR),p.status,p.priority,p.progress,(SELECT COUNT(*) FROM task t WHERE t.project_id=p.id AND t.delete_time IS NULL),(SELECT COUNT(*) FROM task t WHERE t.project_id=p.id AND t.delete_time IS NULL AND t.status=3),(SELECT COUNT(*) FROM task t WHERE t.project_id=p.id AND t.delete_time IS NULL AND t.status=2),DATE_FORMAT(p.create_time,'%Y-%m-%d %H:%i') FROM project p LEFT JOIN basedata_project_category pc ON pc.id=p.category_id LEFT JOIN mimu_customer c ON c.id=p.customer_id AND c.delete_time=0 LEFT JOIN mimu_admin manager ON manager.id=p.manager_id LEFT JOIN department_department d ON d.id=p.department_id`

var _ Store = MySQLStore{}
