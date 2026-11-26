import math


class VectorBackendError(RuntimeError):
    pass


class SQLiteVectorBackend:
    def __init__(self, *, max_vectors=5000):
        self.max_vectors = max_vectors

    def search(self, query_vector, candidates, *, limit=10):
        candidates = list(candidates)
        if len(candidates) > self.max_vectors:
            raise VectorBackendError(
                f'本地向量检索容量上限为 {self.max_vectors} 条，请使用 PostgreSQL + pgvector')
        query_norm = math.sqrt(sum(value * value for value in query_vector))
        if not query_norm:
            return []
        results = []
        for item_id, vector in candidates:
            if len(vector) != len(query_vector):
                continue
            vector_norm = math.sqrt(sum(value * value for value in vector))
            score = 0.0 if not vector_norm else sum(
                left * right for left, right in zip(query_vector, vector)
            ) / (query_norm * vector_norm)
            results.append((item_id, float(score)))
        results.sort(key=lambda result: result[1], reverse=True)
        return results[:limit]


class PostgresVectorBackend:
    """Uses pgvector cosine distance against JSON vectors cast at query time.

    A native vector column and HNSW index are installed by the PostgreSQL
    deployment migration once the configured embedding dimension is fixed.
    """

    def search(self, query_vector, *, visible_chunk_ids, limit=10):
        from django.db import connection

        if connection.vendor != 'postgresql':
            raise VectorBackendError('PostgreSQL 向量后端只能在 PostgreSQL 上使用')
        ids = list(visible_chunk_ids)
        if not ids:
            return []
        vector_literal = '[' + ','.join(str(float(value)) for value in query_vector) + ']'
        dimension = len(query_vector)
        if dimension <= 0 or dimension > 65535:
            raise VectorBackendError('查询向量维度无效')
        placeholders = ','.join(['%s'] * len(ids))
        sql = f'''SELECT id, 1 - (embedding_native::vector({dimension}) <=> %s::vector({dimension})) AS score
                  FROM ai_knowledge_chunk
                  WHERE id IN ({placeholders}) AND embedding_native IS NOT NULL
                    AND embedding_dimension = %s
                  ORDER BY embedding_native::vector({dimension}) <=> %s::vector({dimension}) LIMIT %s'''
        with connection.cursor() as cursor:
            cursor.execute(
                sql,
                [vector_literal, *ids, len(query_vector), vector_literal, limit],
            )
            return [(row[0], float(row[1])) for row in cursor.fetchall()]
