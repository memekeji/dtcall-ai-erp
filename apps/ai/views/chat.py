from ._base import *  # noqa: F401,F403


# AI聊天视图
class AIChatView(LoginRequiredMixin, ListView):
    model = AIChat
    template_name = 'ai/chat.html'

    def get_queryset(self):
        return AIChat.objects.select_related('user').filter(
            user=self.request.user).order_by('-updated_at')

    def get(self, request, *args, **kwargs):
        referrer = request.META.get('HTTP_REFERER')
        if referrer:
            request.session['ai_last_referrer'] = referrer
        # 处理JSON请求，返回聊天会话列表
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            queryset = self.get_queryset()
            chats = [
                {
                    'id': chat.id,
                    'title': chat.title,
                    'created_at': chat.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                    'updated_at': chat.updated_at.strftime('%Y-%m-%d %H:%M:%S')
                } for chat in queryset
            ]
            return JsonResponse(chats, safe=False)
        return super().get(request, *args, **kwargs)


class AIChatDetailView(
        LoginRequiredMixin,
        DetailView):
    model = AIChat
    template_name = 'ai/chat_detail.html'
    context_object_name = 'chat'

    def get_queryset(self):
        return AIChat.objects.filter(user=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['messages'] = self.object.messages.order_by('created_at')
        return context

    def get(self, request, *args, **kwargs):
        # 处理JSON请求，返回聊天会话数据
        if 'attachment' in request.GET:
            from base64 import b64decode
            from django.http import Http404

            chat = self.get_object()
            message_id = request.GET.get('message', '')
            index = request.GET['attachment']
            if not message_id.isascii() or not message_id.isdecimal() or len(message_id) > 18 or index not in {'0', '1', '2'}:
                raise Http404
            message = get_object_or_404(chat.messages, pk=message_id, role='user')
            attachments = message.runtime_payload.get('attachments') or []
            if int(index) >= len(attachments) or not attachments[int(index)].get('image'):
                raise Http404
            response = HttpResponse(b64decode(attachments[int(index)]['image']), content_type='image/jpeg')
            response['Cache-Control'] = 'private, no-store'
            response['X-Content-Type-Options'] = 'nosniff'
            return response
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            chat = self.get_object()
            messages = chat.messages.order_by('created_at')
            self.message_operations = {operation.ai_message_id: operation for operation in
                                       AIOperation.objects.filter(chat=chat, user=request.user).order_by('created_at')}

            return JsonResponse({
                'id': chat.id,
                'title': chat.title,
                'messages': [
                    self._serialize_message(msg) for msg in messages
                ]
            })
        return super().get(request, *args, **kwargs)

    def _serialize_message(self, message):
        payload = self._hydrate_pending_operation_payload(
            message,
            getattr(message, 'runtime_payload', None),
        )
        data = {
            'id': message.id,
            'role': message.role,
            'content': message.content,
            'created_at': message.created_at.strftime('%Y-%m-%d %H:%M:%S')
        }
        if isinstance(payload, dict):
            data['stream_state'] = payload.get('stream_state')
            if message.role == 'user' and payload.get('attachments'):
                from django.urls import reverse

                url = reverse('ai:chat_detail', args=[message.chat_id])
                data['attachments'] = [
                    {'name': entry['name'], 'size': entry['size'],
                     'image_url': f'{url}?message={message.pk}&attachment={index}' if entry.get('image') else ''}
                    for index, entry in enumerate(payload['attachments'])
                ]
            task = payload.get('task')
            options = payload.get('options')
            if isinstance(task, dict):
                data['task'] = task
                if message.role == 'assistant' and task.get('message'):
                    data['content'] = task.get('message')
            if isinstance(options, list):
                data['options'] = options
            if isinstance(payload.get('recognition_meta'), dict):
                data['recognition_meta'] = payload.get('recognition_meta')
            if isinstance(payload.get('mcp_context'), dict):
                data['mcp_context'] = payload.get('mcp_context')
            if isinstance(payload.get('components'), list):
                data['components'] = payload.get('components')
            if isinstance(payload.get('citations'), list):
                data['citations'] = payload.get('citations')
        return data

    def _hydrate_pending_operation_payload(self, message, payload):
        if not isinstance(payload, dict):
            return payload

        task = payload.get('task')
        operation = getattr(self, 'message_operations', {}).get(message.id)
        if operation and isinstance(task, dict) and operation.status != 'preview':
            status_text = {'executed': '本次操作已执行完成。需要更正时请重新发起业务操作。',
                           'cancelled': '本次操作已取消，未写入业务数据。',
                           'rolled_back': '本次操作已回退。',
                           'failed': '本次操作执行失败，请核查后重新生成预览。',
                           'confirmed': '本次操作已提交执行，请查询业务结果。'}.get(operation.status, '本次操作已处理。')
            task = {**task, 'execution_status': operation.status, 'options': [],
                    'message': status_text, 'safety_notice': status_text, 'can_rollback': False}
            if task.get('batch_items'):
                task['selected_keys'] = (operation.result_summary or {}).get('selected_keys', [])
            task.pop('confirmation_token', None)
            return {**payload, 'task': task, 'options': [], 'requires_confirmation': False,
                    'confirmation': {'required': False}}
        action = str(
            (payload.get('action') or (task.get('action') if isinstance(task, dict) else '') or '')
        ).lower()
        intent_type = str(payload.get('intent_type') or (task.get('intent_type') if isinstance(task, dict) else '') or '')
        if action not in enhanced_intent_service.MUTATING_ACTIONS and intent_type not in {'DATA_CREATE', 'DATA_UPDATE', 'DATA_DELETE'}:
            return payload

        normalized_payload = normalize_confirmable_operation_payload(payload)
        normalized_task = normalized_payload.get('task') if isinstance(normalized_payload, dict) else None
        if isinstance(normalized_task, dict) and normalized_task.get('operation_id') and normalized_task.get('confirmation_token'):
            return normalized_payload

        pending_operation = self._get_pending_operation_for_message(message)
        if not pending_operation:
            return payload

        hydrated = dict(payload)
        task_payload = dict(task or {})
        task_title = task_payload.get('title') or '业务操作'
        safety_notice = enhanced_intent_service._get_business_safety_notice(action or task_payload.get('action') or 'create')
        message_text = f'已识别到{task_title}意图。{safety_notice}'
        confirm_option = {
            'text': '确认并执行',
            'intent': task_payload.get('intent_type') or intent_type or 'AI_CHAT',
            'action': 'confirm_operation',
            'operation_id': pending_operation.id,
            'token': pending_operation.confirmation_token,
            'enabled': True,
        }
        cancel_option = {
            'text': '取消操作',
            'intent': 'AI_CHAT',
            'action': 'cancel',
            'enabled': True,
        }

        task_payload.update({
            'operation_id': pending_operation.id,
            'confirmation_token': pending_operation.confirmation_token,
            'confirmation_message': message_text,
            'message': message_text,
            'safety_notice': safety_notice,
            'options': [confirm_option, cancel_option],
        })
        hydrated['task'] = task_payload
        hydrated['options'] = [confirm_option, cancel_option]
        hydrated['operation_id'] = pending_operation.id
        hydrated['requires_confirmation'] = True
        confirmation = dict(hydrated.get('confirmation') or {})
        confirmation.update({
            'required': True,
            'token': pending_operation.confirmation_token,
            'message': message_text,
        })
        hydrated['confirmation'] = confirmation
        return normalize_confirmable_operation_payload(hydrated)

    def _get_pending_operation_for_message(self, message):
        user = getattr(getattr(self, 'request', None), 'user', None)
        filters = {
            'ai_message_id': getattr(message, 'id', None),
            'status': 'preview',
        }
        user_id = getattr(user, 'id', None)
        if user_id:
            filters['user_id'] = user_id
        return AIOperation.objects.filter(**filters).order_by('-created_at').first()


class AIChatRequestStatusView(LoginRequiredMixin, View):
    """Recover one saved turn without resubmitting or executing it."""

    def get(self, request, request_id):
        sent = get_object_or_404(AIChatMessage, request_id=request_id, role='user', chat__user=request.user)
        reply = sent.chat.messages.filter(role='assistant', pk__gt=sent.pk,
            runtime_payload__reply_to_id=sent.pk).order_by('pk').first()
        if reply is None:
            return JsonResponse({'message': '回复尚未保存'}, status=404)
        serializer = AIChatDetailView()
        serializer.request = request
        serializer.message_operations = {item.ai_message_id: item for item in
            AIOperation.objects.filter(ai_message=reply, user=request.user).order_by('created_at')}
        response = JsonResponse({'chat_id': sent.chat_id,
                                 'state': reply.runtime_payload.get('stream_state', 'pending'),
                                 'reply': serializer._serialize_message(reply)})
        response['Cache-Control'] = 'no-store'
        return response


class AIChatDeleteView(
        LoginRequiredMixin,
        DeleteView):
    model = AIChat
    success_url = reverse_lazy('ai:chat')

    def delete(self, request, *args, **kwargs):
        chat = self.get_object()
        chat.delete()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'status': 'success', 'message': '聊天会话已删除'})
        return super().delete(request, *args, **kwargs)


