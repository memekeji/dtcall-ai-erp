from ._base import *  # noqa: F401,F403


# AI知识库视图
class AIKnowledgeBaseListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIKnowledgeBase
    template_name = 'ai/knowledge_base_list.html'
    context_object_name = 'knowledge_bases'
    permission_required = 'ai.view_aiknowledgebase'
    paginate_by = 10

    def get_queryset(self):
        from ..services.knowledge_permissions import visible_knowledge_bases
        return visible_knowledge_bases(
            self.request.user, published_only=False
        ).select_related('creator').annotate(
            ready_chunk_count=Count(
                'items__versions__chunks',
                filter=Q(items__versions__status='ready'),
                distinct=True,
            ),
            indexing_count=Count(
                'items__index_jobs',
                filter=Q(items__index_jobs__status__in=['pending', 'running']),
                distinct=True,
            ),
            failed_count=Count(
                'items__index_jobs',
                filter=Q(items__index_jobs__status='failed'),
                distinct=True,
            ),
        ).order_by('-created_at')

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
                        "description": obj.description,
                        "status": obj.status,
                        "visibility_display": obj.get_visibility_display(),
                        "item_count": obj.items.count(),
                        "ready_chunks": sum(
                            version.chunks.count()
                            for item in obj.items.all()
                            for version in item.versions.filter(status='ready')
                        ),
                        "indexing_count": obj.items.filter(
                            index_jobs__status__in=['pending', 'running']
                        ).distinct().count(),
                        "failed_count": obj.items.filter(
                            index_jobs__status='failed'
                        ).distinct().count(),
                        "creator__name": obj.creator.name if obj.creator and hasattr(
                            obj.creator,
                            'name') else '',
                        "created_at": obj.created_at.strftime('%Y-%m-%d %H:%M:%S')} for obj in objects]}

            return JsonResponse(data)
        else:
            # 处理HTML请求，返回完整页面
            return super().get(request, *args, **kwargs)


class AIKnowledgeBaseCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIKnowledgeBase
    form_class = AIKnowledgeBaseForm
    template_name = 'ai/knowledge_base_form.html'
    permission_required = 'ai.add_aiknowledgebase'
    success_url = reverse_lazy('ai:knowledge_base_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        return kwargs

    def form_valid(self, form):
        form.instance.creator = self.request.user
        response = super().form_valid(form)
        messages.success(self.request, 'AI知识库创建成功')
        return response


class AIKnowledgeBaseUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIKnowledgeBase
    form_class = AIKnowledgeBaseForm
    template_name = 'ai/knowledge_base_form.html'
    permission_required = 'ai.change_aiknowledgebase'
    success_url = reverse_lazy('ai:knowledge_base_list')

    def get_queryset(self):
        from ..services.knowledge_permissions import visible_knowledge_bases
        queryset = visible_knowledge_bases(self.request.user, published_only=False)
        if not self.request.user.is_superuser:
            queryset = queryset.filter(creator=self.request.user)
        return queryset

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, 'AI知识库更新成功')
        return response


class AIKnowledgeBaseDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIKnowledgeBase
    template_name = 'ai/knowledge_base_confirm_delete.html'
    permission_required = 'ai.delete_aiknowledgebase'
    success_url = reverse_lazy('ai:knowledge_base_list')

    def get_queryset(self):
        from ..services.knowledge_permissions import visible_knowledge_bases
        queryset = visible_knowledge_bases(self.request.user, published_only=False)
        if not self.request.user.is_superuser:
            queryset = queryset.filter(creator=self.request.user)
        return queryset

    def delete(self, request, *args, **kwargs):
        response = super().delete(request, *args, **kwargs)
        messages.success(self.request, 'AI知识库删除成功')
        return response


