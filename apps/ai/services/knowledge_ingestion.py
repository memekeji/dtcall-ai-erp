import hashlib
import io
import re
from datetime import timedelta
from dataclasses import dataclass

from django.db import transaction
from django.db import connection
from django.db import models
from django.db.models import Max
from django.utils import timezone

from apps.ai.models import (
    AIKnowledgeChunk,
    AIKnowledgeDocumentVersion,
    AIKnowledgeIndexJob,
    AIKnowledgeItem,
)
from apps.ai.utils.ai_client import AIClient


@dataclass(slots=True)
class ParsedChunk:
    position: int
    heading: str
    content: str


class KnowledgeChunker:
    def __init__(self, *, chunk_size=900, overlap=120):
        if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
            raise ValueError('分块大小和重叠配置无效')
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk(self, text):
        sections = self._sections(str(text or ''))
        chunks = []
        for heading, content in sections:
            normalized = re.sub(r'\n{3,}', '\n\n', content).strip()
            if not normalized:
                continue
            start = 0
            while start < len(normalized):
                end = min(len(normalized), start + self.chunk_size)
                if end < len(normalized):
                    boundary = max(
                        normalized.rfind('\n', start + self.chunk_size // 2, end),
                        normalized.rfind('。', start + self.chunk_size // 2, end),
                    )
                    if boundary > start:
                        end = boundary + 1
                value = normalized[start:end].strip()
                if value:
                    chunks.append(ParsedChunk(len(chunks), heading, value))
                if end >= len(normalized):
                    break
                start = max(start + 1, end - self.overlap)
        return chunks

    @staticmethod
    def _sections(text):
        sections = []
        heading = ''
        buffer = []
        for line in text.splitlines():
            match = re.match(r'^\s{0,3}#{1,6}\s+(.+?)\s*$', line)
            if match:
                if buffer:
                    sections.append((heading, '\n'.join(buffer)))
                heading = match.group(1).strip()
                buffer = []
            else:
                buffer.append(line)
        if buffer or not sections:
            sections.append((heading, '\n'.join(buffer)))
        return sections


class KnowledgeIngestionService:
    def __init__(self, *, embedder=None, chunker=None, embedding_model='configured'):
        self.embedder = embedder or self._embed
        self.chunker = chunker or KnowledgeChunker()
        self.embedding_model = embedding_model

    @transaction.atomic
    def index_item(self, item_id):
        item = AIKnowledgeItem.objects.select_for_update().get(pk=item_id)
        extracted = self._extract_file(item) if item.file else ''
        body = '\n\n'.join(value for value in [item.content or '', extracted] if value.strip())
        text = f'# {item.title}\n{body}'.strip()
        content_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()
        existing = item.versions.filter(content_hash=content_hash, status='ready').first()
        if existing:
            return existing

        next_version = (item.versions.aggregate(value=Max('version'))['value'] or 0) + 1
        version = AIKnowledgeDocumentVersion.objects.create(
            knowledge_item=item,
            version=next_version,
            content_hash=content_hash,
            status='indexing',
        )
        try:
            parsed_chunks = self.chunker.chunk(text)
            if not parsed_chunks:
                raise ValueError('文档没有可索引内容')
            embeddings = self.embedder([chunk.content for chunk in parsed_chunks])
            if len(embeddings) != len(parsed_chunks):
                raise ValueError('嵌入结果数量与分块数量不一致')
            for chunk, embedding in zip(parsed_chunks, embeddings):
                values = [float(value) for value in embedding]
                AIKnowledgeChunk.objects.create(
                    version=version,
                    position=chunk.position,
                    heading=chunk.heading,
                    content=chunk.content,
                    content_hash=hashlib.sha256(chunk.content.encode('utf-8')).hexdigest(),
                    token_count=max(1, len(chunk.content) // 2),
                    source_metadata={'title': item.title, 'item_id': item.pk},
                    embedding=values,
                    embedding_model=self.embedding_model,
                    embedding_dimension=len(values),
                )
            self._sync_native_vectors(version)
            item.versions.filter(status='ready').exclude(pk=version.pk).update(status='superseded')
            version.status = 'ready'
            version.indexed_at = timezone.now()
            version.save(update_fields=['status', 'indexed_at'])
            return version
        except Exception as exc:
            version.status = 'failed'
            version.error_message = str(exc)[:2000]
            version.save(update_fields=['status', 'error_message'])
            raise

    @staticmethod
    def _embed(texts):
        client = AIClient()
        embedding_model = client.client.model_config.get('embedding')
        if not embedding_model:
            raise ValueError('未配置知识库嵌入模型')
        return [client.embedding(text) for text in texts]

    @staticmethod
    def _extract_file(item):
        extension = (item.file_type or item.file.name.rsplit('.', 1)[-1]).lower()
        item.file.open('rb')
        try:
            content = item.file.read()
        finally:
            item.file.close()
        if extension == 'txt':
            return content.decode('utf-8-sig', errors='replace')
        if extension == 'pdf':
            import fitz
            with fitz.open(stream=content, filetype='pdf') as document:
                return '\n\n'.join(
                    f'## 第 {page.number + 1} 页\n{page.get_text("text")}'
                    for page in document
                )
        if extension == 'docx':
            from docx import Document
            document = Document(io.BytesIO(content))
            values = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                values.extend(' | '.join(cell.text for cell in row.cells) for row in table.rows)
            return '\n'.join(values)
        if extension == 'xlsx':
            import openpyxl
            workbook = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            values = []
            for sheet in workbook.worksheets:
                values.append(f'## 工作表：{sheet.title}')
                values.extend(
                    ' | '.join('' if cell is None else str(cell) for cell in row)
                    for row in sheet.iter_rows(values_only=True)
                    if any(cell not in {None, ''} for cell in row)
                )
            return '\n'.join(values)
        if extension == 'pptx':
            from pptx import Presentation
            presentation = Presentation(io.BytesIO(content))
            values = []
            for index, slide in enumerate(presentation.slides, start=1):
                values.append(f'## 第 {index} 页')
                values.extend(
                    shape.text for shape in slide.shapes
                    if hasattr(shape, 'text') and shape.text.strip()
                )
            return '\n'.join(values)
        raise ValueError(f'不支持索引 {extension} 格式，请转换为 PDF、DOCX、XLSX、PPTX 或 TXT')

    @staticmethod
    def _sync_native_vectors(version):
        if connection.vendor != 'postgresql':
            return
        with connection.cursor() as cursor:
            cursor.execute(
                '''UPDATE ai_knowledge_chunk
                   SET embedding_native = embedding::text::vector
                   WHERE version_id = %s AND embedding IS NOT NULL''',
                [version.pk],
            )


class KnowledgeIndexWorker:
    def __init__(self, *, ingestion_service=None, lease_seconds=300):
        self.ingestion_service = ingestion_service or KnowledgeIngestionService()
        self.lease_seconds = lease_seconds

    def run_once(self, worker_id):
        from apps.system.deployment import require_capability
        require_capability('knowledge')

        # 告警：最老 pending job 超过 5 分钟未处理
        try:
            oldest_pending = AIKnowledgeIndexJob.objects.filter(status='pending').order_by('created_at').first()
            if oldest_pending:
                from django.utils import timezone as _tz
                from datetime import timedelta as _td
                stale_threshold = _tz.now() - _td(minutes=5)
                if oldest_pending.created_at < stale_threshold:
                    pending_count = AIKnowledgeIndexJob.objects.filter(status='pending').count()
                    import logging as _logging
                    _logger = _logging.getLogger(__name__)
                    _logger.error(
                        f"[KnowledgeIndexWorker] 知识索引积压告警：存在 {pending_count} 条 pending job，"
                        f"最老 job={oldest_pending.pk} 创建于 {oldest_pending.created_at}（超过 5 分钟未处理）"
                    )
        except Exception:
            pass

        job = self._claim(worker_id)
        if not job:
            return None
        try:
            if job.cancel_requested:
                job.status = 'cancelled'
            else:
                version = self.ingestion_service.index_item(job.knowledge_item_id)
                job.version = version
                job.status = 'completed'
            job.completed_at = timezone.now()
            job.lease_expires_at = None
            job.save(update_fields=['version', 'status', 'completed_at', 'lease_expires_at'])
        except Exception as exc:
            job.error_message = str(exc)[:2000]
            job.lease_expires_at = None
            if job.attempts >= job.max_attempts:
                job.status = 'failed'
                job.completed_at = timezone.now()
            else:
                job.status = 'pending'
            job.save(update_fields=[
                'status', 'error_message', 'completed_at', 'lease_expires_at'
            ])
        return job

    @transaction.atomic
    def _claim(self, worker_id):
        now = timezone.now()
        queryset = AIKnowledgeIndexJob.objects.select_for_update().filter(
            status__in=['pending', 'running'],
            attempts__lt=models.F('max_attempts'),
        ).filter(
            models.Q(status='pending') |
            models.Q(status='running', lease_expires_at__lt=now)
        ).order_by('created_at')
        job = queryset.first()
        if not job:
            return None
        job.status = 'running'
        job.worker_id = str(worker_id)[:100]
        job.attempts += 1
        job.started_at = job.started_at or now
        job.lease_expires_at = now + timedelta(seconds=self.lease_seconds)
        job.save(update_fields=[
            'status', 'worker_id', 'attempts', 'started_at', 'lease_expires_at'
        ])
        return job
