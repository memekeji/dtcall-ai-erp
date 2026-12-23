from ._base import *  # noqa: F401,F403


# AI模型配置视图
class AIModelConfigListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIModelConfig
    template_name = 'ai/model_config_list.html'
    context_object_name = 'model_configs'
    permission_required = 'ai.view_aimodelconfig'
    paginate_by = 10

    def get_queryset(self):
        return AIModelConfig.objects.order_by('-created_at')

    def get(self, request, *args, **kwargs):
        # 检查是否为AJAX请求
        # 只通过X-Requested-With头判断，避免accepts导致的问题
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            # 处理AJAX请求，返回JSON数据
            queryset = self.get_queryset()
            paginator = Paginator(queryset, self.paginate_by)

            page = request.GET.get('page')
            objects = paginator.get_page(page)

            # 构造Layui表格需要的数据格式
            data = {
                "code": 0,
                "msg": "",
                "count": paginator.count,
                "data": [
                    {
                        "id": obj.id,
                        "name": obj.name,
                        "api_base": obj.base_url,
                        "model_names": obj.model_names or [],
                        "is_default": obj.is_default,
                        "is_active": obj.is_active,
                        "created_at": obj.created_at.strftime('%Y-%m-%d %H:%M:%S')
                    } for obj in objects
                ]
            }

            return JsonResponse(data)
        else:
            # 处理HTML请求，返回完整页面
            return super().get(request, *args, **kwargs)


class AIModelDiscoveryView(LoginRequiredMixin, View):
    permission_required = ('ai.add_aimodelconfig', 'ai.change_aimodelconfig')

    def post(self, request):
        if not any(request.user.has_perm(code) for code in ('ai.add_aimodelconfig', 'ai.change_aimodelconfig')):
            return JsonResponse({'success': False, 'message': '没有模型配置权限'}, status=403)
        form = AIModelConfigForm(data={
            'name': 'model-discovery', 'model_names': 'model-discovery',
            'api_base': request.POST.get('api_base', ''),
            'api_key': request.POST.get('api_key', ''),
        })
        if not form.is_valid():
            return JsonResponse({'success': False, 'message': '请检查接口地址和 API 密钥',
                                 'errors': form.errors.get_json_data()}, status=400)
        try:
            client = AIClient.from_config({'api_base': form.cleaned_data['api_base'],
                                          'api_key': form.cleaned_data.get('api_key', '')})
            client.max_retries = 0
            models = client.list_models()
        except AIClientError as exc:
            status = f'（HTTP {exc.status_code}）' if exc.status_code else ''
            return JsonResponse({'success': False, 'message': f'获取模型列表失败{status}，请检查地址、密钥和模型服务',
                                 'error_code': exc.error_code}, status=502)
        except (ValueError, TypeError):
            return JsonResponse({'success': False, 'message': '模型服务返回的数据格式无效'}, status=502)
        return JsonResponse({'success': True, 'models': models,
                             'message': f'已获取 {len(models)} 个模型' if models else '当前接口没有返回可用模型'})


class AIModelConfigCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIModelConfig
    form_class = AIModelConfigForm
    template_name = 'ai/model_config_form.html'
    permission_required = 'ai.add_aimodelconfig'
    success_url = reverse_lazy('ai:model_config_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        invalidate_ai_model_runtime_cache(self.object.id)
        messages.success(self.request, 'AI模型配置创建成功')
        return response


class AIModelConfigUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIModelConfig
    form_class = AIModelConfigForm
    template_name = 'ai/model_config_form.html'
    permission_required = 'ai.change_aimodelconfig'
    success_url = reverse_lazy('ai:model_config_list')

    def form_valid(self, form):
        response = super().form_valid(form)
        invalidate_ai_model_runtime_cache(self.object.id)
        messages.success(self.request, 'AI模型配置更新成功')
        return response


class AIModelConfigDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIModelConfig
    template_name = 'ai/model_config_confirm_delete.html'
    permission_required = 'ai.delete_aimodelconfig'
    success_url = reverse_lazy('ai:model_config_list')

    def delete(self, request, *args, **kwargs):
        model_id = self.get_object().id
        response = super().delete(request, *args, **kwargs)
        invalidate_ai_model_runtime_cache(model_id)
        messages.success(self.request, 'AI模型配置删除成功')
        return response


class AIModelConfigDetailView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIModelConfig
    template_name = 'ai/model_config_detail.html'
    context_object_name = 'model_config'
    permission_required = 'ai.view_aimodelconfig'


class AIModelConfigValidateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIModelConfig
    permission_required = 'ai.view_aimodelconfig'

    def get(self, request, *args, **kwargs):
        return self.validate_connection()

    def post(self, request, *args, **kwargs):
        return self.validate_connection()

    def validate_connection(self):
        model_config = self.get_object()
        logger = logging.getLogger(__name__)
        display_base_url = self._get_base_url(model_config)
        try:
            logger.info(f"测试AI模型连接 - 模型ID: {model_config.id}")
            logger.info(
                f"模型配置 - 基础URL: {display_base_url}")
            logger.info(f"API密钥: {'***' if model_config.api_key else '未配置'}")

            client = AIClient(model_config_id=model_config.id)
            result = self._run_model_validation(client, model_config)
            display_result = self._format_validation_result(result)
            logger.info(f"AI模型连接成功 - 模型ID: {model_config.id}, 模型: {model_config.primary_model_name()}")
            return JsonResponse({
                'status': 'success',
                'message': '连接成功',
                'result': display_result,
                'details': {
                    'provider': model_config.provider,
                    'base_url': display_base_url,
                    'model_name': self._get_primary_model_name(model_config),
                    'model_names': self._get_model_names(model_config),
                }
            })
        except AIClientError as e:
            import traceback
            logger.error(f"AI模型连接失败 - 模型ID: {model_config.id}")
            logger.error(f"错误类型: {type(e).__name__}")
            logger.error(f"错误详情: {str(e)}")
            logger.error(f"完整错误堆栈: {traceback.format_exc()}")
            logger.error(
                f"模型配置 - 基础URL: {display_base_url}")

            error_payload = self._build_validation_error_payload(model_config, e)
            return JsonResponse(error_payload)
        except Exception as e:
            import traceback
            logger.error(f"AI模型连接失败 - 模型ID: {model_config.id}")
            logger.error(f"错误类型: {type(e).__name__}")
            logger.error(f"错误详情: {str(e)}")
            logger.error(f"完整错误堆栈: {traceback.format_exc()}")
            logger.error(
                f"模型配置 - 基础URL: {display_base_url}")
            error_payload = self._build_validation_error_payload(model_config, e)
            return JsonResponse(error_payload)

    def _get_base_url(self, model_config):
        return getattr(model_config, 'base_url', None) or getattr(model_config, 'api_base', '')

    def _run_model_validation(self, client, model_config):
        test_message = [{"role": "user", "content": "你好，这是一个连接测试。"}]
        return client.chat_completion(
            test_message,
            model=self._get_primary_model_name(model_config),
        )

    def _get_primary_model_name(self, model_config):
        if hasattr(model_config, 'primary_model_name'):
            return model_config.primary_model_name()
        names = getattr(model_config, 'model_names', None) or []
        return names[0] if names else getattr(model_config, 'model_name', 'gpt-4o-mini')

    def _get_model_names(self, model_config):
        names = getattr(model_config, 'model_names', None) or []
        return list(names) if isinstance(names, (list, tuple)) else []

    def _format_validation_result(self, result):
        if isinstance(result, (list, tuple)):
            return f"向量维度: {len(result)}"
        text = str(result or '')
        return text[:50] + '...' if len(text) > 50 else text

    def _build_validation_error_payload(self, model_config, error):
        error_type = type(error).__name__
        status_code = getattr(error, 'status_code', None)
        error_code = getattr(error, 'error_code', None)
        detail = getattr(error, 'detail', None) or str(error)
        message = self._build_validation_message(error_type, status_code, detail)
        return {
            'status': 'error',
            'message': message,
            'details': {
                'provider': model_config.provider,
                'base_url': self._get_base_url(model_config),
                'model_name': self._get_primary_model_name(model_config),
                'model_names': self._get_model_names(model_config),
                'error_type': error_type,
                'error_code': error_code,
                'status_code': status_code,
                'detail': detail[:500] if isinstance(detail, str) else str(detail),
                'suggestion': self._get_error_suggestion(
                    error_type,
                    model_config,
                    status_code=status_code,
                    error_code=error_code,
                    detail=detail,
                )
            }
        }

    def _is_model_channel_error(self, detail):
        detail_lower = str(detail or '').lower()
        return (
            'no available channel for model' in detail_lower
            or 'model_not_found' in detail_lower
            or 'model not found' in detail_lower
        )

    def _build_validation_message(self, error_type, status_code=None, detail=None):
        if self._is_model_channel_error(detail):
            return '连接失败：当前模型在所选渠道不可用'
        if status_code == 401:
            return '连接失败：API 密钥无效或已过期'
        if status_code == 403:
            return '连接失败：当前密钥无权访问该模型或接口'
        if status_code == 404:
            return '连接失败：API 地址或模型接口不存在'
        if status_code == 429:
            return '连接失败：请求过于频繁或额度已耗尽'
        if status_code == 500:
            return '连接失败：模型服务端返回 500 错误'
        if status_code == 502:
            return '连接失败：模型网关返回 502 错误'
        if status_code == 503:
            return '连接失败：模型服务暂时不可用（503）'
        if status_code == 504:
            return '连接失败：模型服务网关超时（504）'
        if error_type == 'AIClientError':
            return '连接失败，请检查模型配置或稍后重试'
        return '连接失败，请检查模型配置后重试'

    def _get_error_suggestion(self, error_type, model_config, status_code=None, error_code=None, detail=None):
        """根据错误类型提供修复建议"""
        if self._is_model_channel_error(detail):
            return (
                f'当前渠道未返回模型 {self._get_primary_model_name(model_config)} 的可用实例。'
                '请确认模型名称是否与服务商控制台完全一致、该模型是否已开通，'
                '或检查该服务商是否要求使用 /responses 等特定 OpenAI 兼容接口。'
            )
        if status_code == 401:
            return '请检查数据库中保存的 API 密钥是否正确、是否已过期，并确认该密钥属于当前服务地址'
        if status_code == 403:
            return '请确认当前密钥已开通目标模型权限，并检查服务商侧访问控制设置'
        if status_code == 404:
            return f'请检查 API 地址或兼容路径是否正确。当前配置地址：{self._get_base_url(model_config)}'
        if status_code == 429:
            return '请检查调用频率限制、账户余额或套餐额度'
        if status_code in {500, 502, 503, 504}:
            return '模型服务端暂时异常，建议稍后重试；若持续失败，请联系模型服务提供方检查网关和实例状态'
        if error_code == 'timeout':
            return '请求超时，请检查网络连通性、代理配置或服务响应速度'
        if error_code == 'connection_error':
            return f'无法连接到模型服务，请检查网络、DNS、代理或服务地址。当前配置地址：{self._get_base_url(model_config)}'
        suggestions = {
            'ConnectionError': '请检查网络连接是否正常，以及API地址是否正确',
            'TimeoutError': '请求超时，请检查网络连接或API地址是否正确',
            'HTTPError': f'HTTP请求失败，请检查API地址是否正确。当前配置的地址是: {self._get_base_url(model_config)}',
            'AIClientError': 'AI客户端错误，请检查API密钥和API地址是否正确',
            'KeyError': 'API响应格式错误，请检查API地址是否正确',
            'ValueError': '参数错误，请检查模型配置是否正确',
            'ImportError': '缺少依赖库，请安装相关依赖',
            'AttributeError': '代码错误，请联系开发人员',
            'TypeError': '类型错误，请检查API地址格式是否正确'}

        return suggestions.get(error_type, '请检查模型配置是否正确，特别是API地址和API密钥')


class ListAvailableAIProvidersView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    permission_required = 'ai.view_aimodelconfig'

    def get(self, request, *args, **kwargs):
        providers = AIModelConfig.PROVIDERS
        return JsonResponse(
            {'providers': [{'value': p[0], 'label': p[1]} for p in providers]})
class ModelConfigListAPIView(View):
    """模型配置列表API - 获取可用的AI模型配置"""

    def get(self, request):
        """获取模型配置列表"""
        try:
            model_configs = AIModelConfig.get_active_runtime_configs()

            model_list = [{
                'id': str(config['id']),
                'name': config['name'],
                'api_base': config.get('api_base', ''),
                'model_names': config.get('model_names', []),
                'is_default': config.get('is_default', False),
            } for config in model_configs]

            return JsonResponse({
                'success': True,
                'data': model_list,
                'total': len(model_list)
            })

        except Exception as e:
            logger.error(f'获取模型配置列表失败: {e}', exc_info=True)
            return JsonResponse({
                'success': False,
                'error': '获取模型配置列表失败，请稍后重试'
            }, status=500)
