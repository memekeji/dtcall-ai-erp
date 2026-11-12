"""
条件判断节点处理器
"""

import re
import operator
from typing import Any, Dict, Set
from .base_processor import BaseNodeProcessor, NodeProcessorRegistry


class SafeExpressionEvaluator:
    """仅解释白名单 AST 节点，不执行 Python 代码或调用对象方法。"""

    @classmethod
    def safe_eval(cls, expression, context=None):
        return bool(cls.safe_eval_value(expression, context))

    @classmethod
    def safe_eval_value(cls, expression, context=None):
        import ast
        context = context or {}
        expression = re.sub(r'\{\{\s*([\w]+)\s*\}\}', r'\1', expression)
        comparisons = {
            ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
            ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
            ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b,
            ast.Is: operator.is_, ast.IsNot: operator.is_not,
        }
        arithmetic = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.FloorDiv: operator.floordiv,
            ast.Mod: operator.mod,
            ast.Pow: operator.pow,
        }

        def evaluate(node):
            if isinstance(node, ast.Constant):
                return node.value
            if isinstance(node, ast.Name):
                if node.id.startswith('_') or node.id not in context:
                    raise ValueError(f'条件变量不存在或不可访问: {node.id}')
                return context[node.id]
            if isinstance(node, (ast.List, ast.Tuple)):
                return [evaluate(item) for item in node.elts]
            if isinstance(node, ast.Subscript):
                return evaluate(node.value)[evaluate(node.slice)]
            if isinstance(node, ast.UnaryOp):
                op = {ast.Not: operator.not_, ast.USub: operator.neg, ast.UAdd: operator.pos}.get(type(node.op))
                if op:
                    return op(evaluate(node.operand))
            if isinstance(node, ast.BinOp):
                op = arithmetic.get(type(node.op))
                if not op:
                    raise ValueError('不支持的算术运算')
                left = evaluate(node.left)
                right = evaluate(node.right)
                if isinstance(node.op, ast.Pow) and abs(right) > 100:
                    raise ValueError('幂运算指数过大')
                return op(left, right)
            if isinstance(node, ast.BoolOp):
                for item in node.values:
                    value = evaluate(item)
                    if isinstance(node.op, ast.And) and not value:
                        return False
                    if isinstance(node.op, ast.Or) and value:
                        return True
                return isinstance(node.op, ast.And)
            if isinstance(node, ast.Compare):
                left = evaluate(node.left)
                for op, right_node in zip(node.ops, node.comparators):
                    right = evaluate(right_node)
                    if type(op) not in comparisons:
                        raise ValueError('不支持的比较运算')
                    if not comparisons[type(op)](left, right):
                        return False
                    left = right
                return True
            raise ValueError('条件表达式包含不支持的操作')

        try:
            if not isinstance(expression, str) or len(expression) > 4096:
                raise ValueError('条件表达式无效或过长')
            return evaluate(ast.parse(expression.strip(), mode='eval').body)
        except (SyntaxError, TypeError, KeyError, IndexError, RecursionError) as exc:
            raise ValueError('条件表达式无效: ' + str(exc)) from exc

    @classmethod
    def is_safe_expression(cls, expression):
        import ast
        try:
            tree = ast.parse(expression, mode='eval')
            return not any(isinstance(node, (ast.Call, ast.Attribute, ast.Lambda, ast.NamedExpr)) for node in ast.walk(tree))
        except SyntaxError:
            return False


