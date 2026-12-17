"""极简 JSON Schema 校验器（draft-07 子集）。

只支持本项目 schema 用到的关键字：type / required / properties / items /
enum / additionalProperties / minItems / maxItems / $ref(无)。
足够在 Agent 之间做"契约不满足即拒绝传递"的硬门禁，且零第三方依赖。
"""
from __future__ import annotations

from typing import Any, Dict, List

_TYPE_MAP = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}


class SchemaError(ValueError):
    pass


def _type_ok(value: Any, expected: Any) -> bool:
    options = expected if isinstance(expected, list) else [expected]
    for opt in options:
        py = _TYPE_MAP.get(opt)
        if py is None:
            continue
        if opt == "integer" and isinstance(value, bool):
            continue
        if isinstance(value, py):
            return True
    return False


def validate(value: Any, schema: Dict[str, Any], path: str = "$") -> None:
    if "type" in schema and not _type_ok(value, schema["type"]):
        raise SchemaError(f"{path}: 期望类型 {schema['type']}，实际 {type(value).__name__}")

    if "enum" in schema and value not in schema["enum"]:
        raise SchemaError(f"{path}: 取值 {value!r} 不在枚举 {schema['enum']} 中")

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise SchemaError(f"{path}: 缺少必填字段 {key!r}")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            extra = set(value) - set(props)
            if extra:
                raise SchemaError(f"{path}: 存在未声明字段 {sorted(extra)}")
        for key, sub in props.items():
            if key in value and isinstance(sub, dict) and sub:
                validate(value[key], sub, f"{path}.{key}")

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            raise SchemaError(f"{path}: 数组长度 {len(value)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise SchemaError(f"{path}: 数组长度 {len(value)} > maxItems {schema['maxItems']}")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict) and item_schema:
            for i, item in enumerate(value):
                validate(item, item_schema, f"{path}[{i}]")


def validate_or_raise(value: Any, schema: Dict[str, Any], what: str) -> None:
    try:
        validate(value, schema)
    except SchemaError as exc:
        raise SchemaError(f"[{what}] 契约校验失败 -> {exc}") from exc
