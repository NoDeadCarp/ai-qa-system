"""
xlsx 题库加载与解析模块

支持智能列名识别 — 不要求用户使用精确列名。
常见的列名别名都会被自动识别。
"""
import re
from pathlib import Path
from typing import Optional

from openpyxl import load_workbook

from models import QuestionItem


# ─── 列名别名映射 ─────────────────────────────────────────────
# 每一组 key 对应一个语义字段，value 是该字段可能出现的列名
COLUMN_ALIASES = {
    "type":    ["题型", "类型", "type", "题目类型", "question_type"],
    "question": ["题目", "问题", "question", "题干", "title", "内容"],
    "option_a": ["选项A", "A", "option_a", "选择A", "A选项", "选项 A"],
    "option_b": ["选项B", "B", "option_b", "选择B", "B选项", "选项 B"],
    "option_c": ["选项C", "C", "option_c", "选择C", "C选项", "选项 C"],
    "option_d": ["选项D", "D", "option_d", "选择D", "D选项", "选项 D"],
    "option_e": ["选项E", "E", "option_e", "选择E", "E选项", "选项 E"],
    "option_f": ["选项F", "F", "option_f", "选择F", "F选项", "选项 F"],
    "option_g": ["选项G", "G", "option_g", "选择G", "G选项", "选项 G"],
    "answer":   ["答案", "answer", "正确答案", "正确选项", "结果", "key"],
}


def _normalize(text: str) -> str:
    """去除空格、全角转半角、转小写，用于列名匹配"""
    return text.replace(" ", "").replace("　", "").lower()


def _detect_column_map(headers: list[str]) -> dict[str, int]:
    """
    根据表头行自动检测每一列的语义字段。

    参数:
        headers: 第一行的所有单元格值

    返回:
        {"type": 0, "question": 1, "option_a": 2, ...}
        值为该列在 sheet 中的列索引（0-based）
    """
    col_map: dict[str, int] = {}

    for idx, raw_header in enumerate(headers):
        if raw_header is None:
            continue
        h = _normalize(str(raw_header))
        for field, aliases in COLUMN_ALIASES.items():
            if field not in col_map:  # 只匹配第一个（避免重复列干扰）
                for alias in aliases:
                    if h == _normalize(alias):
                        col_map[field] = idx
                        break

    return col_map


def is_structured_bank(file_path: str) -> bool:
    """
    检测 xlsx 文件是否为已结构化的题库格式。

    判断标准：第一行表头中能识别出「题目」和「答案」两列。
    返回 True 表示可直接加载；False 表示可能是单列格式，需要转换。
    """
    path = Path(file_path)
    if not path.exists():
        return False

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    if not rows:
        return False

    headers = [str(cell) if cell is not None else "" for cell in rows[0]]
    col_map = _detect_column_map(headers)
    return "question" in col_map and "answer" in col_map


def load_question_bank(file_path: str) -> list[QuestionItem]:
    """
    加载 xlsx 题库文件，解析为 QuestionItem 列表。

    参数:
        file_path: xlsx 文件路径

    返回:
        QuestionItem 列表，序号从 1 开始
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"题库文件不存在: {file_path}")

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        wb.close()
        raise ValueError("题库至少需要包含表头行和一行数据")

    headers = [str(cell) if cell is not None else "" for cell in rows[0]]
    col_map = _detect_column_map(headers)

    # 校验必要列
    required = ["question", "answer"]
    missing = [r for r in required if r not in col_map]
    if missing:
        wb.close()
        raise ValueError(
            f"缺少必要列: {missing}。"
            f"检测到的列: {headers}。"
            f"请确保题库包含「题目」和「答案」列。"
        )

    questions: list[QuestionItem] = []

    for row_idx, row in enumerate(rows[1:], start=1):
        cells = [str(cell).strip() if cell is not None else "" for cell in row]

        question_text = _safe_get(cells, col_map.get("question"))
        if not question_text:
            continue  # 跳过空行

        q_type = _safe_get(cells, col_map.get("type"), default="未知")
        answer = _safe_get(cells, col_map.get("answer"), default="")

        # 收集选项
        option_a = _safe_get(cells, col_map.get("option_a"))
        option_b = _safe_get(cells, col_map.get("option_b"))
        option_c = _safe_get(cells, col_map.get("option_c"))
        option_d = _safe_get(cells, col_map.get("option_d"))
        option_e = _safe_get(cells, col_map.get("option_e"))
        option_f = _safe_get(cells, col_map.get("option_f"))
        option_g = _safe_get(cells, col_map.get("option_g"))

        item = QuestionItem(
            index=row_idx,
            question_type=q_type,
            question=question_text,
            option_a=option_a,
            option_b=option_b,
            option_c=option_c,
            option_d=option_d,
            option_e=option_e,
            option_f=option_f,
            option_g=option_g,
            answer=answer,
        )
        questions.append(item)

    wb.close()
    return questions


def _safe_get(cells: list[str], col_idx: Optional[int], default: str = "") -> str:
    """安全获取单元格值"""
    if col_idx is not None and col_idx < len(cells):
        return cells[col_idx]
    return default
