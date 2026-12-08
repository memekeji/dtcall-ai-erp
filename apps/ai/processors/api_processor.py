"""
API调用节点处理器
"""

from base64 import b64encode
from time import sleep

from apps.spider.connectors.base import RetryableSourceError

from .base_processor import BaseNodeProcessor, NodeProcessorRegistry
from .safe_http import request_public_url


@NodeProcessorRegistry.register('api_call')
class APICallProcessor(BaseNodeProcessor):
    """API调用节点处理器"""

    @classmethod
    def get_display_name(cls):
        return "API调用节点"

    @classmethod
    def get_icon(cls):
        return "layui-icon-link"

    @classmethod
    def get_description(cls):
        return "调用外部API接口"

    def _get_config_schema(self) -> dict:
        """获取API调用节点的配置模式"""
        return {
            'url': {
                'type': 'string',
                'required': True,
                'label': 'API地址',
                'placeholder': 'https://api.example.com/endpoint',
                'description': '要调用的API完整URL地址'
            },
            'method': {
                'type': 'string',
                'required': True,
                'label': '请求方法',
                'default': 'GET',
                'options': [
                    {'value': 'GET', 'label': 'GET'},
                    {'value': 'POST', 'label': 'POST'},
                    {'value': 'PUT', 'label': 'PUT'},
                    {'value': 'DELETE', 'label': 'DELETE'},
                    {'value': 'PATCH', 'label': 'PATCH'}
                ],
                'description': 'HTTP请求方法'
            },
            'headers': {
                'type': 'object',
                'required': False,
                'label': '请求头',
                'default': {},
                'description': 'HTTP请求头信息，JSON格式'
            },
            'params': {
                'type': 'object',
                'required': False,
                'label': '查询参数',
                'default': {},
                'description': 'URL查询参数，GET请求使用'
            },
            'body': {
                'type': 'object',
                'required': False,
                'label': '请求体',
                'default': {},
                'description': '请求体数据，POST/PUT请求使用'
            },
            'timeout': {
                'type': 'number',
                'required': False,
                'label': '超时时间',
                'default': 30,
                'min': 1,
                'max': 300,
                'description': '请求超时时间（秒）'
            },
            'retry_count': {
                'type': 'number',
                'required': False,
                'label': '重试次数',
                'default': 3,
                'min': 0,
                'max': 10,
                'description': '请求失败时的重试次数'
            },
            'response_format': {
                'type': 'string',
                'required': False,
                'label': '响应格式',
                'default': 'json',
                'options': [
                    {'value': 'json', 'label': 'JSON'},
                    {'value': 'text', 'label': '文本'},
                    {'value': 'xml', 'label': 'XML'},
                    {'value': 'binary', 'label': '二进制'}
                ],
                'description': '期望的响应数据格式'
            }
        }

    def execute(self, config: dict, context: dict) -> dict:
        """执行API调用节点逻辑"""
        url = config.get('url', '')
        method = config.get('method', 'GET').upper()
        headers = config.get('headers', {})
        params = config.get('params', {})
        body = config.get('body', {})
        timeout = config.get('timeout', 30)
        retry_count = config.get('retry_count', 3)
        retry_count = max(0, min(int(retry_count), 10)) if method in {'GET', 'HEAD'} else 0
        response_format = config.get('response_format', 'json')

        # 替换URL和参数中的变量
        url = self._replace_variables(url, context)
        headers = self._replace_variables_in_dict(headers, context)
        params = self._replace_variables_in_dict(params, context)
        body = self._replace_variables_in_dict(body, context)

        # 准备请求参数
        request_kwargs = {
            'timeout': timeout,
            'headers': headers
        }

        if method == 'GET':
            request_kwargs['params'] = params
        else:
            if body:
                request_kwargs['json'] = body

        # 执行API调用（支持重试）
        response_data = None
        status_code = None
        error_message = None

        for attempt in range(retry_count + 1):
            try:
                response = request_public_url(method, url, **request_kwargs)
                status_code = response.status_code
                if not response.is_success:
                    error_message = f"HTTP {status_code}"
                    if (status_code != 408 and status_code < 500) or attempt == retry_count:
                        break
                    sleep(1)
                    continue
                if response_format == 'json':
                    response_data = response.json() if response.content else None
                elif response_format in {'text', 'xml'}:
                    response_data = response.text
                else:
                    response_data = b64encode(response.content).decode('ascii')
                error_message = None
                break
            except RetryableSourceError:
                error_message = "连接错误或远程服务暂时不可用"
            except Exception:
                error_message = "API调用失败，请检查API配置后重试"
                break

            # 如果不是最后一次尝试，等待后重试
            if attempt < retry_count and error_message:
                sleep(1)

        return {
            'success': error_message is None,
            'status_code': status_code,
            'response_data': response_data,
            'error_message': error_message,
            'url_used': url,
            'method_used': method
        }

    def _replace_variables(self, text: str, context: dict) -> str:
        """替换文本中的变量占位符"""
        if not isinstance(text, str):
            return text

        for key, value in context.items():
            placeholder = f'{{{{{key}}}}}'
            text = text.replace(placeholder, str(value))

        return text

    def _replace_variables_in_dict(self, data: dict, context: dict) -> dict:
        """替换字典中的变量占位符"""
        if not isinstance(data, dict):
            return data

        result = {}
        for key, value in data.items():
            if isinstance(value, str):
                result[key] = self._replace_variables(value, context)
            elif isinstance(value, dict):
                result[key] = self._replace_variables_in_dict(value, context)
            elif isinstance(value, list):
                result[key] = [
                    self._replace_variables_in_dict(
                        item,
                        context) if isinstance(
                        item,
                        dict) else self._replace_variables(
                        item,
                        context) if isinstance(
                        item,
                        str) else item for item in value]
            else:
                result[key] = value

        return result
