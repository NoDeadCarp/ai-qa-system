"""
模糊匹配引擎

基于 rapidfuzz 的两阶段匹配策略：
  1. 粗筛：token_sort_ratio 快速过滤明显不相关的题目
  2. 精排：partial_ratio 对候选集精确打分

对 OCR 常见错误有良好容错性：字序错乱、漏字、多字、形近错字
"""
import re

from rapidfuzz import fuzz

from models import QuestionItem, MatchResult, MatchFail


# ─── 文本预处理 ────────────────────────────────────────────────

def _preprocess(text: str) -> str:
    """
    文本标准化处理：
    - 全角转半角
    - 去除多余空白
    - 统一为小写（英文部分）
    - 去除标点符号差异
    """
    # 全角转半角
    result = []
    for ch in text:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:  # 全角标点/字母
            result.append(chr(code - 0xFEE0))
        elif code == 0x3000:  # 全角空格
            result.append(' ')
        elif code == 0x2018 or code == 0x2019:  # 中文单引号
            result.append("'")
        elif code == 0x201C or code == 0x201D:  # 中文双引号
            result.append('"')
        else:
            result.append(ch)

    text = ''.join(result)
    # 去除多余空白
    text = re.sub(r'\s+', ' ', text).strip()
    return text


# ─── 匹配参数 ──────────────────────────────────────────────────

# 粗筛阈值：token_sort_ratio 低于此值的直接排除
COARSE_THRESHOLD = 50.0
# 最终匹配阈值：低于此值认为没有匹配
MATCH_THRESHOLD = 70.0
# 最多返回的候选建议数
MAX_SUGGESTIONS = 3


# ─── 核心匹配函数 ──────────────────────────────────────────────

def match_question(
    input_text: str,
    question_bank: list[QuestionItem],
    match_threshold: float = MATCH_THRESHOLD,
) -> MatchResult | MatchFail:
    """
    在题库中查找与输入文本最匹配的题目。

    参数:
        input_text: 用户输入的OCR问题文本
        question_bank: 已加载的题库列表

    返回:
        MatchResult（匹配成功）或 MatchFail（匹配失败）
    """
    if not question_bank:
        return MatchFail(message="题库为空，请先导入题目",
                         suggestion_1="", suggestion_2="", suggestion_3="")

    processed_input = _preprocess(input_text)
    if not processed_input:
        return MatchFail(message="请输入有效的问题文本",
                         suggestion_1="", suggestion_2="", suggestion_3="")

    # ── 阶段1：粗筛（partial_ratio 对中文 OCR 更友好）──
    #   token_sort_ratio 默认按空格分词，中文无空格则整句为一个 token，
    #   标点/空白微小差异会被放大。partial_ratio 找最佳子串对齐，不受此影响。
    candidates: list[tuple[QuestionItem, float]] = []
    for item in question_bank:
        processed_q = _preprocess(item.question)
        score = fuzz.partial_ratio(processed_input, processed_q)
        if score >= COARSE_THRESHOLD:
            candidates.append((item, score))

    if not candidates:
        # 没有任何题目通过粗筛，返回 partial_ratio 最高的几个作为建议
        all_scored = sorted(
            [(item, fuzz.partial_ratio(processed_input, _preprocess(item.question)))
             for item in question_bank],
            key=lambda x: x[1],
            reverse=True,
        )
        raw_suggestions = [
            f"[{s[0].question_type}] {s[0].question[:50]}..."
            if len(s[0].question) > 50 else f"[{s[0].question_type}] {s[0].question}"
            for s in all_scored[:MAX_SUGGESTIONS]
        ]
        return MatchFail(
            message="未找到匹配的题目，请检查输入文本是否完整",
            suggestion_1=raw_suggestions[0] if len(raw_suggestions) > 0 else "",
            suggestion_2=raw_suggestions[1] if len(raw_suggestions) > 1 else "",
            suggestion_3=raw_suggestions[2] if len(raw_suggestions) > 2 else "",
        )

    # ── 阶段2：精排（加权综合三种算法）──
    #   partial_ratio: 最佳子串对齐 → OCR 有额外噪声时优势大
    #   ratio:          标准编辑距离 → 整体相似度基准
    #   token_sort_ratio: 词序无关比较 → 辅助（中文分词效果有限）
    scored: list[tuple[QuestionItem, float]] = []
    for item, _ in candidates:
        processed_q = _preprocess(item.question)
        partial = fuzz.partial_ratio(processed_input, processed_q)
        ratio = fuzz.ratio(processed_input, processed_q)
        token = fuzz.token_sort_ratio(processed_input, processed_q)
        weighted = partial * 0.5 + ratio * 0.3 + token * 0.2
        scored.append((item, round(weighted, 1)))

    # 按分数降序排列
    scored.sort(key=lambda x: x[1], reverse=True)
    best_item, best_score = scored[0]

    if best_score < match_threshold:
        raw_suggestions = [
            f"[{s.question_type}] {s.question[:50]}..."
            if len(s.question) > 50 else f"[{s.question_type}] {s.question}"
            for s, _ in scored[:MAX_SUGGESTIONS]
        ]
        return MatchFail(
            message=f"最相似题目仅 {best_score:.0f}% 匹配，低于阈值 {match_threshold:.0f}%",
            suggestion_1=raw_suggestions[0] if len(raw_suggestions) > 0 else "",
            suggestion_2=raw_suggestions[1] if len(raw_suggestions) > 1 else "",
            suggestion_3=raw_suggestions[2] if len(raw_suggestions) > 2 else "",
        )

    return MatchResult(
        matched_question=best_item.question,
        question_type=best_item.question_type,
        option_a=best_item.option_a,
        option_b=best_item.option_b,
        option_c=best_item.option_c,
        option_d=best_item.option_d,
        option_e=best_item.option_e,
        option_f=best_item.option_f,
        option_g=best_item.option_g,
        answer=best_item.answer,
        similarity=best_score,
    )


