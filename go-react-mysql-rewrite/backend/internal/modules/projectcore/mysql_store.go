package projectcore

import (
	"context"
	"database/sql"
	"encoding/json"
	"strconv"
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
	where, args := " WHERE p.delete_time IS NULL AND (p.creator_id=? OR p.manager_id=? OR EXISTS (SELECT 1 FROM project_member pm WHERE pm.project_id=p.id AND pm.user_id=?) OR EXISTS (SELECT 1 FROM mimu_admin scope_member WHERE scope_member.id=? AND scope_member.did=p.department_id))", []any{userID, userID, userID, userID}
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
var _ commentStore = MySQLStore{}

const commentSelect = "SELECT c.id,c.user_id,COALESCE(a.username,''),c.content_type,c.object_id,c.content,c.parent_id,DATE_FORMAT(c.create_time,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(c.update_time,'%Y-%m-%d %H:%i:%s') FROM `comment` c JOIN mimu_admin a ON a.id=c.user_id"

func scanComment(row interface{ Scan(...any) error }) (Comment, error) {
	var item Comment
	var parent sql.NullInt64
	if err := row.Scan(&item.ID, &item.UserID, &item.Username, &item.ContentType, &item.ObjectID, &item.Content, &parent, &item.CreateTime, &item.UpdateTime); err != nil {
		return Comment{}, err
	}
	if parent.Valid {
		value := parent.Int64
		item.Parent, item.ParentID = &value, &value
	}
	item.ContentTypeDisplay = map[string]string{"project": "项目"}[item.ContentType]
	item.Replies = []Comment{}
	return item, nil
}

func (s MySQLStore) ListComments(ctx context.Context, userID, projectID int64, contentType string) ([]Comment, error) {
	if contentType != "project" {
		return nil, errCommentNotFound
	}
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return nil, errCommentNotFound
	}
	rows, err := s.db.QueryContext(ctx, commentSelect+" WHERE c.content_type=? AND c.object_id=? AND c.parent_id IS NULL AND c.delete_time IS NULL ORDER BY c.create_time DESC,c.id DESC", contentType, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	comments := []Comment{}
	parents := make(map[int64]*Comment)
	for rows.Next() {
		comment, err := scanComment(rows)
		if err != nil {
			return nil, err
		}
		comments = append(comments, comment)
		parents[comment.ID] = &comments[len(comments)-1]
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if len(parents) == 0 {
		return comments, nil
	}
	replies, err := s.db.QueryContext(ctx, commentSelect+" WHERE c.content_type=? AND c.object_id=? AND c.parent_id IS NOT NULL AND c.delete_time IS NULL ORDER BY c.create_time,c.id", contentType, projectID)
	if err != nil {
		return nil, err
	}
	defer replies.Close()
	for replies.Next() {
		comment, err := scanComment(replies)
		if err != nil {
			return nil, err
		}
		if comment.ParentID != nil && parents[*comment.ParentID] != nil {
			parents[*comment.ParentID].Replies = append(parents[*comment.ParentID].Replies, comment)
		}
	}
	return comments, replies.Err()
}

func (s MySQLStore) CreateComment(ctx context.Context, userID int64, input CommentInput) (Comment, error) {
	if input.ContentType != "project" || input.ObjectID < 1 || input.Content == "" {
		return Comment{}, errCommentNotFound
	}
	allowed, err := s.readableProject(ctx, userID, input.ObjectID)
	if err != nil || !allowed {
		return Comment{}, errCommentNotFound
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return Comment{}, err
	}
	defer tx.Rollback()
	var parentUserID int64
	if input.ParentID != nil {
		var parentProjectID int64
		err = tx.QueryRowContext(ctx, "SELECT object_id,user_id FROM `comment` WHERE id=? AND content_type='project' AND delete_time IS NULL", *input.ParentID).Scan(&parentProjectID, &parentUserID)
		if err != nil || parentProjectID != input.ObjectID {
			return Comment{}, errCommentNotFound
		}
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO `comment`(content_type,object_id,user_id,content,parent_id,create_time,update_time) VALUES(?,?,?,?,?,NOW(6),NOW(6))", input.ContentType, input.ObjectID, userID, input.Content, input.ParentID)
	if err != nil {
		return Comment{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return Comment{}, err
	}
	if input.ParentID != nil && parentUserID != userID {
		if err = s.createCommentNotification(ctx, tx, userID, parentUserID, id, input.ObjectID, "评论回复通知", "回复了你的评论"); err != nil {
			return Comment{}, err
		}
	}
	allowedMentions, err := s.commentCandidateIDs(ctx, tx, input.ObjectID)
	if err != nil {
		return Comment{}, err
	}
	seen := make(map[int64]bool)
	for _, mentionedUserID := range input.MentionedUserIDs {
		if mentionedUserID == userID || seen[mentionedUserID] || !allowedMentions[mentionedUserID] {
			continue
		}
		seen[mentionedUserID] = true
		if err = s.createCommentNotification(ctx, tx, userID, mentionedUserID, id, input.ObjectID, "项目评论提及通知", "在项目评论中提到了你"); err != nil {
			return Comment{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return Comment{}, err
	}
	return scanComment(s.db.QueryRowContext(ctx, commentSelect+" WHERE c.id=?", id))
}

func (s MySQLStore) UpdateComment(ctx context.Context, userID, id int64, content string) (Comment, error) {
	if id < 1 || content == "" {
		return Comment{}, errCommentNotFound
	}
	var projectID, authorID int64
	if err := s.db.QueryRowContext(ctx, "SELECT object_id,user_id FROM `comment` WHERE id=? AND content_type='project' AND delete_time IS NULL", id).Scan(&projectID, &authorID); err != nil {
		return Comment{}, errCommentNotFound
	}
	if authorID != userID {
		return Comment{}, errCommentForbidden
	}
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return Comment{}, errCommentNotFound
	}
	if _, err = s.db.ExecContext(ctx, "UPDATE `comment` SET content=?,update_time=NOW(6) WHERE id=?", content, id); err != nil {
		return Comment{}, err
	}
	return scanComment(s.db.QueryRowContext(ctx, commentSelect+" WHERE c.id=?", id))
}

func (s MySQLStore) DeleteComment(ctx context.Context, userID, id int64) error {
	var projectID, authorID int64
	if err := s.db.QueryRowContext(ctx, "SELECT object_id,user_id FROM `comment` WHERE id=? AND content_type='project' AND delete_time IS NULL", id).Scan(&projectID, &authorID); err != nil {
		return errCommentNotFound
	}
	if authorID != userID {
		return errCommentForbidden
	}
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return errCommentNotFound
	}
	_, err = s.db.ExecContext(ctx, "UPDATE `comment` SET delete_time=NOW(6),update_time=NOW(6) WHERE id=? AND delete_time IS NULL", id)
	return err
}

func (s MySQLStore) CommentMentionCandidates(ctx context.Context, userID, projectID int64) ([]Member, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return nil, errCommentNotFound
	}
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,COALESCE(a.name,''),a.username FROM mimu_admin a WHERE a.id IN (
		SELECT p.manager_id FROM project p WHERE p.id=? AND p.manager_id IS NOT NULL
		UNION SELECT pm.user_id FROM project_member pm WHERE pm.project_id=?
		UNION SELECT t.assignee_id FROM task t WHERE t.project_id=? AND t.delete_time IS NULL AND t.assignee_id IS NOT NULL
		UNION SELECT tp.user_id FROM task_participant tp JOIN task t ON t.id=tp.task_id WHERE t.project_id=? AND t.delete_time IS NULL
	) ORDER BY a.id`, projectID, projectID, projectID, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	members := []Member{}
	for rows.Next() {
		var member Member
		if err := rows.Scan(&member.ID, &member.Name, &member.Username); err != nil {
			return nil, err
		}
		members = append(members, member)
	}
	return members, rows.Err()
}

func (s MySQLStore) CommentNotificationState(ctx context.Context, userID, projectID int64) (CommentNotificationState, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return CommentNotificationState{}, errCommentNotFound
	}
	prefix := "/project/detail/" + strconv.FormatInt(projectID, 10) + "/"
	state := CommentNotificationState{}
	err = s.db.QueryRowContext(ctx, `SELECT COUNT(*) FROM message_user_relation r JOIN message m ON m.id=r.message_id JOIN message_category c ON c.id=m.category_id WHERE r.user_id=? AND r.is_read=0 AND c.code='comment' AND m.action_url LIKE CONCAT(?, '%')`, userID, prefix).Scan(&state.UnreadCount)
	if err != nil {
		return CommentNotificationState{}, err
	}
	state.HasUnread = state.UnreadCount > 0
	if !state.HasUnread {
		return state, nil
	}
	latest := CommentNotification{}
	err = s.db.QueryRowContext(ctx, `SELECT m.id,COALESCE(m.related_object_id,0),m.title,m.action_url FROM message_user_relation r JOIN message m ON m.id=r.message_id JOIN message_category c ON c.id=m.category_id WHERE r.user_id=? AND r.is_read=0 AND c.code='comment' AND m.action_url LIKE CONCAT(?, '%') ORDER BY m.created_at DESC,m.id DESC LIMIT 1`, userID, prefix).Scan(&latest.MessageID, &latest.RelatedObjectID, &latest.Title, &latest.ActionURL)
	if err != nil {
		return CommentNotificationState{}, err
	}
	state.Latest = &latest
	return state, nil
}

func (s MySQLStore) commentCandidateIDs(ctx context.Context, tx *sql.Tx, projectID int64) (map[int64]bool, error) {
	rows, err := tx.QueryContext(ctx, `SELECT DISTINCT user_id FROM (
		SELECT manager_id AS user_id FROM project WHERE id=? AND manager_id IS NOT NULL
		UNION SELECT user_id FROM project_member WHERE project_id=?
		UNION SELECT assignee_id AS user_id FROM task WHERE project_id=? AND delete_time IS NULL AND assignee_id IS NOT NULL
		UNION SELECT tp.user_id FROM task_participant tp JOIN task t ON t.id=tp.task_id WHERE t.project_id=? AND t.delete_time IS NULL
	) candidates`, projectID, projectID, projectID, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := make(map[int64]bool)
	for rows.Next() {
		var userID int64
		if err := rows.Scan(&userID); err != nil {
			return nil, err
		}
		result[userID] = true
	}
	return result, rows.Err()
}

func (s MySQLStore) createCommentNotification(ctx context.Context, tx *sql.Tx, senderID, recipientID, commentID, projectID int64, title, content string) error {
	result, err := tx.ExecContext(ctx, `INSERT INTO message_category(name,code,type,description) VALUES('评论通知','comment','system','项目评论提醒') ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)`)
	if err != nil {
		return err
	}
	categoryID, err := result.LastInsertId()
	if err != nil {
		return err
	}
	actionURL := "/project/detail/" + strconv.FormatInt(projectID, 10) + "/#comment-" + strconv.FormatInt(commentID, 10)
	result, err = tx.ExecContext(ctx, "INSERT INTO message(category_id,sender_id,title,content,priority,is_broadcast,target_users,target_departments,related_object_type,related_object_id,action_url,is_active,created_at) VALUES(?,?,?,?,2,0,?,'','comment',?,?,1,NOW(6))", categoryID, senderID, title, content, "["+strconv.FormatInt(recipientID, 10)+"]", commentID, actionURL)
	if err != nil {
		return err
	}
	messageID, err := result.LastInsertId()
	if err != nil {
		return err
	}
	_, err = tx.ExecContext(ctx, "INSERT INTO message_user_relation(message_id,user_id,is_read,is_starred,created_at) VALUES(?,?,0,0,NOW(6))", messageID, recipientID)
	return err
}

func (s MySQLStore) readableProject(ctx context.Context, userID, projectID int64) (bool, error) {
	where, args := projectScope(userID, Filter{})
	args = append(args, projectID)
	var allowed bool
	err := s.db.QueryRowContext(ctx, "SELECT EXISTS(SELECT 1 FROM project p"+where+" AND p.id=?)", args...).Scan(&allowed)
	return allowed, err
}
func (s MySQLStore) editableProject(ctx context.Context, userID, projectID int64) (bool, error) {
	var allowed bool
	err := s.db.QueryRowContext(ctx, "SELECT EXISTS(SELECT 1 FROM project WHERE id=? AND delete_time IS NULL AND (creator_id=? OR manager_id=?))", projectID, userID, userID).Scan(&allowed)
	return allowed, err
}
func validStep(input StepInput) bool {
	return input.Name != "" && input.Progress >= 0 && input.Progress <= 100 && (input.StartDate == "" || validDate(input.StartDate)) && (input.EndDate == "" || validDate(input.EndDate)) && (input.StartDate == "" || input.EndDate == "" || input.EndDate >= input.StartDate)
}
func validDocument(input DocumentInput) bool {
	return input.Title != "" && len(input.Title) <= 255 && len(input.FilePath) <= 500
}
func scanStep(row interface{ Scan(...any) error }) (ProjectStep, error) {
	var item ProjectStep
	err := row.Scan(&item.ID, &item.ProjectID, &item.Name, &item.Description, &item.ManagerID, &item.StartDate, &item.EndDate, &item.Sort, &item.IsCurrent, &item.Progress, &item.CreateTime, &item.UpdateTime)
	return item, err
}

const stepSelect = "SELECT id,project_id,name,description,COALESCE(manager_id,0),COALESCE(DATE_FORMAT(start_date,'%Y-%m-%d'),''),COALESCE(DATE_FORMAT(end_date,'%Y-%m-%d'),''),sort,is_current,progress,DATE_FORMAT(create_time,'%Y-%m-%d %H:%i'),DATE_FORMAT(update_time,'%Y-%m-%d %H:%i') FROM project_step"

func (s MySQLStore) ListSteps(ctx context.Context, userID, projectID int64) ([]ProjectStep, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil {
		return nil, err
	}
	if !allowed {
		return nil, sql.ErrNoRows
	}
	rows, err := s.db.QueryContext(ctx, stepSelect+" WHERE project_id=? ORDER BY sort,id", projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []ProjectStep{}
	for rows.Next() {
		item, err := scanStep(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) CreateStep(ctx context.Context, userID, projectID int64, input StepInput) (ProjectStep, error) {
	if !validStep(input) {
		return ProjectStep{}, sql.ErrNoRows
	}
	allowed, err := s.editableProject(ctx, userID, projectID)
	if err != nil {
		return ProjectStep{}, err
	}
	if !allowed {
		return ProjectStep{}, sql.ErrNoRows
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return ProjectStep{}, err
	}
	defer tx.Rollback()
	if input.IsCurrent {
		if _, err = tx.ExecContext(ctx, "UPDATE project_step SET is_current=0 WHERE project_id=?", projectID); err != nil {
			return ProjectStep{}, err
		}
	}
	result, err := tx.ExecContext(ctx, "INSERT INTO project_step(project_id,name,description,manager_id,start_date,end_date,sort,is_current,progress,create_time,update_time) VALUES(?,?,?,?,?,?,?,?,?,NOW(6),NOW(6))", projectID, input.Name, input.Description, nullableID(input.ManagerID), nullableDate(input.StartDate), nullableDate(input.EndDate), input.Sort, input.IsCurrent, input.Progress)
	if err != nil {
		return ProjectStep{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return ProjectStep{}, err
	}
	if err = tx.Commit(); err != nil {
		return ProjectStep{}, err
	}
	return scanStep(s.db.QueryRowContext(ctx, stepSelect+" WHERE id=?", id))
}
func (s MySQLStore) UpdateStep(ctx context.Context, userID, id int64, input StepInput) (ProjectStep, error) {
	if !validStep(input) {
		return ProjectStep{}, sql.ErrNoRows
	}
	var projectID int64
	if err := s.db.QueryRowContext(ctx, "SELECT project_id FROM project_step WHERE id=?", id).Scan(&projectID); err != nil {
		return ProjectStep{}, err
	}
	allowed, err := s.editableProject(ctx, userID, projectID)
	if err != nil {
		return ProjectStep{}, err
	}
	if !allowed {
		return ProjectStep{}, sql.ErrNoRows
	}
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return ProjectStep{}, err
	}
	defer tx.Rollback()
	if input.IsCurrent {
		if _, err = tx.ExecContext(ctx, "UPDATE project_step SET is_current=0 WHERE project_id=?", projectID); err != nil {
			return ProjectStep{}, err
		}
	}
	_, err = tx.ExecContext(ctx, "UPDATE project_step SET name=?,description=?,manager_id=?,start_date=?,end_date=?,sort=?,is_current=?,progress=?,update_time=NOW(6) WHERE id=?", input.Name, input.Description, nullableID(input.ManagerID), nullableDate(input.StartDate), nullableDate(input.EndDate), input.Sort, input.IsCurrent, input.Progress, id)
	if err != nil {
		return ProjectStep{}, err
	}
	if err = tx.Commit(); err != nil {
		return ProjectStep{}, err
	}
	return scanStep(s.db.QueryRowContext(ctx, stepSelect+" WHERE id=?", id))
}
func (s MySQLStore) DeleteStep(ctx context.Context, userID, id int64) error {
	var projectID int64
	if err := s.db.QueryRowContext(ctx, "SELECT project_id FROM project_step WHERE id=?", id).Scan(&projectID); err != nil {
		return err
	}
	allowed, err := s.editableProject(ctx, userID, projectID)
	if err != nil {
		return err
	}
	if !allowed {
		return sql.ErrNoRows
	}
	_, err = s.db.ExecContext(ctx, "DELETE FROM project_step WHERE id=?", id)
	return err
}
func nullableDate(value string) any {
	if value == "" {
		return nil
	}
	return value
}
func scanDocument(row interface{ Scan(...any) error }) (ProjectDocument, error) {
	var item ProjectDocument
	err := row.Scan(&item.ID, &item.ProjectID, &item.Title, &item.Content, &item.FilePath, &item.CreatorID, &item.CreateTime, &item.UpdateTime)
	return item, err
}

const documentSelect = "SELECT id,project_id,title,content,file_path,COALESCE(creator_id,0),DATE_FORMAT(create_time,'%Y-%m-%d %H:%i'),DATE_FORMAT(update_time,'%Y-%m-%d %H:%i') FROM project_document"

const documentDatalistSelect = "SELECT pd.id,pd.project_id,pd.title,pd.content,pd.file_path,COALESCE(pd.creator_id,0),DATE_FORMAT(pd.create_time,'%Y-%m-%d %H:%i'),DATE_FORMAT(pd.update_time,'%Y-%m-%d %H:%i'),p.name,COALESCE(NULLIF(creator.name,''),creator.username,'') FROM project_document pd JOIN project p ON p.id=pd.project_id LEFT JOIN mimu_admin creator ON creator.id=pd.creator_id"

func documentScope(userID int64, filter DocumentFilter) (string, []any) {
	where, args := " WHERE pd.delete_time IS NULL AND (pd.creator_id=? OR p.creator_id=? OR p.manager_id=? OR EXISTS (SELECT 1 FROM project_member pm WHERE pm.project_id=p.id AND pm.user_id=?) OR EXISTS (SELECT 1 FROM mimu_admin scope_member WHERE scope_member.id=? AND scope_member.did=p.department_id))", []any{userID, userID, userID, userID, userID}
	if filter.ProjectID > 0 {
		where += " AND pd.project_id=?"
		args = append(args, filter.ProjectID)
	}
	if filter.Search != "" {
		value := "%" + filter.Search + "%"
		where += " AND (pd.title LIKE ? OR pd.content LIKE ?)"
		args = append(args, value, value)
	}
	return where, args
}
func (s MySQLStore) ListDocumentDatalist(ctx context.Context, userID int64, filter DocumentFilter) ([]ProjectDocument, int, error) {
	where, args := documentScope(userID, filter)
	var count int
	if err := s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM project_document pd JOIN project p ON p.id=pd.project_id"+where, args...).Scan(&count); err != nil {
		return nil, 0, err
	}
	args = append(args, filter.Limit, (filter.Page-1)*filter.Limit)
	rows, err := s.db.QueryContext(ctx, documentDatalistSelect+where+" ORDER BY pd.create_time DESC,pd.id DESC LIMIT ? OFFSET ?", args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	items := []ProjectDocument{}
	for rows.Next() {
		var item ProjectDocument
		if err := rows.Scan(&item.ID, &item.ProjectID, &item.Title, &item.Content, &item.FilePath, &item.CreatorID, &item.CreateTime, &item.UpdateTime, &item.ProjectName, &item.CreatorName); err != nil {
			return nil, 0, err
		}
		items = append(items, item)
	}
	return items, count, rows.Err()
}

func (s MySQLStore) ListDocuments(ctx context.Context, userID, projectID int64) ([]ProjectDocument, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil {
		return nil, err
	}
	if !allowed {
		return nil, sql.ErrNoRows
	}
	rows, err := s.db.QueryContext(ctx, documentSelect+" WHERE project_id=? AND delete_time IS NULL ORDER BY create_time DESC,id DESC", projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	items := []ProjectDocument{}
	for rows.Next() {
		item, err := scanDocument(rows)
		if err != nil {
			return nil, err
		}
		items = append(items, item)
	}
	return items, rows.Err()
}
func (s MySQLStore) GetMemberHours(ctx context.Context, userID, projectID int64) (MemberHoursReport, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil {
		return MemberHoursReport{}, err
	}
	if !allowed {
		return MemberHoursReport{}, sql.ErrNoRows
	}
	report := MemberHoursReport{ProjectID: projectID, MemberHours: []MemberHours{}}
	if err := s.db.QueryRowContext(ctx, "SELECT name FROM project WHERE id=? AND delete_time IS NULL", projectID).Scan(&report.ProjectName); err != nil {
		return MemberHoursReport{}, err
	}
	rows, err := s.db.QueryContext(ctx, `SELECT a.id,COALESCE(NULLIF(a.username,''),a.name,''),
		COALESCE((SELECT SUM(wh.hours) FROM work_hour wh JOIN task work_task ON work_task.id=wh.task_id WHERE wh.user_id=a.id AND work_task.project_id=? AND work_task.delete_time IS NULL),0),
		(SELECT COUNT(*) FROM task completed_task WHERE completed_task.project_id=? AND completed_task.assignee_id=a.id AND completed_task.status=3 AND completed_task.delete_time IS NULL),
		(SELECT COUNT(*) FROM task assigned_task WHERE assigned_task.project_id=? AND assigned_task.assignee_id=a.id AND assigned_task.delete_time IS NULL)
		FROM project_member pm JOIN mimu_admin a ON a.id=pm.user_id WHERE pm.project_id=? ORDER BY 3 DESC,a.id`, projectID, projectID, projectID, projectID)
	if err != nil {
		return MemberHoursReport{}, err
	}
	defer rows.Close()
	for rows.Next() {
		var item MemberHours
		if err := rows.Scan(&item.ID, &item.Username, &item.TotalHours, &item.CompletedTasks, &item.TotalTasks); err != nil {
			return MemberHoursReport{}, err
		}
		report.MemberHours = append(report.MemberHours, item)
	}
	return report, rows.Err()
}
func (s MySQLStore) ProjectStats(ctx context.Context, userID, projectID int64) (map[string]any, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return nil, sql.ErrNoRows
	}
	var budget, actual float64
	if err = s.db.QueryRowContext(ctx, "SELECT budget,actual_cost FROM project WHERE id=? AND delete_time IS NULL", projectID).Scan(&budget, &actual); err != nil {
		return nil, err
	}
	var total, completed, inProgress, overdue int
	if err = s.db.QueryRowContext(ctx, "SELECT COUNT(*),COALESCE(SUM(status=3),0),COALESCE(SUM(status=2),0),COALESCE(SUM(status<>3 AND end_date<CURDATE()),0) FROM task WHERE project_id=? AND delete_time IS NULL", projectID).Scan(&total, &completed, &inProgress, &overdue); err != nil {
		return nil, err
	}
	percentage := float64(0)
	if budget > 0 {
		percentage = actual / budget * 100
	}
	return map[string]any{"project_id": projectID, "task_stats": map[string]int{"total": total, "completed": completed, "in_progress": inProgress, "overdue": overdue}, "budget_stats": map[string]float64{"total": budget, "used": actual, "percentage": percentage}}, nil
}
func (s MySQLStore) PredictRisk(ctx context.Context, userID, projectID int64) (map[string]any, error) {
	allowed, err := s.readableProject(ctx, userID, projectID)
	if err != nil || !allowed {
		return nil, sql.ErrNoRows
	}
	var name string
	var progress, status, total, completed, overdue int
	if err = s.db.QueryRowContext(ctx, `SELECT p.name,p.progress,p.status,(SELECT COUNT(*) FROM task t WHERE t.project_id=p.id AND t.delete_time IS NULL),(SELECT COUNT(*) FROM task t WHERE t.project_id=p.id AND t.status=3 AND t.delete_time IS NULL),(SELECT COUNT(*) FROM task t WHERE t.project_id=p.id AND t.status<>3 AND t.end_date<CURDATE() AND t.delete_time IS NULL) FROM project p WHERE p.id=? AND p.delete_time IS NULL`, projectID).Scan(&name, &progress, &status, &total, &completed, &overdue); err != nil {
		return nil, err
	}
	score := overdue * 30
	if total > 0 && completed*100/total < progress-15 {
		score += 20
	}
	if status == 1 && progress == 0 {
		score += 10
	}
	if score > 100 {
		score = 100
	}
	level := "low"
	if score >= 60 {
		level = "high"
	} else if score >= 25 {
		level = "medium"
	}
	risks := []string{}
	if overdue > 0 {
		risks = append(risks, "存在逾期任务")
	}
	if total > 0 && completed*100/total < progress-15 {
		risks = append(risks, "任务完成率低于项目进度")
	}
	if len(risks) == 0 {
		risks = append(risks, "当前未发现显著项目风险")
	}
	result := map[string]any{"project_id": projectID, "project_name": name, "risk_level": level, "risk_score": score, "warning_count": len(risks), "summary": risks[0], "key_risks": risks, "suggestions": []string{"持续跟踪项目任务和里程碑"}, "recommended_action": map[bool]string{true: "manual_review", false: "continue_monitoring"}[score >= 25], "confidence": 0.8}
	payload, _ := json.Marshal(result)
	_, err = s.db.ExecContext(ctx, `INSERT INTO project_risk_analysis(project_id,risk_level,risk_score,warning_count,summary,key_risks,suggestions,recommended_action,confidence,metrics,analysis_payload,trigger_source,triggered_by,analyzed_at,create_time,update_time) VALUES(?,?,?,?,?,?,?, ?,?,?,?,?,?,NOW(6),NOW(6),NOW(6))`, projectID, level, score, len(risks), risks[0], jsonText(risks), jsonText([]string{"持续跟踪项目任务和里程碑"}), result["recommended_action"], 0.8, jsonText(map[string]int{"task_total": total, "task_completed": completed, "overdue_tasks": overdue}), payload, "manual", userID)
	return result, err
}
func jsonText(value any) string { data, _ := json.Marshal(value); return string(data) }
func (s MySQLStore) GetDocument(ctx context.Context, userID, id int64) (ProjectDocument, error) {
	item, err := scanDocument(s.db.QueryRowContext(ctx, documentSelect+" WHERE id=? AND delete_time IS NULL", id))
	if err != nil {
		return ProjectDocument{}, err
	}
	allowed, err := s.readableProject(ctx, userID, item.ProjectID)
	if err != nil || !allowed {
		return ProjectDocument{}, sql.ErrNoRows
	}
	return item, nil
}
func (s MySQLStore) GetDocumentByID(ctx context.Context, id int64) (ProjectDocument, error) {
	return scanDocument(s.db.QueryRowContext(ctx, documentSelect+" WHERE id=? AND delete_time IS NULL", id))
}
func (s MySQLStore) CreateDocument(ctx context.Context, userID, projectID int64, input DocumentInput) (ProjectDocument, error) {
	if !validDocument(input) {
		return ProjectDocument{}, sql.ErrNoRows
	}
	allowed, err := s.editableProject(ctx, userID, projectID)
	if err != nil {
		return ProjectDocument{}, err
	}
	if !allowed {
		return ProjectDocument{}, sql.ErrNoRows
	}
	result, err := s.db.ExecContext(ctx, "INSERT INTO project_document(project_id,title,content,file_path,creator_id,create_time,update_time) VALUES(?,?,?,?,?,NOW(6),NOW(6))", projectID, input.Title, input.Content, input.FilePath, userID)
	if err != nil {
		return ProjectDocument{}, err
	}
	id, err := result.LastInsertId()
	if err != nil {
		return ProjectDocument{}, err
	}
	return scanDocument(s.db.QueryRowContext(ctx, documentSelect+" WHERE id=?", id))
}
func (s MySQLStore) UpdateDocument(ctx context.Context, userID, id int64, input DocumentInput) (ProjectDocument, error) {
	if !validDocument(input) {
		return ProjectDocument{}, sql.ErrNoRows
	}
	var projectID int64
	if err := s.db.QueryRowContext(ctx, "SELECT project_id FROM project_document WHERE id=? AND delete_time IS NULL", id).Scan(&projectID); err != nil {
		return ProjectDocument{}, err
	}
	allowed, err := s.editableProject(ctx, userID, projectID)
	if err != nil {
		return ProjectDocument{}, err
	}
	if !allowed {
		return ProjectDocument{}, sql.ErrNoRows
	}
	_, err = s.db.ExecContext(ctx, "UPDATE project_document SET title=?,content=?,file_path=?,update_time=NOW(6) WHERE id=?", input.Title, input.Content, input.FilePath, id)
	if err != nil {
		return ProjectDocument{}, err
	}
	return scanDocument(s.db.QueryRowContext(ctx, documentSelect+" WHERE id=?", id))
}
func (s MySQLStore) DeleteDocument(ctx context.Context, userID, id int64) error {
	var projectID int64
	if err := s.db.QueryRowContext(ctx, "SELECT project_id FROM project_document WHERE id=? AND delete_time IS NULL", id).Scan(&projectID); err != nil {
		return err
	}
	allowed, err := s.editableProject(ctx, userID, projectID)
	if err != nil {
		return err
	}
	if !allowed {
		return sql.ErrNoRows
	}
	_, err = s.db.ExecContext(ctx, "UPDATE project_document SET delete_time=NOW(6),update_time=NOW(6) WHERE id=?", id)
	return err
}
