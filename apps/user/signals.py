from django.db import transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver
from apps.common.test_data_context import is_test_data_generation

from apps.department.models import Department
from apps.user.auth_backend import clear_user_permission_cache
from apps.user.models import Admin


@receiver(pre_save, sender=Admin)
def remember_employee_department(sender, instance, **kwargs):
    fields = kwargs.get('update_fields')
    instance._permission_cache_previous_department_id = instance.did
    if instance.pk and not kwargs.get('raw') and (fields is None or 'did' in fields):
        instance._permission_cache_previous_department_id = sender.objects.using(kwargs['using']).filter(
            pk=instance.pk,
        ).values_list('did', flat=True).first()


@receiver(post_save, sender=Admin)
@receiver(post_delete, sender=Admin)
def clear_employee_permission_cache(sender, instance, **kwargs):
    if kwargs.get('raw'):
        return
    previous_department_id = getattr(
        instance, '_permission_cache_previous_department_id', None,
    )
    if 'created' not in kwargs or (not kwargs['created'] and previous_department_id != instance.did):
        invalidate_user(instance.pk, instance.did, kwargs['using'])
        if previous_department_id != instance.did:
            invalidate_user(instance.pk, previous_department_id, kwargs['using'])


def invalidate_user(user_id, department_id, using):
    if is_test_data_generation():
        return
    clear_user_permission_cache(user_id, department_id)
    if transaction.get_connection(using).in_atomic_block:
        transaction.on_commit(lambda: clear_user_permission_cache(user_id, department_id), using=using)


@receiver(m2m_changed, sender=Admin.groups.through)
@receiver(m2m_changed, sender=Admin.user_permissions.through)
def clear_changed_employee_grants(sender, instance, action, reverse, model, pk_set, using, **kwargs):
    if not reverse:
        if action in {'post_add', 'post_remove', 'post_clear'}:
            invalidate_user(instance.pk, instance.did, using)
        return
    if action == 'pre_clear':
        instance._permission_cache_users = list(instance.admin_set.using(using).values_list('pk', 'did'))
    elif action == 'post_clear':
        for user_id, did in instance._permission_cache_users:
            invalidate_user(user_id, did, using)
    elif action in {'post_add', 'post_remove'}:
        for user_id, did in model.objects.using(using).filter(pk__in=pk_set).values_list('pk', 'did'):
            invalidate_user(user_id, did, using)


@receiver(post_save, sender=Department)
@receiver(post_delete, sender=Department)
def clear_department_permission_cache(sender, instance, using, **kwargs):
    if kwargs.get('raw') or kwargs.get('created'):
        return
    for user_id in Admin.objects.using(using).filter(did=instance.pk).values_list('pk', flat=True):
        invalidate_user(user_id, instance.pk, using)