# ─── 选项乱序重映射 ──────────────────────────────────────────

def remap_answer(
    bank_options: dict[str, str],   # 题库选项 {"A": "直接办理...", "B": "将全部现金..."}
    screen_options: dict[str, str], # 屏幕选项 {"A": "对取款冲正...", "B": "将全部现金...", ...}
    bank_answer: str,               # 题库答案 如 "C"
) -> tuple[str, str]:
    """
    将题库答案标签映射为屏幕上乱序后的标签。

    屏幕上的选项顺序可能和题库不一样：
      题库 A=内容1 B=内容2 C=内容3 D=内容4  答案=C
      屏幕 A=内容3 B=内容1 C=内容2 D=内容4  （乱序了）
              → 应返回 A（因为内容3在屏幕上标为A）

    用模糊匹配找出每个题库选项在屏幕上对应哪个标签，
    然后把题库答案字母映射过去。

    返回:
        (remapped_answer, mapping_description)
        如 ("A", "A→C,B→D,C→A,D→B")
        如果映射失败，返回 (bank_answer, "")
    """
    if not bank_options or not screen_options or not bank_answer:
        return bank_answer, ""

    # 为每个题库选项找到屏幕上最匹配的标签
    mapping: dict[str, str] = {}  # bank_label → screen_label

    for bank_label, bank_text in bank_options.items():
        if not bank_text:
            continue
        processed_bank = _preprocess(bank_text)

        # ── ① 恒等映射优先 ──
        #   题库 X 与屏幕 X 文本匹配时直接 X→X，不再全局择优。
        #   避免选项文本重复（如 A 和 E 都是"到期换卡"）时，
        #   原本顺序未变的选项被错误地映射到另一个同内容的标签上。
        same_text = screen_options.get(bank_label, "")
        if same_text and fuzz.ratio(processed_bank, _preprocess(same_text)) >= 60:
            mapping[bank_label] = bank_label
            continue

        # ── ② 同名标签对不上，走全局择优 ──
        best_label = ""
        best_score = 0.0
        for screen_label, screen_text in screen_options.items():
            if not screen_text:
                continue
            processed_screen = _preprocess(screen_text)
            score = fuzz.ratio(processed_bank, processed_screen)
            if score > best_score:
                best_score = score
                best_label = screen_label

        # 阈值 60%：低于此值认为匹配不可靠，放弃
        if best_score >= 60:
            mapping[bank_label] = best_label

    if not mapping:
        return bank_answer, ""

    # 将题库答案中的每个字母映射到屏幕标签
    remapped = "".join(mapping.get(ch, ch) for ch in bank_answer.upper())

    # 生成映射描述（方便日志查看）
    map_desc = ",".join(f"{k}→{v}" for k, v in sorted(mapping.items()))

    return remapped, map_desc