class AIKnowledgeBaseDetailView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIKnowledgeBase
    template_name = 'ai/knowledge_base_detail.html'
    permission_required = 'ai.view_aiknowledgebase'
    context_object_name = 'knowledge_base'

    def get_queryset(self):
        from ..services.knowledge_permissions import visible_knowledge_bases
        return visible_knowledge_bases(
            self.request.user, published_only=False
        ).select_related('creator')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['knowledge_items'] = self.object.items.select_related('creator').order_by('-created_at')
        from ..models import AIKnowledgeChunk, AIKnowledgeIndexJob
        context['index_stats'] = {
            'ready_chunks': AIKnowledgeChunk.objects.filter(
                version__knowledge_item__knowledge_base=self.object,
                version__status='ready',
            ).count(),
            'pending_jobs': AIKnowledgeIndexJob.objects.filter(
                knowledge_item__knowledge_base=self.object,
                status__in=['pending', 'running'],
            ).count(),
            'failed_jobs': AIKnowledgeIndexJob.objects.filter(
                knowledge_item__knowledge_base=self.object,
                status='failed',
            ).count(),
        }
        return context


# AI知识条目视图
class AIKnowledgeItemListView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIKnowledgeItem
    template_name = 'ai/knowledge_item_list.html'
    context_object_name = 'knowledge_items'
    permission_required = 'ai.view_aiknowledgeitem'
    paginate_by = 10

    def get_queryset(self):
        from ..services.knowledge_permissions import visible_knowledge_bases
        queryset = AIKnowledgeItem.objects.select_related(
            'knowledge_base', 'creator'
        ).filter(
            knowledge_base__in=visible_knowledge_bases(
                self.request.user, published_only=False)
        ).order_by('-created_at')
        knowledge_base_id = self.request.GET.get('knowledge_base')
        if knowledge_base_id:
            return queryset.filter(knowledge_base_id=knowledge_base_id)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from ..services.knowledge_permissions import visible_knowledge_bases
        context['knowledge_bases'] = visible_knowledge_bases(self.request.user)
        return context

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
            data = {"code": 0,
                    "msg": "",
                    "count": paginator.count,
                    "data": [{"id": obj.id,
                              "title": obj.title,
                              "knowledge_type": obj.knowledge_type,
                              "status": obj.status,
                              "knowledge_base__name": obj.knowledge_base.name if obj.knowledge_base and hasattr(obj.knowledge_base,
                                                                                                                'name') else '',
                              "creator__name": obj.creator.name if obj.creator and hasattr(obj.creator,
                                                                                           'name') else '',
                              "created_at": obj.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                              "has_file": True if obj.file else False,
                              "file_name": obj.file.name.split('/')[-1] if obj.file else '',
                              "file_type": obj.file_type if obj.file_type else ''} for obj in objects]}

            return JsonResponse(data)
        else:
            # 处理HTML请求，返回完整页面
            return super().get(request, *args, **kwargs)


class AIKnowledgeItemCreateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    model = AIKnowledgeItem
    form_class = AIKnowledgeItemForm
    template_name = 'ai/knowledge_item_form.html'
    permission_required = 'ai.add_aiknowledgeitem'

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 添加所有知识库到上下文
        context['knowledge_bases'] = AIKnowledgeBase.objects.all()
        return context

    def form_valid(self, form):
        try:
            form.instance.creator = self.request.user
            form.instance.uploaded_by = self.request.user
            form.save()
            if self.request.headers.get(
                    'X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse(
                    {'status': 'success', 'message': '知识条目已保存，索引任务已进入队列'})
            else:
                messages.success(self.request, '知识条目已保存，索引任务已进入队列')
                return redirect('ai:knowledge_item_list')
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"创建知识库条目失败: {str(e)}")

            error_msg = "操作失败，请稍后重试"
            if self.request.headers.get(
                    'X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'status': 'error', 'message': error_msg})
            else:
                messages.error(self.request, error_msg)
                return self.form_invalid(form)


class AIKnowledgeItemUpdateView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        UpdateView):
    model = AIKnowledgeItem
    form_class = AIKnowledgeItemForm
    template_name = 'ai/knowledge_item_form.html'
    permission_required = 'ai.change_aiknowledgeitem'
    success_url = reverse_lazy('ai:knowledge_item_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # 添加所有知识库到上下文
        context['knowledge_bases'] = AIKnowledgeBase.objects.all()
        return context

    def form_valid(self, form):
        try:
            form.save()
            if self.request.headers.get(
                    'X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse(
                    {'status': 'success', 'message': '知识条目已更新，索引任务已进入队列'})
            else:
                messages.success(self.request, '知识条目已更新，索引任务已进入队列')
                return redirect('ai:knowledge_item_list')
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"更新知识库条目失败: {str(e)}")

            error_msg = "操作失败，请稍后重试"
            if self.request.headers.get(
                    'X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'status': 'error', 'message': error_msg})
            else:
                messages.error(self.request, error_msg)
                return self.form_invalid(form)


class AIKnowledgeItemDeleteView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DeleteView):
    model = AIKnowledgeItem
    template_name = 'ai/knowledge_item_confirm_delete.html'
    permission_required = 'ai.delete_aiknowledgeitem'
    success_url = reverse_lazy('ai:knowledge_item_list')

    def delete(self, request, *args, **kwargs):
        # 执行删除操作
        super().delete(request, *args, **kwargs)
        messages.success(self.request, '知识条目删除成功')

        # 检查是否是AJAX请求
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            # 返回JSON响应
            return JsonResponse({'status': 'success', 'message': '知识条目删除成功'})
        else:
            # 返回重定向响应
            return HttpResponseRedirect(self.success_url)

    def post(self, request, *args, **kwargs):
        # 处理POST请求，调用delete方法
        return self.delete(request, *args, **kwargs)


class AIKnowledgeItemDetailView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        DetailView):
    model = AIKnowledgeItem
    template_name = 'ai/knowledge_item_detail.html'
    permission_required = 'ai.view_aiknowledgeitem'
    context_object_name = 'knowledge_item'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # 获取知识条目的向量信息
        knowledge_item = self.get_object()
        try:
            vector_record = AIKnowledgeVector.objects.get(
                knowledge_item=knowledge_item)
            context['vector_info'] = {
                'exists': True,
                'dimension': vector_record.dimension,
                'created_at': vector_record.created_at,
                'updated_at': vector_record.updated_at,
                'vector_size': len(
                    vector_record.vector) if vector_record.vector else 0}
        except AIKnowledgeVector.DoesNotExist:
            context['vector_info'] = {
                'exists': False
            }

        return context


