import re
from datetime import date, timedelta

from data.generate import AS_OF_DATE


CHINESE_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _parse_day_count(value: str) -> int:
    if value.isdigit():
        return int(value)

    section = 0
    number = 0
    for character in value:
        if character in CHINESE_DIGITS:
            number = CHINESE_DIGITS[character]
        elif character == "十":
            section += (number or 1) * 10
            number = 0
        elif character == "百":
            section += (number or 1) * 100
            number = 0
        else:
            raise ValueError("无法识别时间范围，请用数字或中文数字表示天数。")
    return section + number


def parse_time_window(question: str, as_of_date: date = AS_OF_DATE) -> dict:
    q = question.lower()
    month_match = re.search(r"本月", q)
    if month_match:
        start = as_of_date.replace(day=1)
        end = as_of_date
        return {
            "window_days": (end - start).days,
            "window_range": [start.isoformat(), end.isoformat()],
            "window_label": "本月截至基准日",
        }

    day_match = re.search(r"(?:最近|近|过去(?:的)?)\s*(\d+|[零一二两三四五六七八九十百]+)\s*(?:天|日)", q)
    if day_match:
        window_days = _parse_day_count(day_match.group(1))
    elif any(term in q for term in ["近一个月", "最近一个月", "近一月", "最近一月", "过去一个月", "过去一月"]):
        window_days = 30
    elif any(term in q for term in ["近4周", "近四周", "最近4周", "最近四周", "过去4周", "过去四周"]):
        window_days = 28
    elif any(term in q for term in ["两周", "近2周", "最近2周", "过去2周", "半个月"]):
        window_days = 14
    else:
        window_days = 7

    if not 1 <= window_days <= 366:
        raise ValueError("时间范围请使用 1 到 366 天。")

    start = as_of_date - timedelta(days=window_days)
    return {
        "window_days": window_days,
        "window_range": [start.isoformat(), as_of_date.isoformat()],
        "window_label": f"近{window_days}天",
    }