class AIChatCreateView(
        LoginRequiredMixin,
        CreateView):
    model = AIChat
    fields = ['title']

    def form_valid(self, form):
        form.instance.user = self.request.user
        form.instance.session_id = f"chat_{self.request.user.id}_{timezone.now().timestamp()}"
        chat = form.save()
        return JsonResponse(
            {'status': 'success', 'chat_id': chat.id, 'chat_title': chat.title})


class AIChatMessageCreateView(
        LoginRequiredMixin,
        CreateView):
    model = AIChatMessage
    fields = ['content']

    def form_valid(self, form):
        chat_id = self.request.POST.get('chat_id')
        chat = get_object_or_404(AIChat, id=chat_id, user=self.request.user)
        message_content = form.cleaned_data['content']

        try:
            payload = AIChatStreamView()._build_intent_response_payload(
                self.request.user, chat.id, message_content, self.request)
            payload['status'] = 'success' if payload.get('success') else 'error'
            payload.setdefault('ai_message', payload.get('message', '抱歉，我无法处理您的请求'))
            payload.setdefault('user_message', message_content)
            payload.setdefault('intent', payload.get('intent_type') or payload.get('intent'))
            payload.setdefault('confidence', payload.get('confidence', 0))
            return JsonResponse(payload)
        except Exception as e:
            logger.error(f'AI生成失败: {str(e)}')
            return JsonResponse(
                {'status': 'error', 'message': 'AI生成失败，请稍后重试'})
class BusinessAIFeedbackAPIView(LoginRequiredMixin, View):
    """Record user feedback for normalized business AI results."""

    def post(self, request, *args, **kwargs):
        try:
            payload = json.loads(request.body or '{}')
        except ValueError:
            return JsonResponse({'code': 400, 'msg': '无效的JSON格式'}, status=400)

        try:
            feedback = record_business_ai_feedback(request, payload)
        except ValueError as exc:
            return JsonResponse({'code': 400, 'msg': str(exc)}, status=400)
        except Exception as exc:
            logger.error(f"AI反馈记录失败: {str(exc)}", exc_info=True)
            return JsonResponse({'code': 500, 'msg': '反馈记录失败，请稍后重试'}, status=500)

        return JsonResponse({
            'code': 0,
            'msg': '反馈已记录',
            'data': {
                'feedback_id': feedback.id,
                'task_type': feedback.task_type,
            },
        })


