"""
题库格式转换工具

将"一行一题"的原始格式转换为结构化 xlsx。

输入格式（每行一个单元格，内容全部挤在一起）：
    题目文本...（ ）。A、选项内容B、选项内容C、选项内容D、选项内容 正确答案：C

输出格式（结构化列）：
    题型 | 题目 | 选项A | 选项B | 选项C | 选项D | 答案
"""
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook


# ─── 正则模式 ──────────────────────────────────────────────────

# 匹配答案：支持多种格式
#   正确答案：C
#   正确答案：ABC
#   正确答案：A、B、C、D   （顿号分隔的多选）
#   正确答案：A,B,C       （逗号分隔）
# 匹配后会将分隔符（、，,）清理掉，得到纯字母序列
_RE_ANSWER = re.compile(
    r'正确答案\s*[:：]\s*'
    r'([A-Ga-g]'            # 第一个字母（A-E）
    r'(?:[、，,\s]*[A-Ga-g])*)'  # 后续字母
    r'\s*$',
    re.IGNORECASE,
)

# 清理答案中的分隔符
_RE_ANSWER_CLEAN = re.compile(r'[、，,\s]+')

# 匹配选项分隔标记：A、 B、 C、 D、 或 A. B, 等
#   也支持 E、 F、 等扩展选项，防止有5+选项的情况
#   group(1) = 选项字母, group(2) = 分隔符（、或.或,）
_RE_OPTION_SPLIT = re.compile(r'([A-G])[、，,．.]')

# 用于识别"对/错"判断选项
_JUDGE_PAIRS = [
    ({"对", "正确", "是", "√", "T", "True", "true"}, {"错", "错误", "否", "×", "F", "False", "false"}),
]


# ─── 文本预处理 ────────────────────────────────────────────────

def _normalize_text(text: str) -> str:
    """将多行/多空白合并为单行干净文本"""
    if not text:
        return ""
    # 合并所有空白为单个空格
    text = re.sub(r'\s+', ' ', text.strip())
    # 去掉首尾空白
    return text.strip()


# ─── 单行解析 ──────────────────────────────────────────────────

def parse_single_line(raw_text: str) -> dict:
    """
    解析一行原始文本，提取题目、选项、答案。

    参数:
        raw_text: 原始文本（可能含换行、多余空白）

    返回:
        {
            "question": str,      # 纯题目文本
            "options": {          # 选项字典
                "A": "选项A内容",
                "B": "选项B内容",
                ...
            },
            "answer": str,        # 正确答案（如 "C" 或 "ABC"）
            "question_type": str, # 题型：单选 / 多选 / 判断 / 未知
        }
    """
    text = _normalize_text(raw_text)
    if not text:
        return _empty_result()

    # ── 步骤1：提取答案 ──
    answer = ""
    m = _RE_ANSWER.search(text)
    if m:
        answer_raw = m.group(0)  # 完整匹配串 "正确答案：A、B、C"
        # 清理分隔符和「正确答案」前缀，只保留字母
        answer = _RE_ANSWER_CLEAN.sub('', answer_raw.replace('正确答案', '')).replace('：', '').replace(':', '').strip().upper()
        # 从文本中移除「正确答案：X」
        text = _RE_ANSWER.sub('', text).rstrip()

    # ── 步骤2：定位选项分隔点 ──
    # 找到所有 "X、" 或 "X," 或 "X." 的位置
    splits = list(_RE_OPTION_SPLIT.finditer(text))

    if not splits:
        # 没有任何选项标记，整段就是题目
        return {
            "question": text.strip(),
            "options": {},
            "answer": answer,
            "question_type": "未知",
        }

    # ── 步骤3：提取题目（第一个选项标记之前的内容）──
    first_split_start = splits[0].start()
    question = text[:first_split_start].strip()
    # 清理题目末尾的括号空白标记
    question = re.sub(r'[（(]\s*[）)]\s*$', '', question).strip()

    # ── 步骤4：提取每个选项 ──
    options: dict[str, str] = {}
    for i, m in enumerate(splits):
        letter = m.group(1)
        if letter in options:
            continue  # 同字母只保留第一次出现

        start = m.end()  # 选项内容从分隔符之后开始
        if i + 1 < len(splits):
            end = splits[i + 1].start()  # 到下一个分隔符之前
        else:
            end = len(text)  # 最后一个选项到文本末尾

        opt_text = text[start:end].strip()
        # 清理选项末尾可能残留的标点
        opt_text = re.sub(r'[，,。\.\s]+$', '', opt_text)
        if opt_text:
            options[letter] = opt_text

    # ── 步骤5：推断题型 ──
    question_type = _infer_type(options, answer)

    return {
        "question": question,
        "options": options,
        "answer": answer,
        "question_type": question_type,
    }


