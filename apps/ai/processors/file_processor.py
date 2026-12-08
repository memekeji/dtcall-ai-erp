"""
文件操作节点处理器
"""

from .base_processor import BaseNodeProcessor, NodeProcessorRegistry


@NodeProcessorRegistry.register('file_operation')
class FileOperationProcessor(BaseNodeProcessor):
    """文件操作节点处理器"""

    @classmethod
    def get_display_name(cls):
        return "文件操作节点"

    @classmethod
    def get_icon(cls):
        return "layui-icon-file"

    @classmethod
    def get_description(cls):
        return "执行文件系统操作"

    def _get_config_schema(self) -> dict:
        """获取文件操作节点的配置模式"""
        return {
            'operation_type': {
                'type': 'string',
                'required': True,
                'label': '操作类型',
                'options': [
                    {'value': 'create_dir', 'label': '创建目录'},
                    {'value': 'delete_dir', 'label': '删除目录'},
                    {'value': 'upload_file', 'label': '上传文件'},
                    {'value': 'download_file', 'label': '下载文件'},
                    {'value': 'copy_file', 'label': '复制文件'},
                    {'value': 'move_file', 'label': '移动文件'},
                    {'value': 'delete_file', 'label': '删除文件'},
                    {'value': 'read_file', 'label': '读取文件'},
                    {'value': 'write_file', 'label': '写入文件'}
                ],
                'description': '选择要执行的文件操作类型'
            },
            'source_path': {
                'type': 'string',
                'required': False,
                'label': '源路径',
                'description': '源文件或目录路径',
                'depends_on': {
                    'operation_type': ['copy_file', 'move_file', 'delete_file', 'read_file', 'download_file']
                }
            },
            'target_path': {
                'type': 'string',
                'required': False,
                'label': '目标路径',
                'description': '目标文件或目录路径',
                'depends_on': {
                    'operation_type': ['create_dir', 'copy_file', 'move_file', 'write_file']
                }
            },
            'file_content': {
                'type': 'string',
                'required': False,
                'label': '文件内容',
                'description': '要写入的文件内容',
                'depends_on': {'operation_type': 'write_file'}
            },
            'encoding': {
                'type': 'string',
                'required': False,
                'label': '编码格式',
                'default': 'utf-8',
                'options': [
                    {'value': 'utf-8', 'label': 'UTF-8'},
                    {'value': 'gbk', 'label': 'GBK'},
                    {'value': 'ascii', 'label': 'ASCII'}
                ],
                'description': '文件编码格式'
            },
            'recursive': {
                'type': 'boolean',
                'required': False,
                'label': '递归操作',
                'default': False,
                'description': '是否递归处理子目录'
            },
            'overwrite': {
                'type': 'boolean',
                'required': False,
                'label': '覆盖文件',
                'default': False,
                'description': '是否覆盖已存在的文件'
            },
            'timeout': {
                'type': 'number',
                'required': False,
                'label': '超时时间',
                'default': 30,
                'min': 1,
                'max': 300,
                'description': '操作超时时间（秒）'
            }
        }

    def execute(self, config: dict, context: dict) -> dict:
        return {'success': False, 'error': '工作流不支持直接访问服务器文件，请使用具备权限控制的网盘功能'}