class LocalSTTAPIView(LoginRequiredMixin, View):
    """服务端语音识别接口，不直接调用浏览器/Google语音识别"""

    def post(self, request, *args, **kwargs):
        audio_file = request.FILES.get('audio')
        if not audio_file or not audio_file.size:
            return JsonResponse({'status': 'error', 'message': '未收到语音文件'}, status=400)
        if audio_file.size > 25 * 1024 * 1024:
            return JsonResponse({'status': 'error', 'message': '录音文件不能超过25MB'}, status=400)

        suffix = os.path.splitext(audio_file.name or '')[1] or '.webm'
        from apps.ai.utils.stt_service import STTError, transcribe_audio_file

        try:
            import tempfile

            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
                temp_path = temp_file.name
                for chunk in audio_file.chunks():
                    temp_file.write(chunk)

            text = transcribe_audio_file(temp_path, service_type='auto')
            if not text.strip():
                return JsonResponse({'status': 'error', 'message': '未识别到语音内容'}, status=422)
            return JsonResponse({'status': 'success', 'text': text.strip()})
        except STTError as exc:
            return JsonResponse({'status': 'error', 'message': str(exc)}, status=503)
        except Exception as exc:
            logger.error(f'服务端语音识别失败: {str(exc)}')
            return JsonResponse({'status': 'error', 'message': '服务端语音识别失败，请检查语音转文字服务配置'}, status=500)
        finally:
            if 'temp_path' in locals():
                try:
                    os.remove(temp_path)
                except OSError:
                    pass


class DigitalHumanTTSAPIView(LoginRequiredMixin, View):
    """为右下角数字人提供受保护的服务端语音播报。"""

    def post(self, request, *args, **kwargs):
        try:
            payload = json.loads(request.body or '{}')
        except ValueError:
            return JsonResponse({'message': '无效的JSON格式'}, status=400)

        text = str(payload.get('text') or '').strip() if isinstance(payload, dict) else ''
        if not text:
            return JsonResponse({'message': '播报内容不能为空'}, status=400)

        voice_name = str(payload.get('voice_name') or '').strip() or None
        voice_style = str(payload.get('voice_style') or 'natural').strip() or 'natural'
        if voice_style not in LocalTTSService.STYLE_PRESETS:
            return JsonResponse({'message': '不支持的播报风格'}, status=400)
        try:
            audio = LocalTTSService().synthesize_wav(text, voice_name, voice_style)
            if not audio:
                raise TTSError('语音服务未返回音频')
        except TTSError as exc:
            logger.warning('数字人语音播报不可用: %s', exc)
            return JsonResponse({'message': str(exc)}, status=503)
        except Exception:
            logger.exception('数字人语音播报失败')
            return JsonResponse({'message': '语音播报服务暂不可用'}, status=503)

        content_type = 'audio/wav' if audio[:4] == b'RIFF' else 'audio/mpeg'
        response = HttpResponse(audio, content_type=content_type)
        response['Cache-Control'] = 'no-store'
        return response
# AI流式聊天视图

class AIIntentRecognizeAPIView(LoginRequiredMixin, View):
    """AI 意图识别接口"""

    def post(self, request, *args, **kwargs):
        import json

        try:
            if request.POST:
                data = request.POST
            else:
                try:
                    data = json.loads(request.body or '{}')
                except json.JSONDecodeError:
                    return JsonResponse({'status': 'error', 'message': '无效的JSON格式'}, status=400)

            message = (data.get('message') or data.get('query') or '').strip()
            if not message:
                return JsonResponse({'status': 'error', 'message': '消息不能为空'}, status=400)
            if len(message) > 2000:
                return JsonResponse({'status': 'error', 'message': '消息过长，请精简后重试'}, status=400)

            from apps.ai.services.intent_recognition_service import intent_recognition_service
            result = intent_recognition_service.recognize_intent(request.user, message)
            return JsonResponse({'status': 'success', 'result': result})

        except Exception as e:
            logger.error(f'AI意图识别接口失败: {str(e)}')
            return JsonResponse({'status': 'error', 'message': 'AI意图识别暂时不可用，请稍后重试'}, status=500)
