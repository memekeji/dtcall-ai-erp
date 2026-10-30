import json
import queue
import threading

from django.http import HttpResponse
from django.http import StreamingHttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.template.loader import get_template
from django.views.decorators.http import require_http_methods

from apps.system.database_setup import (
    apply_database_config,
    build_database_config,
    create_initial_admin,
    current_form_values,
    get_database_state,
    has_initial_admin,
    initialize_system_seed_data,
    normalize_admin_form_data,
    run_base_migrations,
    save_database_environment,
    test_database_config,
    validate_initial_admin_input,
)


@require_http_methods(['GET', 'POST'])
def database_setup_view(request):
    state = get_database_state(force=True)
    admin_ready = has_initial_admin()
    if state.is_locked and admin_ready:
        return redirect('/')

    if request.method == 'POST':
        return StreamingHttpResponse(
            _database_setup_progress(_posted_values(request)),
            content_type='application/x-ndjson; charset=utf-8',
            headers={
                'Cache-Control': 'no-cache, no-transform',
                'X-Accel-Buffering': 'no',
            },
        )

    context = {
        'csrf_token': get_token(request),
        'state': state,
        'values': current_form_values(),
        'errors': [],
        'success': False,
        'admin_ready': admin_ready,
    }

    template = get_template('setup/database.html')
    return HttpResponse(template.render(context))


def _database_setup_progress(values):
    def event(kind, **payload):
        return json.dumps({'type': kind, **payload}, ensure_ascii=False) + '\n'

    try:
        yield event('progress', percent=6, status='正在校验管理员信息')
        validate_initial_admin_input(values)

        yield event('progress', percent=14, status='正在检查数据库配置')
        config = build_database_config(values)

        yield event('progress', percent=22, status='正在验证数据库连接')
        test_database_config(config)

        yield event('progress', percent=30, status='数据库连接成功，正在保存配置')
        save_database_environment(values)
        apply_database_config(config)

        messages = queue.Queue()
        result = {}

        def migrate():
            try:
                result['state'] = run_base_migrations(
                    progress_callback=lambda line: messages.put(('log', line))
                )
            except Exception as exc:
                result['error'] = exc
            finally:
                from django.db import connections
                connections.close_all()
                messages.put(None)

        yield event('progress', percent=36, status='正在检查并迁移数据库结构')
        migration_thread = threading.Thread(target=migrate, name='database-setup-migration')
        migration_thread.start()
        migration_count = 0
        while True:
            try:
                message = messages.get(timeout=2)
            except queue.Empty:
                yield event('progress', percent=min(90, 36 + migration_count), status='数据库迁移进行中')
                continue
            if message is None:
                break
            migration_count += 1
            yield event(
                'log',
                percent=min(92, 36 + migration_count),
                status=message[1],
            )
        migration_thread.join()

        if 'error' in result:
            raise result['error']
        migrated_state = result['state']
        if not migrated_state.is_locked:
            missing = list(migrated_state.missing_tables[:8])
            missing.extend(
                f'{table}.{column}'
                for table, columns in migrated_state.missing_columns.items()
                for column in columns[:3]
            )
            detail = '、'.join(missing)
            raise RuntimeError(
                '数据库结构检查未通过，请确认数据库账号具有建表和改表权限。'
                + (f'仍缺少：{detail}' if detail else '')
            )

        yield event('progress', percent=93, status='正在初始化系统菜单与权限数据')
        initialize_system_seed_data(force=True)

        yield event('progress', percent=95, status='数据库结构完整，正在创建管理员')
        if not has_initial_admin():
            create_initial_admin(values)

        yield event('complete', percent=100, status='初始化完成，正在进入系统')
    except Exception as exc:
        yield event('error', status=str(exc))


def _posted_values(request):
    engine = request.POST.get('DATABASE_ENGINE', 'postgresql').strip()
    is_sqlite = engine.lower() in ('sqlite', 'sqlite3')
    default_name = 'db.sqlite3' if is_sqlite else 'dtcall'
    values = {
        'DATABASE_ENGINE': engine,
        'DATABASE_HOST': request.POST.get('DATABASE_HOST', '').strip(),
        'DATABASE_PORT': request.POST.get('DATABASE_PORT', '').strip(),
        'DATABASE_NAME': (
            request.POST.get('DATABASE_NAME', '').strip() or default_name
        ),
        'DATABASE_USER': request.POST.get('DATABASE_USER', '').strip(),
        'DATABASE_PASSWORD': request.POST.get('DATABASE_PASSWORD', '').strip(),
    }
    values.update(normalize_admin_form_data(request.POST))
    if is_sqlite:
        values.update({
            'DATABASE_HOST': '',
            'DATABASE_PORT': '',
            'DATABASE_USER': '',
            'DATABASE_PASSWORD': '',
        })
    return values