class AIKnowledgeSearchView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        ListView):
    model = AIKnowledgeItem
    template_name = 'ai/knowledge_search.html'
    permission_required = 'ai.view_aiknowledgeitem'

    def get_queryset(self):
        query = self.request.GET.get('q', '')
        if not query:
            return AIKnowledgeItem.objects.none()

        return AIKnowledgeItem.objects.select_related('knowledge_base', 'creator').filter(
            content__icontains=query,
            status='published'
        ).order_by('-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['query'] = self.request.GET.get('q', '')
        return context
# 文件解析视图
class ParseFileContentView(
        LoginRequiredMixin,
        PermissionRequiredMixin,
        CreateView):
    """文件内容解析视图"""
    permission_required = 'ai.add_aiknowledgeitem'

    def post(self, request, *args, **kwargs):
        """处理文件上传和解析"""
        try:
            if 'file' not in request.FILES:
                return JsonResponse({'status': 'error', 'message': '未找到上传的文件'})

            uploaded_file = request.FILES['file']
            file_name = uploaded_file.name
            file_extension = file_name.split('.')[-1].lower()

            # 读取文件内容
            file_content = uploaded_file.read()

            # 根据文件类型选择解析方法
            parsed_content = ''

            if file_extension == 'txt':
                # 解析TXT文件
                parsed_content = file_content.decode('utf-8', errors='ignore')
            elif file_extension in ['doc', 'docx']:
                # 解析Word文件
                try:
                    from docx import Document
                    from io import BytesIO

                    doc = Document(BytesIO(file_content))
                    for para in doc.paragraphs:
                        parsed_content += para.text + '\n'
                except Exception as e:
                    logger.error(f'Word文件解析失败: {str(e)}')
                    return JsonResponse(
                        {'status': 'error', 'message': 'Word文件解析失败，请检查文件内容后重试'})
            elif file_extension in ['pdf']:
                # 解析PDF文件
                try:
                    import PyPDF2
                    from io import BytesIO

                    pdf_reader = PyPDF2.PdfReader(BytesIO(file_content))
                    for page in pdf_reader.pages:
                        parsed_content += page.extract_text() + '\n'
                except Exception as e:
                    logger.error(f'PDF文件解析失败: {str(e)}')
                    return JsonResponse(
                        {'status': 'error', 'message': 'PDF文件解析失败，请检查文件内容后重试'})
            elif file_extension in ['xls', 'xlsx']:
                # 解析Excel文件
                try:
                    import openpyxl
                    from io import BytesIO

                    workbook = openpyxl.load_workbook(BytesIO(file_content))
                    for sheet_name in workbook.sheetnames:
                        sheet = workbook[sheet_name]
                        parsed_content += f'=== {sheet_name} ===\n'
                        for row in sheet.iter_rows(values_only=True):
                            # 过滤掉空行
                            if any(
                                    cell is not None and cell != '' for cell in row):
                                row_content = '\t'.join(
                                    [str(cell) if cell is not None else '' for cell in row])
                                parsed_content += row_content + '\n'
                except Exception as e:
                    logger.error(f'Excel文件解析失败: {str(e)}')
                    return JsonResponse(
                        {'status': 'error', 'message': 'Excel文件解析失败，请检查文件内容后重试'})
            elif file_extension in ['ppt', 'pptx']:
                # 解析PPT文件
                try:
                    from pptx import Presentation
                    from io import BytesIO

                    presentation = Presentation(BytesIO(file_content))
                    for i, slide in enumerate(presentation.slides, 1):
                        parsed_content += f'=== 幻灯片 {i} ===\n'
                        for shape in slide.shapes:
                            if hasattr(shape, 'text'):
                                parsed_content += shape.text + '\n'
                except Exception as e:
                    logger.error(f'PPT文件解析失败: {str(e)}')
                    return JsonResponse(
                        {'status': 'error', 'message': 'PPT文件解析失败，请检查文件内容后重试'})
            else:
                return JsonResponse(
                    {'status': 'error', 'message': f'不支持的文件类型: {file_extension}'})

            # 返回解析结果
            return JsonResponse({
                'status': 'success',
                'content': parsed_content,
                'file_name': file_name,
                'file_extension': file_extension
            })
        except Exception as e:
            logger.error(f'文件解析失败: {str(e)}')
            return JsonResponse(
                {'status': 'error', 'message': '文件解析失败，请检查文件后重试'})
class KnowledgeBaseListAPIView(View):
    """知识库列表API - 获取可用的知识库"""

    def get(self, request):
        """获取知识库列表"""
        try:
            from ..models import AIKnowledgeBase
            knowledge_bases = AIKnowledgeBase.objects.filter(
                status='published'
            ).values('id', 'name', 'description')

            kb_list = []
            for kb in knowledge_bases:
                kb_list.append({
                    'id': str(kb['id']),
                    'title': kb['name'],
                    'description': kb['description'] or '',
                    'knowledge_type': 'generic'
                })

            return JsonResponse({
                'success': True,
                'data': kb_list,
                'total': len(kb_list)
            })

        except Exception as e:
            logger.error(f'获取知识库列表失败: {e}', exc_info=True)
            return JsonResponse({
                'success': False,
                'error': '获取知识库列表失败，请稍后重试'
            }, status=500)