class AIChatStreamView(LoginRequiredMixin, CreateView):
    """AI流式聊天视图"""
    # 移除PermissionRequiredMixin，允许所有登录用户访问AI聊天功能
    # 权限检查通过RBAC中间件进行，而不是通过PermissionRequiredMixin

    def post(self, request, *args, **kwargs):
        """处理流式聊天请求"""
        import json

        try:
            # 获取请求数据
            if request.content_type in {'multipart/form-data', 'application/x-www-form-urlencoded'}:
                # 表单数据
                data = request.POST
            else:
                # JSON数据
                try:
                    data = json.loads(request.body)
                except json.JSONDecodeError:
                    return JsonResponse(
                        {'status': 'error', 'message': '无效的JSON格式'})

            if not hasattr(data, 'get'):
                return JsonResponse({'message': '消息格式无效'}, status=400)
            message = data.get('message', '')
            files = request.FILES.getlist('attachments')
            if not isinstance(message, str):
                return JsonResponse({'message': '消息格式无效'}, status=400)
            message = message.strip()

            if files and not message:
                message = '请分析随消息发送的附件。'
            if not message:
                return JsonResponse({'status': 'error', 'message': '消息不能为空'})

            if request.headers.get('Accept') == 'application/json' or data.get('response_format') == 'json':
                if files:
                    return JsonResponse({'message': '发送附件请使用流式聊天入口。'}, status=400)
                return JsonResponse(self._build_intent_response_payload(
                    request.user, data.get('chat_id'), message, request))

            request_id = data.get('request_id')
            if request_id:
                try:
                    request_id = uuid.UUID(str(request_id))
                except ValueError:
                    return JsonResponse({'message': '无效的消息请求标识'}, status=400)
            try:
                attachments = chat_attachments.prepare_attachments(files)
                saved_records = self._begin_chat_stream_turn(request.user, data.get('chat_id'), message, request_id, attachments)
            except ValueError as exc:
                return JsonResponse({'message': str(exc)}, status=400)
            except AIChat.DoesNotExist:
                return JsonResponse({'message': '会话不存在或无权访问'}, status=404)
            except IntegrityError:
                if request_id and AIChatMessage.objects.filter(request_id=request_id).exists():
                    return JsonResponse({'message': '该请求已被接收，请重新打开会话查看记录'}, status=409)
                raise
            response = StreamingHttpResponse(
                self._stream_chat_events(user=request.user, chat_id=saved_records[0].pk, message=message,
                                         request=request, saved_records=saved_records),
                content_type='text/event-stream; charset=utf-8',
            )
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'
            return response

        except Exception as e:
            logger.error(f'流式聊天请求失败: {str(e)}')
            error_message = '抱歉，我暂时无法回答您的问题，请稍后再试。'
            return StreamingHttpResponse(
                self.generate_streaming_response({
                    'success': False,
                    'status': 'error',
                    'message': error_message,
                    'ai_message': error_message,
                    'options': [],
                }),
                content_type='text/event-stream; charset=utf-8',
            )

    def _begin_chat_stream_turn(self, user, chat_id, message, request_id=None, attachments=None):
        with transaction.atomic():
            chat = self._chat_for_message(user, chat_id)
            sent = AIChatMessage.objects.create(chat=chat, role='user', content=message, request_id=request_id,
                                               runtime_payload={'attachments': attachments} if attachments else {})
            reply = AIChatMessage.objects.create(chat=chat, role='assistant', content='消息已保存，尚未收到完整回复。',
                                                 runtime_payload={'stream_state': 'pending', 'reply_to_id': sent.pk})
            chat.save(update_fields=['updated_at'])
        return chat, sent, reply

    def _stream_chat_events(self, user, chat_id, message, request=None, saved_records=None):
        stream = self._stream_chat_events_impl(user, chat_id, message, request, saved_records)
        # Arm cleanup even if the HTTP client closes before reading its first event.
        next(stream)
        return stream

    def _stream_chat_events_impl(self, user, chat_id, message, request, saved_records):
        def finish_pending(state, text):
            if saved_records:
                AIChatMessage.objects.filter(pk=saved_records[2].pk, runtime_payload__stream_state='pending').update(
                    content=text, runtime_payload={'stream_state': state, 'reply_to_id': saved_records[1].pk})

        try:
            yield None
            yield self._serialize_stream_event('thinking', {'message': '正在思考....', 'chat_id': chat_id})
            attachments = getattr(saved_records[1], 'runtime_payload', {}).get('attachments') if saved_records else None
            show_disk = not attachments and chat_attachments.DISK_PREVIEW_REQUEST.search(message)
            if not attachments and not show_disk and saved_records and chat_attachments.ATTACHMENT_REFERENCE.search(message):
                prior = saved_records[0].messages.filter(role='user', pk__lt=saved_records[1].pk,
                    runtime_payload__has_key='attachments').order_by('-pk').first()
                if prior:
                    attachments = prior.runtime_payload['attachments']
            if attachments or show_disk:
                result = (chat_attachments.answer_attachments(message, attachments) if attachments
                          else chat_attachments.latest_disk_preview(user))
                result['ai_message'] = result['message']
                result['status'] = 'success' if result['success'] else 'error'
                result = self._enrich_intent_payload(user, chat_id, message, result, saved_records)
                yield self._serialize_stream_event('done', result)
                return
            follow_up_payload = self._build_pending_operation_follow_up_payload(user, chat_id, message, saved_records)
            if follow_up_payload:
                if saved_records and not follow_up_payload.get('ai_message_id'):
                    follow_up_payload = self._enrich_intent_payload(user, chat_id, message, follow_up_payload, saved_records)
                for chunk in self._chunk_stream_text(follow_up_payload.get('ai_message') or follow_up_payload.get('message')):
                    yield self._serialize_stream_event('chunk', {'content': chunk})
                yield self._serialize_stream_event('done', follow_up_payload)
                return

            request_obj = request or getattr(self, 'request', None)
            referrer = request_obj.session.get('ai_last_referrer') if request_obj else None
            page_context = None
            if request_obj and hasattr(request_obj, 'POST'):
                raw_page_context = request_obj.POST.get('page_context')
                if raw_page_context:
                    try:
                        page_context = json.loads(raw_page_context)
                    except (TypeError, ValueError):
                        page_context = None
            if request_obj and hasattr(request_obj, 'session'):
                if page_context:
                    request_obj.session['ai_page_context'] = page_context
                elif request_obj.session.get('ai_page_context'):
                    page_context = request_obj.session.get('ai_page_context')
            intent_input = f"当前页面URL: {referrer}\n用户请求: {message}" if referrer else message
            context = {'page_context': page_context} if page_context else {}
            if saved_records:
                context['history_before_id'] = saved_records[1].pk
            stream_iter = enhanced_intent_service.stream_user_request(
                user,
                intent_input,
                chat_id=chat_id,
                context=context or None,
            )
            assistant_text = []
            final_payload = None
            for item in stream_iter:
                if not isinstance(item, dict):
                    continue
                event_type = item.get('type')
                if event_type == 'chunk':
                    chunk = item.get('content') or ''
                    if chunk:
                        assistant_text.append(chunk)
                elif event_type == 'done':
                    final_payload = dict(item.get('payload') or {})
                elif event_type == 'error':
                    final_payload = dict(item.get('payload') or {})
                    break

            if final_payload is None:
                final_payload = {
                    'success': True,
                    'status': 'success',
                    'message': ''.join(assistant_text),
                    'ai_message': ''.join(assistant_text),
                    'options': [],
                }
            if not final_payload.get('status'):
                final_payload['status'] = 'success' if final_payload.get('success', True) else 'error'
            if not final_payload.get('ai_message'):
                final_payload['ai_message'] = ''.join(assistant_text) or self.get_response_text(final_payload)
            if not final_payload.get('message'):
                final_payload['message'] = final_payload.get('ai_message') or self.get_response_text(final_payload)
            final_payload.setdefault('user_message', message)
            final_payload.setdefault('intent', final_payload.get('intent_type') or final_payload.get('intent'))
            final_payload.setdefault('confidence', final_payload.get('confidence', 0))
            final_payload = self._enrich_intent_payload(
                user=user,
                chat_id=chat_id,
                message=message,
                payload=final_payload,
                saved_records=saved_records,
            )
            if final_payload.get('ai_message'):
                for chunk in self._chunk_stream_text(final_payload.get('ai_message')):
                    yield self._serialize_stream_event('chunk', {'content': chunk})
            yield self._serialize_stream_event('done', final_payload)
        except Exception as e:
            logger.error(f'流式聊天请求失败: {str(e)}')
            error_payload = {
                'success': False,
                'status': 'error',
                'message': '抱歉，我暂时无法回答您的问题，请稍后再试。',
                'ai_message': '抱歉，我暂时无法回答您的问题，请稍后再试。',
                'options': [],
            }
            finish_pending('failed', error_payload['message'])
            yield self._serialize_stream_event('error', error_payload)

        finally:
            finish_pending('interrupted', '本次回复中断，用户消息已保存。')

    def _build_intent_response_payload(self, user, chat_id, message, request=None):
        from apps.ai.services.intent_recognition_service import intent_recognition_service

        follow_up_payload = self._build_pending_operation_follow_up_payload(user, chat_id, message)
        if follow_up_payload:
            return follow_up_payload

        request_obj = request or getattr(self, 'request', None)
        referrer = request_obj.session.get('ai_last_referrer') if request_obj else None
        page_context = None
        if request_obj and hasattr(request_obj, 'POST'):
            raw_page_context = request_obj.POST.get('page_context')
            if raw_page_context:
                try:
                    page_context = json.loads(raw_page_context)
                except (TypeError, ValueError):
                    page_context = None
        if request_obj and hasattr(request_obj, 'session'):
            if page_context:
                request_obj.session['ai_page_context'] = page_context
            elif request_obj.session.get('ai_page_context'):
                page_context = request_obj.session.get('ai_page_context')
        intent_input = f"当前页面URL: {referrer}\n用户请求: {message}" if referrer else message
        intent_result = intent_recognition_service.process_request(
            user,
            intent_input,
            chat_id=chat_id,
            context={'page_context': page_context} if page_context else None,
        )
        return self._enrich_intent_payload(
            user=user,
            chat_id=chat_id,
            message=message,
            payload=intent_result,
        )

    def _enrich_intent_payload(self, user, chat_id, message, payload, saved_records=None):
        from apps.ai.services.confirmation_service import confirmation_service
        from apps.ai.services.enhanced_intent_service import enhanced_intent_service

        payload = dict(payload or {})
        payload = enhanced_intent_service._decorate_response_with_recognition_meta(payload, payload)
        payload.setdefault('original_query', message)
        payload.setdefault('query', message)

        ai_response = payload.get('ai_message') or self.get_response_text(payload)
        chat = None
        user_message = None
        ai_message = None
        if not payload.get('ai_message_id'):
            if saved_records:
                chat, user_message, ai_message = saved_records
            else:
                chat, user_message, ai_message = self.save_chat_record(
                    user, chat_id, message, ai_response)

        payload['ai_message'] = ai_response
        payload['user_message'] = message
        if not payload.get('action_plan'):
            payload.update(confirmation_service.build_confirmation_payload(payload, user=user))

        operation = None
        if payload.get('confirmation', {}).get('required') and not payload.get('operation_id'):
            operation = self._create_operation_preview(
                user=user,
                chat=chat,
                user_message=user_message,
                ai_message=ai_message,
                payload=payload,
            )
            if operation:
                payload['operation_id'] = operation.id
                payload['confirmation']['token'] = operation.confirmation_token
                task = payload.get('task')
                if isinstance(task, dict):
                    task['operation_id'] = operation.id
                    task['confirmation_token'] = operation.confirmation_token
                    task['confirmation_message'] = payload.get('confirmation', {}).get('message', '')
                    task_options = list(task.get('options') or [])
                    confirm_option = {
                        'text': '确认并执行',
                        'intent': payload.get('intent_type'),
                        'action': 'confirm_operation',
                        'operation_id': operation.id,
                        'token': operation.confirmation_token,
                        'enabled': True,
                    }
                    task['options'] = [confirm_option] + [
                        option for option in task_options
                        if not (
                            isinstance(option, dict)
                            and option.get('action') in {'confirm_operation', 'open_business_page'}
                        )
                    ]
                    payload['options'] = task['options']

        payload = normalize_confirmable_operation_payload(payload)
        task = payload.get('task')
        options = payload.get('options') or (task.get('options') if isinstance(task, dict) else [])
        if chat:
            payload['chat_id'] = chat.id
        if user_message:
            payload['user_message_id'] = user_message.id
            if hasattr(user_message, 'created_at') and user_message.created_at:
                payload['user_message_created_at'] = user_message.created_at.strftime('%Y-%m-%d %H:%M:%S')
        if ai_message:
            payload['ai_message_id'] = ai_message.id
            if hasattr(ai_message, 'created_at') and ai_message.created_at:
                payload['ai_message_created_at'] = ai_message.created_at.strftime('%Y-%m-%d %H:%M:%S')
            ai_message.runtime_payload = {
                **({'stream_state': 'completed' if payload.get('success') else 'failed',
                    'reply_to_id': saved_records[1].pk} if saved_records else {}),
                'requires_input': payload.get('requires_input', False),
                'related_source': payload.get('related_source', message if payload.get('source') == 'ai' else ''),
                'input_request': payload.get('input_request'),
                'task': task,
                'options': options,
                'intent_type': payload.get('intent_type'),
                'confidence': payload.get('confidence'),
                'requires_confirmation': payload.get('requires_confirmation'),
                'action_plan': payload.get('action_plan'),
                'confirmation': payload.get('confirmation'),
                'operation_id': payload.get('operation_id'),
                'specific_intent': payload.get('specific_intent'),
                'action': payload.get('action'),
                'data_type': payload.get('data_type'),
                'entities': payload.get('entities') or {},
                'status': payload.get('status'),
                'time_range': payload.get('time_range'),
                'source': payload.get('source'),
                'ai_available': payload.get('ai_available'),
                'ai_configured': payload.get('ai_configured'),
                'failure_reason': payload.get('failure_reason'),
                'model_provider': payload.get('model_provider'),
                'model_name': payload.get('model_name'),
                'recognition_meta': payload.get('recognition_meta'),
                'mcp_context': payload.get('mcp_context'),
                'components': payload.get('components') or [],
                'citations': payload.get('citations') or [],
                'grounded': payload.get('grounded'),
                'token_usage': payload.get('token_usage'),
            }
            if isinstance(task, dict) and task.get('execution_mode') == 'input_form':
                task['input_message_id'] = ai_message.pk
            update_fields = ['runtime_payload']
            if payload.get('ai_message') and getattr(ai_message, 'content', None) != payload.get('ai_message'):
                ai_message.content = payload.get('ai_message')
                update_fields.append('content')
            ai_message.save(update_fields=update_fields)
            if (payload.get('source') == 'ai' and payload.get('success') and not payload.get('requires_input')
                    and not payload.get('requires_confirmation') and not payload.get('requires_client_action')):
                from apps.ai.services.related_actions import offer_after_success
                payload['related_offer'] = offer_after_success(user, ai_message, payload.get('related_source', message),
                                                               payload.get('data_type') or 'query')
        return payload

    def _build_pending_operation_follow_up_payload(self, user, chat_id, message, saved_records=None):
        command = operation_service.match_pending_operation_command(message)
        if not command:
            return None

        if command == 'rollback':
            operation = operation_service.get_latest_executed_operation(user, chat_id=chat_id)
            if not operation:
                return None
            result = rollback_service.rollback_operation(operation.id, user)
            return self._build_operation_result_payload(user, chat_id, message, operation, result, 'rolled_back', saved_records)

        operation = operation_service.get_latest_preview_operation(user, chat_id=chat_id)
        if not operation:
            if command == 'confirm':
                return {'success': False, 'status': 'error', 'requires_confirmation': False,
                        'message': '当前会话没有待确认的操作。请先描述要修改的目标和字段，核对变更预览后再确认。',
                        'options': []}
            return None

        if command == 'confirm':
            result = operation_service.confirm_operation(
                operation_id=operation.id,
                token=operation.confirmation_token,
                user=user,
            )
            response = self._build_operation_result_payload(user, chat_id, message, operation, result, 'confirmed', saved_records)
            from apps.ai.services.related_actions import after_confirmation
            response['related_offer'] = after_confirmation(user, result)
            return response

        if command == 'cancel':
            result = operation_service.cancel_operation(
                operation_id=operation.id,
                token=operation.confirmation_token,
                user=user,
            )
            return self._build_operation_result_payload(user, chat_id, message, operation, result, 'cancelled', saved_records)

        return None

    def _build_operation_result_payload(self, user, chat_id, message, operation, result, command, saved_records=None):
        success = bool(result.get('success'))
        default_messages = {
            'confirmed': '已执行完成，支持按本次操作单独回退。',
            'cancelled': '已取消上一步待确认操作，本次不会写入任何数据。',
            'rolled_back': '已回退本次操作。',
        }
        default_message = default_messages.get(command, '操作已处理。')
        ai_response = result.get('message') or default_message
        chat, user_message, ai_message = saved_records or self.save_chat_record(user, chat_id, message, ai_response)
        task = self._build_operation_result_task(operation, result, command, success)
        payload = {
            'success': success,
            'status': 'success' if success else 'error',
            'message': ai_response,
            'ai_message': ai_response,
            'user_message': message,
            'intent': self._get_operation_result_intent(command),
            'intent_type': self._get_operation_result_intent(command),
            'confidence': 1.0,
            'operation_id': getattr(operation, 'id', None),
            'operation_result': result,
            'task': task,
            'options': task.get('options', []) if isinstance(task, dict) else [],
        }
        if chat:
            payload['chat_id'] = chat.id
        if user_message:
            payload['user_message_id'] = user_message.id
        if ai_message:
            payload['ai_message_id'] = ai_message.id
            ai_message.runtime_payload = {
                'task': payload.get('task'),
                'options': payload.get('options'),
                'intent_type': payload.get('intent_type'),
                'confidence': payload.get('confidence'),
                'operation_id': payload.get('operation_id'),
                'operation_result': payload.get('operation_result'),
                'status': payload.get('status'),
            }
            if saved_records:
                ai_message.content = ai_response
                ai_message.runtime_payload['stream_state'] = 'completed' if success else 'failed'
                ai_message.runtime_payload['reply_to_id'] = saved_records[1].pk
            ai_message.save(update_fields=['content', 'runtime_payload'] if saved_records else ['runtime_payload'])
        return payload

    def _get_operation_result_intent(self, command):
        if command == 'confirmed':
            return 'AI_OPERATION_CONFIRM'
        if command == 'cancelled':
            return 'AI_OPERATION_CANCEL'
        if command == 'rolled_back':
            return 'AI_OPERATION_ROLLBACK'
        return 'AI_OPERATION'

    def _build_operation_result_task(self, operation, result, command, success):
        previous_task = {}
        ai_message = getattr(operation, 'ai_message', None)
        runtime_payload = getattr(ai_message, 'runtime_payload', None)
        if isinstance(runtime_payload, dict) and isinstance(runtime_payload.get('task'), dict):
            previous_task = dict(runtime_payload.get('task'))

        task = {
            'type': 'business_handoff',
            'title': previous_task.get('title') or '业务操作',
            'module': previous_task.get('module') or getattr(operation, 'resource_type', '') or '业务模块',
            'data_type': previous_task.get('data_type') or getattr(operation, 'resource_type', ''),
            'action': previous_task.get('action') or getattr(operation, 'operation_type', ''),
            'operation_id': getattr(operation, 'id', None),
            'execution_status': self._get_operation_execution_status(command, success),
            'operation_result': result,
            'message': result.get('message') or '',
            'options': [],
        }
        if command == 'confirmed' and success:
            if ((getattr(operation, 'confirmed_payload', None) or {}).get('context') or {}).get('execution_source') == 'mcp':
                task['can_rollback'] = False
                task['safety_notice'] = '本次操作已执行完成。需要更正时请重新发起业务操作。'
                return task
            task['can_rollback'] = True
            task['safety_notice'] = '本次操作已执行完成，支持按单条记录回退。'
            task['options'] = [{
                'text': '回退本次操作',
                'intent': 'AI_OPERATION_ROLLBACK',
                'action': 'rollback_operation',
                'operation_id': getattr(operation, 'id', None),
                'enabled': True,
            }]
        elif command == 'cancelled' and success:
            task['can_rollback'] = False
            task['safety_notice'] = '本次操作已取消，未写入业务数据。'
        elif command == 'rolled_back' and success:
            task['can_rollback'] = False
            task['safety_notice'] = '本次操作已按单条记录完成物理回退。'
        return task

    def _get_operation_execution_status(self, command, success):
        if not success:
            return 'failed'
        if command == 'confirmed':
            return 'executed'
        if command == 'cancelled':
            return 'cancelled'
        if command == 'rolled_back':
            return 'rolled_back'
        return 'success'

    def _create_operation_preview(self, user, chat, user_message, ai_message, payload):
        from apps.ai.services.operation_service import operation_service

        return operation_service.create_preview_operation(
            user=user,
            chat=chat,
            user_message=user_message,
            ai_message=ai_message,
            payload=payload,
        )

    def _chat_for_message(self, user, chat_id):
        if chat_id:
            return AIChat.objects.get(id=chat_id, user=user)
        return AIChat.objects.create(user=user, session_id=uuid.uuid4().hex,
                                     title=f'聊天 {timezone.now():%Y-%m-%d %H:%M:%S}')

    @transaction.atomic
    def save_chat_record(self, user, chat_id, message, ai_response):
        chat = self._chat_for_message(user, chat_id)
        sent = AIChatMessage.objects.create(chat=chat, role='user', content=message)
        reply = AIChatMessage.objects.create(chat=chat, role='assistant', content=ai_response)
        chat.save(update_fields=['updated_at'])
        return chat, sent, reply

    def get_response_text(self, intent_result):
        if intent_result.get('success'):
            if intent_result.get('components'):
                return intent_result.get('display_summary') or '查询已完成，详细结果见下方。'
            ai_response = intent_result.get(
                'result', intent_result.get('message', ''))
            if intent_result.get('requires_confirmation'):
                ai_response = intent_result.get('message', '请选择您要执行的操作：')
            return ai_response

        if intent_result.get('requires_confirmation'):
            return intent_result.get('message', '我不太确定您的意图，请选择：')
        if intent_result.get('requires_permission'):
            return f"{intent_result.get('message', '您没有权限执行此操作')}。{intent_result.get('suggestion', '请联系管理员获取相应权限')}"
        return intent_result.get('message', '抱歉，我无法处理您的请求')

    def generate_streaming_response(self, response_text, include_thinking=True):
        """生成流式响应"""
        payload = response_text if isinstance(response_text, dict) else {
            'success': True,
            'status': 'success',
            'message': str(response_text or ''),
            'ai_message': str(response_text or ''),
            'options': [],
        }

        if payload.get('status') == 'error':
            yield self._serialize_stream_event('error', payload)
            return

        if include_thinking:
            yield self._serialize_stream_event('thinking', {
                'message': payload.get('thinking_message') or '正在思考....'
            })

        assistant_text = payload.get('ai_message') or payload.get('message') or ''
        for chunk in self._chunk_stream_text(assistant_text):
            yield self._serialize_stream_event('chunk', {'content': chunk})

        yield self._serialize_stream_event('done', payload)

    def _serialize_stream_event(self, event_name, payload):
        from django.core.serializers.json import DjangoJSONEncoder
        return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False, cls=DjangoJSONEncoder)}\n\n"

    def _chunk_stream_text(self, text, chunk_size=12):
        normalized = str(text or '')
        if not normalized:
            return []
        return [
            normalized[index:index + chunk_size]
            for index in range(0, len(normalized), chunk_size)
        ]


