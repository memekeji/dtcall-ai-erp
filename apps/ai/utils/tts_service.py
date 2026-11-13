"""
数字人神经语音服务。默认使用本地 Kokoro，显式配置时使用指定的语音服务。
"""

import base64
import json
import io
import os
import wave
from functools import lru_cache
from html import escape
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional

from django.conf import settings


class TTSError(Exception):
    """文本转语音服务异常"""


@lru_cache(maxsize=1)
def _load_local_tts(model_path, num_threads):
    import sherpa_onnx

    # Native FST readers on Windows require paths without the workspace's Unicode prefix.
    root = Path(os.path.relpath(model_path))
    if not all((root / name).is_file() for name in (
        'model.int8.onnx', 'voices.bin', 'tokens.txt', 'lexicon-zh.txt', 'lexicon-us-en.txt',
        'date-zh.fst', 'number-zh.fst', 'phone-zh.fst',
    )):
        raise TTSError('离线合成模型缺失，请安装包含语音模型的完整发布包或运行 setup_voice')
    config = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(root / 'model.int8.onnx'), voices=str(root / 'voices.bin'),
                tokens=str(root / 'tokens.txt'),
                lexicon=','.join(str(root / name) for name in ('lexicon-us-en.txt', 'lexicon-zh.txt')),
            ),
            num_threads=num_threads, provider='cpu',
        ),
        rule_fsts=','.join(str(root / name) for name in ('date-zh.fst', 'number-zh.fst', 'phone-zh.fst')),
        max_num_sentences=1,
    )
    if not config.validate():
        raise TTSError('离线合成模型配置校验失败')
    return sherpa_onnx.OfflineTts(config), Lock()


