"""
语音转文字服务模块
提供语音文件转文字功能，支持多种语音转文字服务
"""

import os
import logging
import json
import subprocess
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Optional, Dict, Any
import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def get_configured_stt_service():
    """从系统服务配置中获取已启用的语音转文字服务"""
    try:
        from apps.system.models import ServiceCategory, ServiceConfiguration
        config = (
            ServiceConfiguration.objects.filter(
                category=ServiceCategory.STT,
                is_enabled=True,
            )
            .order_by('-updated_at', '-created_at')
            .first()
        )
        if not config:
            return None
        if not config.api_key:
            raise STTError('已启用的语音识别服务缺少API密钥，请完善服务配置或停用该服务以使用本地识别')

        extra = {}
        if config.extra_config:
            try:
                extra = json.loads(config.extra_config)
            except json.JSONDecodeError as exc:
                raise STTError('语音识别服务的扩展配置不是有效JSON') from exc
        if not isinstance(extra, dict):
            raise STTError('语音识别服务的扩展配置必须是JSON对象')

        provider = (config.provider or '').lower()
        if provider in ['aliyun', 'tencent', 'azure', 'custom']:
            provider = 'openai'
        if provider not in ['openai', 'baidu']:
            provider = 'openai'

        service_config = {
            'service_type': provider,
            'api_key': config.api_key,
            'base_url': config.base_url,
            'model': extra.get('model') or extra.get('model_name') or 'whisper-1'
        }
        if config.api_secret:
            service_config['secret_key'] = config.api_secret
        return service_config
    except STTError:
        raise
    except Exception as exc:
        logger.exception('读取语音识别服务配置失败')
        raise STTError('无法读取语音识别服务配置，请检查数据库及系统服务配置') from exc


class STTService:
    """语音转文字服务基类"""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}

    def transcribe_audio(self, audio_file_path: str, **kwargs) -> str:
        """
        将音频文件转换为文字

        Args:
            audio_file_path: 音频文件路径
            **kwargs: 额外参数

        Returns:
            str: 转换后的文字内容

        Raises:
            STTError: 语音转文字失败
        """
        raise NotImplementedError("子类必须实现此方法")


class OpenAISTTService(STTService):
    """OpenAI Whisper语音转文字服务"""

    def __init__(
            self,
            api_key: Optional[str] = None,
            base_url: Optional[str] = None,
            model: Optional[str] = None):
        super().__init__()
        self.model = model or 'whisper-1'
        self.api_key = api_key
        self.base_url = base_url or 'https://api.openai.com/v1'

    def transcribe_audio(self, audio_file_path: str, **kwargs) -> str:
        """使用OpenAI Whisper API进行语音转文字"""
        if not self.api_key:
            raise STTError("OpenAI API密钥未配置")

        if not os.path.exists(audio_file_path):
            raise STTError("音频文件不存在，请检查音频文件配置")

        try:
            # 检查文件大小限制（OpenAI限制25MB）
            file_size = os.path.getsize(audio_file_path)
            if file_size > 25 * 1024 * 1024:  # 25MB
                raise STTError("音频文件过大，超过25MB限制")

            # 准备API请求
            url = f"{self.base_url}/audio/transcriptions"
            headers = {
                'Authorization': f'Bearer {self.api_key}',
            }

            with open(audio_file_path, 'rb') as audio_file:
                files = {
                    'file': audio_file,
                    'model': (None, kwargs.get('model', self.model)),
                    'language': (None, kwargs.get('language', 'zh')),
                    'response_format': (None, 'text'),
                }

                response = requests.post(
                    url, headers=headers, files=files, timeout=60)

                if response.status_code == 200:
                    return response.text.strip()
                else:
                    logger.error(f"OpenAI语音转文字失败: {response.status_code} - {response.text}")
                    raise STTError("OpenAI语音转文字失败，请检查模型配置后重试")

        except requests.exceptions.RequestException as e:
            logger.error(f"网络请求失败: {str(e)}")
            raise STTError("语音转文字网络请求失败，请检查网络或模型配置后重试")
        except STTError:
            raise
        except Exception as e:
            logger.error(f"语音转文字处理失败: {str(e)}")
            raise STTError("语音转文字处理失败，请检查音频文件或模型配置后重试")


class BaiduSTTService(STTService):
    """百度语音识别服务"""

    def __init__(
            self,
            api_key: Optional[str] = None,
            secret_key: Optional[str] = None):
        super().__init__()
        self.api_key = api_key
        self.secret_key = secret_key
        self.token_url = "https://aip.baidubce.com/oauth/2.0/token"
        self.stt_url = "https://aip.baidubce.com/rpc/2.0/aasr/v1/create"

    def _get_access_token(self) -> str:
        """获取百度API访问令牌"""
        params = {
            'grant_type': 'client_credentials',
            'client_id': self.api_key,
            'client_secret': self.secret_key
        }

        response = requests.get(self.token_url, params=params)
        if response.status_code == 200:
            result = response.json()
            return result.get('access_token', '')
        else:
            logger.error(f"获取百度API令牌失败: {response.text}")
            raise STTError("获取百度API令牌失败，请检查百度语音识别配置")

    def transcribe_audio(self, audio_file_path: str, **kwargs) -> str:
        """使用百度语音识别API进行语音转文字"""
        if not self.api_key or not self.secret_key:
            raise STTError("百度API密钥未配置")

        if not os.path.exists(audio_file_path):
            raise STTError("音频文件不存在，请检查音频文件配置")

        try:
            access_token = self._get_access_token()

            # 读取音频文件
            with open(audio_file_path, 'rb') as audio_file:
                audio_data = audio_file.read()

            # 准备请求数据
            import base64
            data = {
                'format': self._get_audio_format(audio_file_path),
                'rate': 16000,  # 采样率
                'channel': 1,   # 声道数
                'cuid': 'dtcall_system',
                'token': access_token,
                'speech': base64.b64encode(audio_data).decode('utf-8'),
                'len': len(audio_data)
            }

            response = requests.post(self.stt_url, data=data, timeout=30)

            if response.status_code == 200:
                result = response.json()
                if result.get('err_no') == 0:
                    return result.get('result', [''])[0]
                else:
                    logger.error(f"百度语音识别失败: {result.get('err_msg', '未知错误')}")
                    raise STTError("百度语音识别失败，请检查音频文件或服务配置")
            else:
                logger.error(f"百度API请求失败: {response.status_code}")
                raise STTError("百度API请求失败，请检查百度语音识别配置")

        except STTError:
            raise
        except Exception as e:
            logger.error(f"百度语音转文字失败: {str(e)}")
            raise STTError("百度语音转文字失败，请检查音频文件或服务配置后重试")

    def _get_audio_format(self, file_path: str) -> str:
        """根据文件扩展名获取音频格式"""
        ext = os.path.splitext(file_path)[1].lower()
        format_map = {
            '.wav': 'wav',
            '.pcm': 'pcm',
            '.amr': 'amr',
            '.m4a': 'm4a',
        }
        return format_map.get(ext, 'wav')