def _infer_type(options: dict[str, str], answer: str) -> str:
    """根据选项数量和答案格式推断题型"""
    opt_count = len(options)

    # 判断：只有2个选项，且内容看起来像"对/错"
    if opt_count == 2:
        vals = set(options.values())
        for pair in _JUDGE_PAIRS:
            if any(vals <= p for p in [pair[0], pair[1]]):
                return "判断"
            # 检查是否一个在正集一个在负集
            pos = vals & pair[0]
            neg = vals & pair[1]
            if pos and neg:
                return "判断"

    # 多选：答案多于1个字母
    if len(answer) > 1:
        return "多选"

    # 4个选项 → 单选
    if opt_count >= 4:
        return "单选"

    # 有选项但不确定
    if opt_count > 0:
        return "单选"

    return "未知"


def _empty_result() -> dict:
    return {
        "question": "",
        "options": {},
        "answer": "",
        "question_type": "未知",
    }


# ─── xlsx 转换 ─────────────────────────────────────────────────

def convert_xlsx(source_path: str, output_path: str) -> tuple[int, int, list[str]]:
    """
    将单列格式的源 xlsx 转换为结构化 xlsx。

    参数:
        source_path: 源文件路径（每行一个单元格）
        output_path: 输出文件路径

    返回:
        (成功数, 跳过数, 警告列表)
    """
    src = Path(source_path)
    if not src.exists():
        raise FileNotFoundError(f"源文件不存在: {source_path}")

    wb = load_workbook(str(src), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    if not rows:
        raise ValueError("源文件为空")

    # 检测：第一行是表头还是数据？
    first_cell = str(rows[0][0]).strip() if rows[0] and rows[0][0] else ""
    # 如果第一行看起来像题目内容（包含选项标记），则无表头
    start_row = 0
    if first_cell and not _RE_OPTION_SPLIT.search(first_cell):
        # 可能有表头，跳过第一行
        if any(kw in first_cell for kw in ["题目", "问题", "题型", "序号", "编号"]):
            start_row = 1

    # 创建输出工作簿
    out_wb = Workbook()
    out_ws = out_wb.active
    out_ws.title = "题库"
    out_ws.append(["题型", "题目", "选项A", "选项B", "选项C", "选项D", "选项E", "选项F", "选项G", "答案"])

    success_count = 0
    skip_count = 0
    warnings: list[str] = []

    for row_idx, row in enumerate(rows[start_row:], start=1):
        if not row or not row[0]:
            skip_count += 1
            continue

        raw = str(row[0]).strip()
        if not raw or len(raw) < 5:
            skip_count += 1
            continue

        parsed = parse_single_line(raw)

        if not parsed["question"]:
            skip_count += 1
            warnings.append(f"第{row_idx}行：无法提取题目")
            continue

        if not parsed["answer"]:
            warnings.append(f"第{row_idx}行：未找到「正确答案」，已标记为'未知'")

        opt = parsed["options"]
        out_ws.append([
            parsed["question_type"],
            parsed["question"],
            opt.get("A", ""),
            opt.get("B", ""),
            opt.get("C", ""),
            opt.get("D", ""),
            opt.get("E", ""),
            opt.get("F", ""),
            opt.get("G", ""),
            parsed["answer"] or "未知",
        ])
        success_count += 1

    # 调整列宽
    out_ws.column_dimensions['A'].width = 8
    out_ws.column_dimensions['B'].width = 50
    out_ws.column_dimensions['C'].width = 25
    out_ws.column_dimensions['D'].width = 25
    out_ws.column_dimensions['E'].width = 25
    out_ws.column_dimensions['F'].width = 25
    out_ws.column_dimensions['G'].width = 8

    # 确保输出目录存在
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    out_wb.save(output_path)
    out_wb.close()

    return success_count, skip_count, warnings


# ─── 考试结果文本解析 ────────────────────────────────────────

def parse_exam_result(text: str) -> list[dict]:
    """
    解析考试结果文本，提取题目、选项、答案。

    输入格式（每道题）:
        {题号}
        {题目文本}
        {得分}分/{满分}分
        A、{选项A}
        B、{选项B}
        ...
        提交答案：{用户答案}
        正确答案：{正确答案}

    支持单选、多选（答案如 "A、B、C"）、判断。

    返回:
        [{"question": "...", "options": {...}, "answer": "C", "question_type": "单选"}, ...]
    """
    if not text or not text.strip():
        return []

    # 按题号行分块：题号是独占一行的纯数字
    blocks = re.split(r'\n(?=\d+\n)', text.strip())
    results: list[dict] = []

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        parsed = _parse_one_exam_block(block)
        if parsed and parsed.get("question") and parsed.get("answer"):
            # 过滤 section 标题行
            if not is_section_header(parsed["question"]):
                results.append(parsed)

    return results


def _parse_one_exam_block(block: str) -> dict | None:
    """解析单个题目的文本块"""
    lines = block.split('\n')

    # 第一行是题号
    if not lines or not lines[0].strip().isdigit():
        return None

    # 找到得分行（格式: X分/X分）
    score_idx = None
    for i, line in enumerate(lines[1:], 1):
        if re.match(r'\d+分/\d+分', line.strip()):
            score_idx = i
            break

    if score_idx is None:
        return None

    # 题目文本：题号行和得分行之间的所有行
    question_lines = lines[1:score_idx]
    question_text = '\n'.join(line.strip() for line in question_lines if line.strip()).strip()

    # 选项和答案：得分行之后
    options: dict[str, str] = {}
    answer = ""
    answer_raw = ""

    for line in lines[score_idx + 1:]:
        line = line.strip()
        if not line:
            continue

        # 正确答案行
        if line.startswith('正确答案：') or line.startswith('正确答案:'):
            answer_raw = line.split('：', 1)[-1].split(':', 1)[-1].strip()
            # 清洗分隔符: "A、B、C" → "ABC"
            answer = _RE_ANSWER_CLEAN.sub('', answer_raw).upper()
        # 提交答案行（忽略，只看正确答案）
        elif line.startswith('提交答案：') or line.startswith('提交答案:'):
            pass
        # 选项行
        else:
            m = _RE_OPTION_SPLIT.match(line)
            if m:
                letter = m.group(1).upper()
                # 内容从分隔符之后开始，到行尾
                # 先尝试用 split 方式
                opt_text = line[m.end():].strip()
                # 也兼容没有分隔符的情况（如 "A 选项内容"）
                if not opt_text and len(line) > 1:
                    opt_text = line[1:].strip().lstrip('、，,．.')
                if opt_text and letter not in options:
                    options[letter] = opt_text

    if not question_text or not answer:
        return None

    # 推断题型
    question_type = _infer_type(options, answer)

    return {
        "question": question_text,
        "options": options,
        "answer": answer,
        "question_type": question_type,
    }


# ─── 题库净化 ──────────────────────────────────────────────────

# 匹配 section 标题行（非真实题目）
_RE_SECTION_HEADER = re.compile(
    r'^[\s]*'
    r'(?:[一二三四五六七八九十\d]+[、，,.\s:：]*)?'  # 可选的数字前缀：一、1、
    r'(?:单[项]?选|多[项]?选|判断)'
    r'[题]*[\s]*$',
)

# 常见 section 关键词（整行只有这些的视为标题行）
_SECTION_KEYWORDS = {
    "单选题", "单项选择题",
    "多选题", "多项选择题", "不定项选择",
    "判断题",
}


def is_section_header(text: str) -> bool:
    """判断文本是否是一个 section 标题而非真实题目"""
    if not text or not text.strip():
        return True
    t = text.strip()
    # 纯 section 关键词
    if t in _SECTION_KEYWORDS:
        return True
    # 匹配 section 标题正则
    if _RE_SECTION_HEADER.match(t):
        return True
    return False


# ─── 预览功能 ──────────────────────────────────────────────────

def preview_parse(raw_text: str):
    """在终端预览解析结果，方便调试"""
    parsed = parse_single_line(raw_text)
    print(f"题型：{parsed['question_type']}")
    print(f"题目：{parsed['question']}")
    for k, v in parsed['options'].items():
        print(f"  {k}. {v}")
    print(f"答案：{parsed['answer']}")
