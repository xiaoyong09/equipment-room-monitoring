"""Keep a composite meter's numeric identity fixed when a display disappears."""

import math


def display_name(config, index):
    return next((str(config[key]).strip() for key in ("name", "field_name", "id", "key", "label")
                 if str(config.get(key) or "").strip()), f"field_{index + 1}")


def validate_digital_meter_fields(config):
    fields = config.get("sub_displays")
    if fields is None or fields == []:
        return
    if not isinstance(fields, list) or len(fields) > 32:
        raise ValueError("数字仪表显示区必须为列表，最多 32 个")
    names, primary_count = set(), 0
    for index, field in enumerate(fields):
        if not isinstance(field, dict):
            raise ValueError("数字仪表显示区必须为对象")
        if any(key in field and not isinstance(field[key], bool) for key in ("is_primary", "field_text_only")):
            raise ValueError("主读数与文字显示标记必须使用布尔值")
        name = display_name(field, index)
        if name in names:
            raise ValueError("数字仪表显示区名称必须唯一")
        names.add(name)
        try:
            values = []
            for key, default in (("x", 0), ("y", 0), ("width", 1), ("height", 1)):
                raw = field.get(key, default)
                if raw is None or isinstance(raw, bool) or str(raw).strip() == "":
                    raise ValueError()
                values.append(float(raw))
            x, y, width, height = values
            if not all(math.isfinite(value) for value in values) or min(x, y) < 0 or min(width, height) <= 0 or x + width > 1 + 1e-8 or y + height > 1 + 1e-8:
                raise ValueError()
        except (TypeError, ValueError, OverflowError):
            raise ValueError("数字仪表显示区须使用 ROI 内 0—1 的有效相对范围，不得越界") from None
        if field.get("is_primary"):
            primary_count += 1
            if field.get("field_text_only"):
                raise ValueError("文字显示区不能作为数值主读数")
    if primary_count > 1:
        raise ValueError("数字仪表最多指定一个数值主读数")