@lru_cache(maxsize=1)
def _load_local_recognizer(model_path, num_threads):
    import sherpa_onnx

    root = Path(os.path.relpath(model_path))
    if not (root / 'model.int8.onnx').is_file() or not (root / 'tokens.txt').is_file():
        raise STTError('离线识别模型缺失，请安装包含语音模型的完整发布包或运行 setup_voice')
    recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=str(root / 'model.int8.onnx'), tokens=str(root / 'tokens.txt'),
        num_threads=num_threads, language='auto', use_itn=True,
    )
    return recognizer, Lock()


class LocalSTTService(STTService):
    """SenseVoice 中文离线识别，无API额度或外部识别请求。"""

    def __init__(self, model_path=None):
        super().__init__()
        self.model_path = str(model_path or settings.LOCAL_STT_MODEL_PATH)

    def transcribe_audio(self, audio_file_path, **kwargs):
        import numpy as np

        if not os.path.isfile(audio_file_path):
            raise STTError('音频文件不存在')
        if os.path.getsize(audio_file_path) > settings.STT_MAX_FILE_SIZE:
            raise STTError('音频文件不能超过25MB')
        try:
            decoded = subprocess.run(
                ['ffmpeg', '-v', 'error', '-nostdin', '-i', str(audio_file_path),
                 '-t', '61', '-f', 'f32le', '-ac', '1', '-ar', '16000', 'pipe:1'],
                capture_output=True, check=True, timeout=25,
            )
            samples = np.frombuffer(decoded.stdout, dtype='<f4')
            if not samples.size or samples.size > 60 * 16000:
                raise STTError('录音内容为空或超过60秒，请分段录音')
            recognizer, lock = _load_local_recognizer(self.model_path, settings.VOICE_NUM_THREADS)
            # ponytail: serialize inference per worker; use a dedicated inference worker if concurrency grows.
            with lock:
                stream = recognizer.create_stream()
                stream.accept_waveform(16000, samples)
                recognizer.decode_stream(stream)
                return stream.result.text.strip()
        except STTError:
            raise
        except FileNotFoundError as exc:
            raise STTError('缺少 ffmpeg 音频解码器，请安装发布包要求的系统依赖') from exc
        except (subprocess.SubprocessError, ValueError) as exc:
            raise STTError('录音格式无法解码，请检查音频内容') from exc
        except Exception as exc:
            logger.exception('本地语音识别失败')
            raise STTError('离线识别失败，请检查语音模型和 sherpa-onnx 依赖') from exc


class STTServiceFactory:
    """语音转文字服务工厂"""

    @staticmethod
    def create_service(service_type: str, **kwargs) -> STTService:
        """
        创建语音转文字服务实例

        Args:
            service_type: 服务类型，支持 'openai', 'baidu', 'local', 'free'
            **kwargs: 服务特定参数

        Returns:
            STTService实例
        """
        if service_type == 'openai':
            return OpenAISTTService(
                api_key=kwargs.get('api_key'),
                base_url=kwargs.get('base_url'),
                model=kwargs.get('model')
            )
        elif service_type == 'baidu':
            return BaiduSTTService(
                api_key=kwargs.get('api_key'),
                secret_key=kwargs.get('secret_key')
            )
        elif service_type in ('local', 'free'):
            return LocalSTTService(model_path=kwargs.get('model_path'))
        else:
            raise ValueError(f"不支持的语音转文字服务类型: {service_type}")


class STTError(Exception):
    """语音转文字服务异常"""


def transcribe_audio_file(
        audio_file_path: str,
        service_type: str = 'auto',
        **kwargs) -> str:
    """
    便捷函数：使用指定服务类型转写音频文件

    Args:
        audio_file_path: 音频文件路径
        service_type: 服务类型 ('auto', 'openai', 'baidu', 'local', 'free')
        **kwargs: 服务特定参数

    Returns:
        str: 转写后的文本
    """
    if service_type == 'auto':
        configured_service = get_configured_stt_service()
        if configured_service:
            service_type = configured_service.pop('service_type', 'openai')
            kwargs = {**configured_service, **kwargs}
        else:
            service_type = getattr(settings, 'DEFAULT_STT_SERVICE', 'free')

    service = STTServiceFactory.create_service(service_type, **kwargs)
    return service.transcribe_audio(audio_file_path, **kwargs)
