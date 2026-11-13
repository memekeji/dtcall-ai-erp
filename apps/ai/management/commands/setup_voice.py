"""Install the pinned, redistributable offline speech models."""
import base64
import hashlib
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


MODEL_PACKAGES = (
    (677614055, 'kokoro-int8-multi-lang-v1_1', 147052523,
     '259c9c8bc906d6078e4e0570421885dabb68b539c2f970fcbb890a58eeaf3e9c'),
    (291346584, 'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09', 165783878,
     '7305f7905bfcf77fa0b39388a313f3da35c68d971661a65475b56fb2162c8e63'),
)
MODEL_LICENSES = {
    'kokoro-int8-multi-lang-v1_1': 'hexgrad/kokoro',
    'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09': 'FunAudioLLM/SenseVoice',
}


class Command(BaseCommand):
    help = '安装并校验离线中文语音模型，安装后不再需要联网或API密钥'

    def handle(self, *args, **options):
        root = Path(settings.VOICE_MODEL_ROOT)
        root.mkdir(parents=True, exist_ok=True)
        manifest_path = root / 'models.json'
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            if manifest.get('files') and all(
                (root / name).resolve().is_relative_to(root.resolve())
                and (root / name).is_file() and hashlib.sha256((root / name).read_bytes()).hexdigest() == digest
                for name, digest in manifest['files'].items()
            ):
                self.save_manifest(root)
                self.stdout.write(self.style.SUCCESS('离线语音模型已安装，文件校验通过'))
                return

        with tempfile.TemporaryDirectory(dir=root) as temporary:
            stage = Path(temporary)
            for asset_id, name, size, checksum in MODEL_PACKAGES:
                url = f'https://api.github.com/repos/k2-fsa/sherpa-onnx/releases/assets/{asset_id}?download=1&size=4194304'
                archive = stage / f'{name}.tar.bz2'
                self.stdout.write(f'下载 {name} ...')
                digest = hashlib.sha256()
                try:
                    with archive.open('wb') as handle:
                        for start in range(0, size, 4 * 1024 * 1024):
                            end = min(start + 4 * 1024 * 1024, size) - 1
                            headers = {'Accept': 'application/octet-stream', 'Range': f'bytes={start}-{end}'}
                            response = requests.get(url, headers=headers, stream=True, timeout=(15, 30))
                            response.raise_for_status()
                            if response.status_code != 206 or response.headers.get('Content-Range') != f'bytes {start}-{end}/{size}':
                                response.close()
                                raise CommandError('模型下载未返回指定的数据区间')
                            received = 0
                            for chunk in response.iter_content(1024 * 1024):
                                handle.write(chunk)
                                digest.update(chunk)
                                received += len(chunk)
                            url = response.url
                            response.close()
                            if received != end - start + 1:
                                raise CommandError('模型下载数据不完整')
                            self.stdout.write(f'{name}: {(end + 1) * 100 // size}%')
                    if digest.hexdigest() != checksum:
                        raise CommandError(f'{name} 模型校验失败，请重新安装')
                    with tarfile.open(archive) as package:
                        if any(item.name != name and not item.name.startswith(name + '/') for item in package.getmembers()):
                            raise CommandError('模型压缩包目录不符合预期')
                        package.extractall(stage, filter='data')
                    source = stage / name
                    destination = root / name
                    shutil.copytree(source, destination, dirs_exist_ok=True)
                except (requests.RequestException, tarfile.TarError, OSError) as exc:
                    raise CommandError(f'离线语音模型安装失败: {exc}') from exc

        self.save_manifest(root)
        self.stdout.write(self.style.SUCCESS('离线中文识别与语音合成模型已安装并完成校验'))

    def save_manifest(self, root):
        for _, name, _, _ in MODEL_PACKAGES:
            repo = MODEL_LICENSES.get(name)
            if not repo:
                continue
            license_path = root / name / 'LICENSE'
            if not license_path.is_file():
                try:
                    response = requests.get(f'https://api.github.com/repos/{repo}/license', timeout=(15, 30))
                    response.raise_for_status()
                    content = base64.b64decode(response.json()['content'], validate=False)
                    if not content.strip():
                        raise ValueError('empty license')
                    license_path.write_bytes(content)
                except (requests.RequestException, KeyError, ValueError, OSError) as exc:
                    raise CommandError(f'模型许可保存失败: {exc}') from exc
            (root / name / 'SOURCE.txt').write_text(
                f'Model source: https://github.com/{repo}\nONNX distribution: https://github.com/k2-fsa/sherpa-onnx\n',
                encoding='utf-8',
            )
        files = {
            path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for _, name, _, _ in MODEL_PACKAGES
            for path in sorted((root / name).rglob('*')) if path.is_file()
        }
        (root / 'models.json').write_text(json.dumps({'files': files}, ensure_ascii=False, indent=2), encoding='utf-8')