class LocalTTSService:
    """本地文本转语音服务"""

    MAX_TEXT_LENGTH = 600
    STYLE_PRESETS = {
        "natural": {"rate": "-2%", "speed": .98},
        "calm": {"rate": "-8%", "speed": .92},
        "crisp": {"rate": "+4%", "speed": 1.04},
    }

    def synthesize_wav(
        self,
        text: str,
        voice_name: Optional[str] = None,
        voice_style: str = "natural",
    ) -> bytes:
        content = self._normalize_text(text)
        if not content:
            raise TTSError("播报内容不能为空")

        configured_audio = self._try_configured_tts(content, voice_name, voice_style)
        if configured_audio:
            return configured_audio
        return self._synthesize_offline_tts(content, voice_name, voice_style)

    def list_voices(self) -> List[Dict[str, str]]:
        configured = self._get_enabled_tts_config()
        if configured:
            extra = self._parse_extra_config(configured)
            voices = extra.get("voices")
            if isinstance(voices, list):
                return [
                    {
                        "name": str(item.get("name") or item.get("voice") or ""),
                        "culture": str(item.get("culture") or item.get("lang") or "zh-CN"),
                        "gender": str(item.get("gender") or ""),
                        "age": "Neural",
                        "source": "configured",
                    }
                    for item in voices
                    if isinstance(item, dict)
                ]
            default_voice = extra.get("voice") or self._default_voice_for_provider(configured.provider)
            return [{
                "name": default_voice,
                "culture": extra.get("lang") or "zh-CN",
                "gender": "",
                "age": "Neural",
                "source": configured.get_provider_display(),
            }]

        return [{'name': 'zf_001', 'culture': 'zh-CN', 'gender': 'Female', 'age': 'Neural', 'source': 'Kokoro 本地离线'}]

    def _normalize_text(self, text: str) -> str:
        content = " ".join(str(text or "").split())
        content = content.replace("DTCALL", "D T Call").replace("DTCall", "D T Call")
        content = content.replace("AI", "A I")
        return content[: self.MAX_TEXT_LENGTH]

    def _get_enabled_tts_config(self):
        from apps.system.models import ServiceCategory, ServiceConfiguration

        return (
            ServiceConfiguration.objects.filter(category=ServiceCategory.TTS, is_enabled=True)
            .order_by("-status", "-updated_at")
            .first()
        )

    def _parse_extra_config(self, config) -> Dict[str, Any]:
        raw = getattr(config, "extra_config", "") or "{}"
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            return {}

    def _try_configured_tts(
        self,
        text: str,
        voice_name: Optional[str],
        voice_style: str,
    ) -> Optional[bytes]:
        config = self._get_enabled_tts_config()
        if not config:
            return None

        try:
            provider = (config.provider or "").lower()
            audio = (self._synthesize_azure_tts(config, text, voice_name, voice_style)
                     if provider == 'azure' else self._synthesize_http_tts(config, text, voice_name, voice_style))
            if not audio:
                raise TTSError('已配置的语音服务未返回音频')
            return audio
        except TTSError:
            raise
        except Exception as exc:
            raise TTSError('已配置的语音服务调用失败，请检查系统服务配置中的 TTS 地址、凭证及音色') from exc

    def _default_voice_for_provider(self, provider: str) -> str:
        provider = (provider or "").lower()
        if provider == "azure":
            return "zh-CN-XiaoxiaoNeural"
        if provider == "aliyun":
            return "longxiaochun"
        if provider == "tencent":
            return "101001"
        if provider == "baidu":
            return "5003"
        return "zh-CN-XiaoxiaoNeural"

    def _build_azure_ssml(self, text: str, voice: str, voice_style: str) -> str:
        style = self.STYLE_PRESETS.get(voice_style) or self.STYLE_PRESETS["natural"]
        content = escape(text, quote=True)
        if voice == 'zh-CN-XiaoxiaoNeural' and voice_style == 'natural':
            content = f'<mstts:express-as style="friendly" styledegree="1">{content}</mstts:express-as>'
        return (
            '<speak version="1.0" xml:lang="zh-CN" '
            'xmlns="http://www.w3.org/2001/10/synthesis" '
            'xmlns:mstts="https://www.w3.org/2001/mstts">'
            f'<voice name="{escape(voice, quote=True)}">'
            f'<prosody rate="{style["rate"]}">'
            f"{content}"
            "</prosody>"
            "</voice>"
            "</speak>"
        )

    def _synthesize_azure_tts(
        self,
        config,
        text: str,
        voice_name: Optional[str],
        voice_style: str,
    ) -> bytes:
        import requests

        extra = self._parse_extra_config(config)
        base_url = (config.base_url or "").rstrip("/")
        endpoint = extra.get("endpoint") or base_url
        if not endpoint.endswith("/cognitiveservices/v1"):
            endpoint = f"{endpoint}/cognitiveservices/v1"

        voice = voice_name or extra.get("voice") or "zh-CN-XiaoxiaoNeural"
        response = requests.post(
            endpoint,
            data=self._build_azure_ssml(text, voice, voice_style).encode("utf-8"),
            headers={
                "Ocp-Apim-Subscription-Key": config.api_key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": extra.get(
                    "output_format", "riff-24khz-16bit-mono-pcm"
                ),
                "User-Agent": "dtcall-tts",
            },
            timeout=int(extra.get("timeout", 20)),
        )
        if response.status_code >= 400:
            raise TTSError(f"Azure TTS调用失败: {response.status_code}")
        return response.content

    def _synthesize_http_tts(
        self,
        config,
        text: str,
        voice_name: Optional[str],
        voice_style: str,
    ) -> bytes:
        import requests

        extra = self._parse_extra_config(config)
        voice = voice_name or extra.get("voice") or self._default_voice_for_provider(config.provider)
        headers = extra.get("headers") if isinstance(extra.get("headers"), dict) else {}
        headers = {
            "Authorization": f"Bearer {config.api_key}" if config.api_key else "",
            **headers,
        }
        headers = {key: value for key, value in headers.items() if value}
        payload = {
            extra.get("text_field", "text"): text,
            extra.get("voice_field", "voice"): voice,
            extra.get("style_field", "style"): voice_style,
        }
        if extra.get("model"):
            payload[extra.get("model_field", "model")] = extra["model"]

        response = requests.post(
            config.base_url,
            json=payload,
            headers=headers,
            timeout=int(extra.get("timeout", 30)),
        )
        if response.status_code >= 400:
            raise TTSError(f"TTS服务调用失败: {response.status_code}")

        content_type = response.headers.get("Content-Type", "").lower()
        if content_type.startswith("audio/") or response.content[:4] == b"RIFF":
            return response.content

        data = response.json()
        audio_base64 = data.get(extra.get("audio_base64_field", "audio_base64"))
        if audio_base64:
            return base64.b64decode(audio_base64)
        audio_url = data.get(extra.get("audio_url_field", "audio_url"))
        if audio_url:
            audio_response = requests.get(audio_url, timeout=int(extra.get("timeout", 30)))
            if audio_response.status_code >= 400:
                raise TTSError(f"TTS音频下载失败: {audio_response.status_code}")
            return audio_response.content
        raise TTSError("TTS服务未返回音频内容")

    def _synthesize_offline_tts(self, text, voice_name, voice_style):
        import numpy as np

        try:
            engine, lock = _load_local_tts(str(settings.LOCAL_TTS_MODEL_PATH), settings.VOICE_NUM_THREADS)
            speaker = voice_name or 'zf_001'
            if speaker != 'zf_001':
                raise TTSError('本地语音音色不存在')
            style = self.STYLE_PRESETS[voice_style]
            # ponytail: serialize CPU synthesis per worker; use a dedicated inference worker if concurrency grows.
            with lock:
                audio = engine.generate(text, sid=3, speed=style['speed'])
            if not len(audio.samples):
                raise TTSError('离线语音合成未返回音频')
            output = io.BytesIO()
            with wave.open(output, 'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(audio.sample_rate)
                wav.writeframes((np.clip(audio.samples, -1, 1) * 32767).astype('<i2').tobytes())
            return output.getvalue()
        except TTSError:
            raise
        except Exception as exc:
            raise TTSError('离线语音合成失败，请检查模型文件和 sherpa-onnx 依赖') from exc