class AIInputOperationView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        from django.db import transaction
        from apps.ai.services.chat_input import complete_input

        try:
            data = json.loads(request.body or '{}')
            if not isinstance(data, dict) or type(data.get('message_id')) is not int:
                raise ValueError('表单参数无效')
            with transaction.atomic():
                message = AIChatMessage.objects.select_for_update().select_related('chat').get(
                    pk=data['message_id'], chat__user=request.user, role='assistant')
                payload = message.runtime_payload or {}
                result = complete_input(request.user, payload, data.get('values'))
                chat_id = message.chat_id
                if result.get('resume_with_ai'):
                    resume_prompt = result.pop('resume_prompt')
                    resume_user_message = result.pop('resume_user_message')
                    resume_intent_query = result.pop('resume_intent_query', '')
                    payload['task'].update(input_submitted=True,
                                           safety_notice='信息已提交，AI 正在继续处理。',
                                           collected_values=result.pop('input_values'),
                                           original_query=(payload.get('input_request') or {}).get('original_query', ''))
                    payload['requires_input'] = False
                    payload.pop('input_request', None)
                    message.runtime_payload = payload
                    message.save(update_fields=['runtime_payload'])
                else:
                    source = (payload.get('input_request') or {}).get('original_query', '')
                    result['related_source'] = source
                    description = ('已提交关联操作选择。' if (payload.get('input_request') or {}).get('tool') == 'related_consent'
                                   else '已提交补充信息，请核对变更预览。')
                    result = AIChatStreamView()._enrich_intent_payload(
                        request.user, chat_id, description, result)
                    if not (result.get('operation_id') or result.get('related_finished') or result.get('requires_input')):
                        raise ValueError('未能生成确认预览，请重试')
                    payload['task'].update(input_submitted=True, safety_notice='选择已处理。' if result.get('related_finished') else '已提交。')
                    payload['requires_input'] = False
                    payload.pop('input_request', None)
                    message.runtime_payload = payload
                    message.save(update_fields=['runtime_payload'])
            if result.get('resume_with_ai'):
                from apps.ai.services.mcp_assistant import mcp_assistant

                result = mcp_assistant.process(request.user, resume_prompt, chat_id=chat_id,
                                               intent_query=resume_intent_query)
                result['related_source'] = resume_intent_query
                result = AIChatStreamView()._enrich_intent_payload(
                    request.user, chat_id, resume_user_message, result)
            return JsonResponse(result)
        except AIChatMessage.DoesNotExist:
            return JsonResponse({'success': False, 'message': '表单不存在或无权访问'}, status=404)
        except (ValueError, TypeError, KeyError, PermissionError) as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)


