from django.db.models import Q

from apps.ai.models import AIKnowledgeBase


def visible_knowledge_bases(user, *, published_only=True):
    queryset = AIKnowledgeBase.objects.all()
    if published_only:
        queryset = queryset.filter(status='published')
    if getattr(user, 'is_superuser', False):
        return queryset

    directly_visible = queryset.filter(
        Q(creator=user) |
        Q(visibility='public') |
        Q(members=user)
    ).values_list('pk', flat=True)
    visible_ids = set(directly_visible)
    department_id = getattr(user, 'did', 0)
    if department_id:
        for knowledge_base in queryset.filter(visibility='department').only('pk', 'department_ids'):
            if department_id in (knowledge_base.department_ids or []):
                visible_ids.add(knowledge_base.pk)
    return queryset.filter(pk__in=visible_ids).distinct()
