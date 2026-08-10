package aicore

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
)

type LegacyCRUDStore interface {
	GetKnowledgeBase(context.Context, int64) (KnowledgeBase, error)
	UpdateKnowledgeBase(context.Context, int64, KnowledgeBaseInput) (KnowledgeBase, error)
	DeleteKnowledgeBase(context.Context, int64) error
	GetKnowledgeItem(context.Context, int64) (KnowledgeItem, error)
	UpdateKnowledgeItem(context.Context, int64, KnowledgeItemInput) (KnowledgeItem, error)
	DeleteKnowledgeItem(context.Context, int64) error
	GetChat(context.Context, int64, int64) (Chat, error)
	DeleteChat(context.Context, int64, int64) error
}

func (s MySQLStore) GetKnowledgeBase(ctx context.Context, id int64) (KnowledgeBase, error) {
	items, err := s.ListKnowledgeBases(ctx)
	for _, item := range items {
		if item.ID == id {
			return item, err
		}
	}
	if err != nil {
		return KnowledgeBase{}, err
	}
	return KnowledgeBase{}, sql.ErrNoRows
}

func (s MySQLStore) UpdateKnowledgeBase(ctx context.Context, id int64, in KnowledgeBaseInput) (KnowledgeBase, error) {
	if err := ValidKnowledgeBase(in); err != nil {
		return KnowledgeBase{}, err
	}
	r, err := s.db.ExecContext(ctx, `UPDATE ai_knowledge_base SET name=?,description=?,status=?,visibility=?,department_ids=? WHERE id=?`, in.Name, in.Description, in.Status, in.Visibility, jsonValue(in.DepartmentIDs), id)
	if err != nil {
		return KnowledgeBase{}, err
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return KnowledgeBase{}, errors.New("知识库不存在")
	}
	return s.GetKnowledgeBase(ctx, id)
}

func (s MySQLStore) DeleteKnowledgeBase(ctx context.Context, id int64) error {
	r, err := s.db.ExecContext(ctx, "DELETE FROM ai_knowledge_base WHERE id=?", id)
	if err != nil {
		return err
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return errors.New("知识库不存在")
	}
	return nil
}

func (s MySQLStore) GetKnowledgeItem(ctx context.Context, id int64) (KnowledgeItem, error) {
	var item KnowledgeItem
	var raw []byte
	err := s.db.QueryRowContext(ctx, `SELECT id,knowledge_base_id,title,content,knowledge_type,metadata,status,DATE_FORMAT(created_at,'%Y-%m-%d %H:%i:%s'),DATE_FORMAT(updated_at,'%Y-%m-%d %H:%i:%s') FROM ai_knowledge_item WHERE id=?`, id).Scan(&item.ID, &item.KnowledgeBaseID, &item.Title, &item.Content, &item.KnowledgeType, &raw, &item.Status, &item.CreatedAt, &item.UpdatedAt)
	if err == nil {
		_ = json.Unmarshal(raw, &item.Metadata)
	}
	return item, err
}

func (s MySQLStore) UpdateKnowledgeItem(ctx context.Context, id int64, in KnowledgeItemInput) (KnowledgeItem, error) {
	if err := ValidKnowledgeItem(in); err != nil {
		return KnowledgeItem{}, err
	}
	r, err := s.db.ExecContext(ctx, `UPDATE ai_knowledge_item SET title=?,content=?,knowledge_type=?,metadata=?,status=? WHERE id=?`, in.Title, in.Content, in.KnowledgeType, jsonValue(in.Metadata), in.Status, id)
	if err != nil {
		return KnowledgeItem{}, err
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return KnowledgeItem{}, errors.New("知识条目不存在")
	}
	return s.GetKnowledgeItem(ctx, id)
}

func (s MySQLStore) DeleteKnowledgeItem(ctx context.Context, id int64) error {
	r, err := s.db.ExecContext(ctx, "DELETE FROM ai_knowledge_item WHERE id=?", id)
	if err != nil {
		return err
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return errors.New("知识条目不存在")
	}
	return nil
}

func (s MySQLStore) GetChat(ctx context.Context, id, user int64) (Chat, error) {
	items, err := s.ListChats(ctx, user)
	for _, item := range items {
		if item.ID == id {
			item.Messages, err = s.ListMessages(ctx, id)
			return item, err
		}
	}
	if err != nil {
		return Chat{}, err
	}
	return Chat{}, sql.ErrNoRows
}

func (s MySQLStore) DeleteChat(ctx context.Context, id, user int64) error {
	query := "DELETE FROM ai_chat WHERE id=?"
	args := []any{id}
	if user > 0 {
		query += " AND user_id=?"
		args = append(args, user)
	}
	r, err := s.db.ExecContext(ctx, query, args...)
	if err != nil {
		return err
	}
	if n, _ := r.RowsAffected(); n == 0 {
		return errors.New("会话不存在")
	}
	return nil
}