class AIInputOptionsView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        from apps.ai.services.chat_input import lookup_options

        try:
            message = AIChatMessage.objects.get(
                pk=request.GET.get('message_id'), chat__user=request.user, role='assistant')
            options = lookup_options(request.user, message.runtime_payload or {},
                                     request.GET.get('field', ''), request.GET.get('q', '').strip())
            return JsonResponse({'success': True, 'options': options})
        except AIChatMessage.DoesNotExist:
            return JsonResponse({'success': False, 'message': '表单不存在或无权访问'}, status=404)
        except (ValueError, PermissionError) as exc:
            return JsonResponse({'success': False, 'message': str(exc)}, status=400)


class AIConfirmOperationView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'message': '无效的JSON格式'}, status=400)

        operation_id = data.get('operation_id')
        token = data.get('token', '')
        if not operation_id or not token:
            return JsonResponse({'success': False, 'message': '缺少必要参数'}, status=400)

        try:
            selection = {'selected_keys': data['selected_keys']} if 'selected_keys' in data else {}
            result = operation_service.confirm_operation(
                operation_id=operation_id,
                token=token,
                user=request.user,
                **selection,
            )
            if result.get('success'):
                from apps.ai.services.related_actions import after_confirmation
                result['related_offer'] = after_confirmation(request.user, result)
        except Exception:
            logger.exception('AI确认操作执行失败')
            return JsonResponse({
                'success': False,
                'message': '操作执行失败，请检查字段后重试或联系管理员',
            }, status=500)
        status = 200 if result.get('success') else 400
        return JsonResponse(result, status=status)


class AICancelOperationView(LoginRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        try:
            data = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'success': False, 'message': '无效的JSON格式'}, status=400)

        operation_id = data.get('operation_id')
        token = data.get('token', '')
        if not operation_id or not token:
            return JsonResponse({'success': False, 'message': '缺少必要参数'}, status=400)

        result = operation_service.cancel_operation(
            operation_id=operation_id,
            token=token,
            user=request.user,
        )
        status = 200 if result.get('success') else 400
        return JsonResponse(result, status=status)