@NodeProcessorRegistry.register('condition')
class ConditionProcessor(BaseNodeProcessor):
    """条件判断节点处理器"""

    @classmethod
    def get_display_name(cls):
        return "条件判断节点"

    @classmethod
    def get_icon(cls):
        return "layui-icon-vercode"

    @classmethod
    def get_description(cls):
        return "根据条件判断执行不同的分支"

    def _get_config_schema(self) -> dict:
        """获取条件判断节点的配置模式"""
        return {
            'condition_type': {
                'type': 'string',
                'required': True,
                'label': '条件类型',
                'default': 'if_else',
                'options': [
                    {'value': 'if_else', 'label': '如果-否则'},
                    {'value': 'switch', 'label': '多条件分支'},
                    {'value': 'comparison', 'label': '比较判断'},
                    {'value': 'logical', 'label': '逻辑判断'}
                ],
                'description': '选择条件判断的类型'
            },
            'condition_expression': {
                'type': 'string',
                'required': True,
                'label': '条件表达式',
                'placeholder': '例如：{{age}} > 18',
                'description': '条件判断表达式，支持变量替换和基本运算符'
            },
            'true_branch_label': {
                'type': 'string',
                'required': False,
                'label': '真值分支标签',
                'default': '是',
                'description': '条件为真时的分支标签'
            },
            'false_branch_label': {
                'type': 'string',
                'required': False,
                'label': '假值分支标签',
                'default': '否',
                'description': '条件为假时的分支标签'
            },
            'strict_mode': {
                'type': 'boolean',
                'required': False,
                'label': '严格模式',
                'default': False,
                'description': '启用严格模式，表达式必须完全匹配'
            }
        }

    def execute(self, config: dict, context: dict) -> dict:
        """执行条件判断节点逻辑"""
        condition_type = config.get('condition_type', 'if_else')
        condition_expression = config.get('condition_expression', '')
        strict_mode = config.get('strict_mode', False)

        # 替换表达式中的变量
        expression = condition_expression

        # 评估条件表达式
        condition_result = SafeExpressionEvaluator.safe_eval(expression, context)

        return {
            'condition_result': condition_result,
            'condition_expression': expression,
            'branch_selected': 'true' if condition_result else 'false',
            'true_branch_label': config.get('true_branch_label', '是'),
            'false_branch_label': config.get('false_branch_label', '否')
        }

    def _evaluate_condition(self, expression: str, strict_mode: bool) -> bool:
        """评估条件表达式"""
        return SafeExpressionEvaluator.safe_eval(expression, {})


@NodeProcessorRegistry.register('multi_condition')
class MultiConditionProcessor(ConditionProcessor):
    """多条件分支节点处理器"""

    @classmethod
    def get_display_name(cls):
        return "多条件分支节点"

    @classmethod
    def get_icon(cls):
        return "layui-icon-senior"

    @classmethod
    def get_description(cls):
        return "支持多个条件分支的判断节点"

    def _get_config_schema(self) -> dict:
        """获取多条件分支节点的配置模式"""
        base_schema = super()._get_config_schema()

        # 为多条件分支添加特定配置
        base_schema.update({
            'conditions': {
                'type': 'array',
                'required': True,
                'label': '条件列表',
                'description': '多个条件分支配置',
                'items': {
                    'type': 'object',
                    'properties': {
                        'condition': {
                            'type': 'string',
                            'required': True,
                            'label': '条件表达式'
                        },
                        'branch_label': {
                            'type': 'string',
                            'required': True,
                            'label': '分支标签'
                        }
                    }
                }
            },
            'default_branch': {
                'type': 'string',
                'required': False,
                'label': '默认分支',
                'description': '当所有条件都不满足时的默认分支'
            }
        })

        return base_schema

    def execute(self, config: dict, context: dict) -> dict:
        """执行多条件分支节点逻辑"""
        conditions = config.get('conditions', [])
        default_branch = config.get('default_branch', 'default')

        selected_branch = default_branch
        matched_condition = None

        # 遍历所有条件
        for condition_config in conditions:
            condition_expression = condition_config.get('condition', '')
            branch_label = condition_config.get('branch_label', '')

            # 替换表达式中的变量
            expression = condition_expression

            # 评估条件
            if SafeExpressionEvaluator.safe_eval(expression, context):
                selected_branch = branch_label
                matched_condition = condition_expression
                break

        return {
            'selected_branch': selected_branch,
            'matched_condition': matched_condition,
            'total_conditions': len(conditions),
            'default_branch_used': selected_branch == default_branch
        }


@NodeProcessorRegistry.register('switch')
class SwitchProcessor(MultiConditionProcessor):
    """多条件分支节点处理器（switch类型）"""

    @classmethod
    def get_display_name(cls):
        return "多条件分支节点"

    @classmethod
    def get_icon(cls):
        return "layui-icon-list"

    @classmethod
    def get_description(cls):
        return "支持多个条件分支的判断节点"

    def _get_config_schema(self) -> dict:
        """获取多条件分支节点的配置模式"""
        return super()._get_config_schema()

    def execute(self, config: dict, context: dict) -> dict:
        """执行多条件分支节点逻辑"""
        return super().execute(config, context)
