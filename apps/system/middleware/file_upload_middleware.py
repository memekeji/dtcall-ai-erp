from django.http import JsonResponse
from apps.system.config_service import config_service

# 扩展名黑名单（可执行/注入类型）
_EXT_BLACKLIST = {
    '.html', '.htm', '.svg', '.js', '.php', '.phtml',
    '.py', '.sh', '.exe', '.bat', '.cmd', '.ps1', '.jar', '.war',
}

# 可嗅探的二进制扩展名及其 magic bytes（元组列表，任一匹配即通过）
_MAGIC_MAP = {
    '.pdf':  [b'%PDF'],
    '.png':  [b'\x89PNG'],
    '.jpg':  [b'\xff\xd8\xff'],
    '.jpeg': [b'\xff\xd8\xff'],
    '.gif':  [b'GIF8'],
    '.docx': [b'PK\x03\x04'],
    '.xlsx': [b'PK\x03\x04'],
    '.pptx': [b'PK\x03\x04'],
    '.zip':  [b'PK\x03\x04'],
    '.rar':  [b'Rar!'],
    '.7z':   [b'\x37\x7a'],
}

# 允许跳过嗅探的纯文本扩展名
_TEXT_EXTS = {'.txt', '.csv', '.md'}

# 已知允许（但不可嗅探）的老版 Office 格式及其他
# doc/xls/ppt 等允许通过，但无 magic 验证（后续可加）
_KNOWN_BINARY_EXTS = set(_MAGIC_MAP.keys()) | _TEXT_EXTS | {
    '.doc', '.xls', '.ppt', '.mp3', '.mp4', '.wav',
}


def _check_magic(file_obj, ext):
    """读取前8字节与 magic bytes 对比，完成后 seek(0)。"""
    signatures = _MAGIC_MAP.get(ext)
    if not signatures:
        return True  # 无规则，放行
    try:
        header = file_obj.file.read(8)
        file_obj.file.seek(0)
    except Exception:
        return False
    return any(header.startswith(sig) for sig in signatures)


class FileUploadSizeMiddleware:
    """文件上传大小限制中间件，动态读取系统配置。
    同时校验扩展名黑名单与 magic bytes（无新增第三方依赖）。
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # 处理文件上传请求
        if request.method == 'POST' and request.FILES:
            # 获取配置的最大上传大小（MB）
            max_size_mb = config_service.get_int_config('attachment_size', 5)
            max_size_bytes = max_size_mb * 1024 * 1024

            for file_name, file in request.FILES.items():
                # 1. 大小校验
                if file.size > max_size_bytes:
                    return JsonResponse({
                        'status': 'error',
                        'message': f'文件 {file_name} 大小超过限制，最大允许 {max_size_mb}MB',
                        'code': 413
                    }, status=413)

                # 2. 扩展名黑名单
                import os
                _, ext = os.path.splitext(file.name.lower())
                if ext in _EXT_BLACKLIST:
                    return JsonResponse({
                        'status': 'error',
                        'message': f'不允许上传 {ext} 类型的文件',
                        'code': 415
                    }, status=415)

                # 3. magic bytes 白名单嗅探（已知二进制类型必须匹配）
                if ext in _MAGIC_MAP:
                    if not _check_magic(file, ext):
                        return JsonResponse({
                            'status': 'error',
                            'message': f'文件 {file_name} 内容与扩展名 {ext} 不符，拒绝上传',
                            'code': 415
                        }, status=415)

        response = self.get_response(request)
        return response

