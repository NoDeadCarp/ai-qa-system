"""
OCR 文本清洗模块

功能：从 OCR 截屏识别结果中精准提取题目文本，去掉：
  - 题号（如 "1.", "第1题", "1、计算机..."）
  - UI 元素（如 "上一题", "下一题", "交卷", "考核中"）
  - 选项内容（A、... B、... C、... D、...）
  - 多余的换行和空白

处理后输出干净的问题文本，再送入匹配引擎。
"""
import re


# ─── 噪声词列表 ─────────────────────────────────────────────────

# UI 按钮/标签（考试页面常见）
_UI_NOISE = [
    "上一题", "下一题", "交卷", "提交", "提交试卷",
    "考核中", "考试中", "答题卡", "标记", "收藏",
    "剩余时间", "倒计时", "开始考试", "结束考试",
    "返回", "退出", "确认交卷", "取消",
    "本卷共", "道题", "总分", "得分",
    "单选题", "多选题", "判断题", "不定项选择",
    "请选择", "请作答", "必答题",
]

# ─── 正则模式 ──────────────────────────────────────────────────

# 题号前缀：匹配 "1.", "1、", "1) " "(1)" "第1题" "1．" 等
_RE_QUESTION_NUMBER = re.compile(
    r'(?:^|\s)'                         # 开头或空白后
    r'(?:第\s*\d+\s*题[：:，,。.\s]*)?'   # "第1题"
    r'\d+[\)）\.、．,，\s]{1,2}'          # "1." "1、" "1) " "(1)"
    r'(?:[\[【]\s*\d+\s*[\]】]\s*)?',     # "[1]" "【1】"
)

# 选项起始标记：用于分割题目和选项
# 匹配：空白后的 [A-G]，后面跟 分隔符/空白/中文字符
_RE_OPTION_START = re.compile(
    r'(?:^|\s)'            # 行首或空白
    r'([A-G])'              # 选项字母
    r'(?=[\)）\.、．,，\s]|[^\x00-\x7f]|\s|$)'  # 后面跟分隔符或中文
)

# 时间/倒计时
_RE_COUNTDOWN = re.compile(r'(?:剩余时间|倒计时|剩余|计时)\s*[：:\s]?\s*\d{2}:\d{2}(:\d{2})?')

# 题干结束标记（用于定位题目末尾）
_QUESTION_END_MARKERS = [
    r'[（(]\s*[）)]',           # （ ）
    r'[（(][^）)]*[）)]',        # （xxx）
    r'[\[【][^\]】]*[\]】]',     # 【xxx】
]


# ─── 核心清洗函数 ──────────────────────────────────────────────

def clean_ocr_text(raw_text: str) -> str:
    """
    从 OCR 原始文本中提取干净的题目文本。

    处理流程：
      1. 分词逐行，过滤 UI 噪声行
      2. 从选项标记处截断，保留纯题目部分
      3. 去除题号前缀、噪声词、倒计时
      4. 清理残留

    返回：干净的题目文本
    """
    if not raw_text or not raw_text.strip():
        return ""

    # ── 网页精准提取：直接分离题目和选项 ──
    if '<<OPTIONS>>' in raw_text:
        return raw_text.split('<<OPTIONS>>', 1)[0].strip()

    # ── 第一步：逐行过滤噪声，然后合并 ──
    lines = raw_text.split('\n')
    clean_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # 过滤明显的 UI 噪声行
        if _is_noise_line(stripped):
            continue
        clean_lines.append(stripped)

    text = ' '.join(clean_lines)

    # ── 第二步：从选项标记处截断，保留纯题目 ──
    text = _truncate_at_options(text)

    # ── 第三步：去除题号前缀 ──
    text = _RE_QUESTION_NUMBER.sub('', text).strip()

    # ── 第四步：去除 UI 噪声词 ──
    for noise in _UI_NOISE:
        text = text.replace(noise, '')

    # ── 第五步：去除倒计时 ──
    text = _RE_COUNTDOWN.sub('', text)

    # ── 第六步：清理残留 ──
    # 去掉开头的纯数字加标点（如 "1" "01" "8、"）
    text = re.sub(r'^[\s\d]+[\)）\.、．,，\s]*', '', text)
    # 去掉时间戳（如 "00:53:19"）
    text = re.sub(r'\d{2}:\d{2}:\d{2}', '', text)
    text = re.sub(r'\d{2}:\d{2}', '', text)
    # 去掉残留乱码字符
    text = re.sub(r'[À-ÿ\x80-\xff]+', '', text)
    # 去掉残留的 ~
    text = text.replace('~', '')
    # 去掉页码 "12/30" "确定 10/30" 等
    text = re.sub(r'\d+/\d+', '', text)
    text = re.sub(r'\b确定\b', '', text)
    # 合并多余空格
    text = re.sub(r'\s{2,}', ' ', text)
    # 去掉首尾标点/空格
    text = text.strip('，,。\.、：:；;（(）) \t')

    return text


def _is_noise_line(line: str) -> bool:
    """判断一行是否为 UI 噪声（不是题目或选项内容）"""
    # 纯时间/比例/数字
    if re.match(r'^\s*\d{1,2}:\d{2}(:\d{2})?\s*$', line):
        return True
    # 计时/倒计时
    if re.match(r'^\s*计时\s*\d', line) or re.match(r'^\s*倒计时', line):
        return True
    # 纯数字 + 可能符号（如 "95)" "8/30" "8、）
    if re.match(r'^\s*\d+[\)）\/\.、]?\d*\s*$', line):
        return True
    # UI 关键词行
    if line.strip() in ['•', '©', '<', '>', '•.l', '单选', '多选', '判断',
                         '单选题', '多选题', '判断题', '不定项选择']:
        return True
    # 特殊字符开头
    if re.match(r'^\s*[•©<>]\s*', line):
        return True
    # URL/域名
    if re.search(r'm\.\w+\.(?:com|cn)|http', line, re.IGNORECASE):
        return True
    # 只有字母数字符号的短行（如 "m.u.ccb.com"）
    if re.match(r'^\s*[a-zA-Z0-9\.\-_@]+\s*$', line) and len(line.strip()) < 30:
        return True
    # 以 ".." 结尾的短行（UI 标题残留）
    if re.search(r'\.\.\s*$', line) and len(line.strip()) < 40:
        return True
    # 纯单字母（如 OCR 分离出来的 B, C, D 标签）
    if re.match(r'^\s*[A-Da-d]\s*$', line):
        return True
    # 含乱码字符的短行（如 "3À" "iTHy"）
    if re.search(r'[À-ÿ\x80-\xff]', line) and len(line.strip()) < 20:
        return True
    # 随机英文字母短行（如 "iTHy"）
    if re.match(r'^\s*[a-zA-Z]{2,6}\s*$', line):
        return True
    # UI 噪声列表中的词（完整匹配）
    if line.strip() in _UI_NOISE:
        return True
    return False


def _truncate_at_options(text: str) -> str:
    """
    定位「选项起始位置」，截取之前的纯题目文本。
    找到第一个 A-D 选项标记，截断。
    """
    # 直接找第一个 A/B/C/D 选项标记
    m = _RE_OPTION_START.search(text)
    if m:
        return text[:m.start()].strip()
    return text


# ─── 批量测试工具 ──────────────────────────────────────────────

if __name__ == "__main__":
    # 模拟各种 OCR 场景
    test_cases = [
        # 标准场景
        "1. 如果客户要求存款5000元，客服经理（高柜）误操作成取款5000元，正确的操作是（ ）。A、直接办理一笔10000元存款即可B、将全部现金交客户，再带客户到自助设备办理存款10000元。C、对取款业务进行冲正，再办理存款5000元D、将全部现金交客户，并让客户到其他柜台办理存款10000元",
        # 带UI噪声
        "考核中 上一题 下一题 3、我们要检查凭证影像质量。扫描的影像不能（ ）等。A、歪斜B、倒置C、有黑边D、有折痕 交卷",
        # 换行断裂
        "12. 商业银行贷款五级分类中，\n次级、可疑、损失\n三类合称为（ ）。\nA、正常贷款\nB、关注贷款\nC、不良贷款\nD、逾期贷款",
        # 带倒计时
        "剩余时间: 29:59 5. 以下哪项不是面向对象的基本特征（ ）A、封装B、继承C、多态D、递归 上一题 下一题 交卷",
        # 数字题号
        "01、Python用于定义函数的关键字是（ ） A、def B、function C、define D、lambda",
    ]

    for i, raw in enumerate(test_cases, 1):
        cleaned = clean_ocr_text(raw)
        print(f"[测试 {i}]")
        print(f"  原始: {raw[:70]}...")
        print(f"  清洗: {cleaned}")
        print()


# ─── 选项提取（用于乱序匹配）──────────────────────────────────

# 噪声行模式（这些不是选项内容）
_RE_NOISE_LINE = re.compile(
    r'^\s*('
    r'[0-9/:]+'                # 时间 "17:30" "01:06:50"
    r'|计时\s*\d'              # "计时 01:06:50"
    r'|©|•|标记|交卷|上一题|下一题|<|>|~'
    r'|m\.|\.com|\.cn|http'
    r'|^\d+[/）\)、]\d+'       # "8/30"
    r'|^\d+[A-ZÀ-ÿ]'           # 乱码 "3À" "1Á" 等
    r')\s*$',
    re.IGNORECASE,
)

# 严格模式：A、xxx  A.xxx  A)xxx  A．xxx
_RE_OPTION_STRICT = re.compile(
    r'([A-G])[\)）\.、．,，\s]{1,2}'
    r'(.*?)'
    r'(?=\s*[A-G][\)）\.、．,，\s]{1,2}|'
    r'\s*正确答案|'
    r'\s*$)',
)

# 宽松模式：匹配行首的选项标签（可能无分隔符）
_RE_OPTION_LINE = re.compile(
    r'^\s*([A-G])\s*[\)）\.、．,，\s]?\s*(.*)$',
)


def extract_options(raw_text: str) -> dict[str, str]:
    """
    从 OCR 原始文本中提取选项内容（保留乱序标签）。

    支持：
      - 网页 JS 精准格式：<<OPTIONS>> 标记
      - 标准格式：A、内容1  B、内容2  C、内容3  D、内容4
      - 无分隔符/换行等 OCR 格式
    """
    if not raw_text:
        return {}

    # ── 网页精准提取格式 ──
    if '<<OPTIONS>>' in raw_text:
        parts = raw_text.split('<<OPTIONS>>', 1)
        lines = parts[1].strip().split('\n') if len(parts) > 1 else []
        options: dict[str, str] = {}
        for line in lines:
            line = line.strip()
            if not line:
                continue
            m = re.match(r'^([A-G])[、．.,，\s]+(.+)$', line)
            if m:
                options[m.group(1)] = m.group(2).strip()
        if options:
            return options

    # ── 策略1：标准正则提取（处理同一行内 A、B、C、D 的情况）──
    merged = re.sub(r'\s+', ' ', raw_text.strip())

    # 截掉干扰
    for cut_marker in ['正确答案', '• 标记', '交卷', '计时 ']:
        pos = merged.find(cut_marker)
        if pos >= 0:
            merged = merged[:pos]

    matches = _RE_OPTION_STRICT.findall(merged)
    if len(matches) >= 2:
        options: dict[str, str] = {}
        for letter, content in matches:
            if letter not in options:
                cleaned = _clean_option_text(content)
                if cleaned:
                    options[letter] = cleaned
        if len(options) >= 2:
            return options

    # ── 策略2：逐行扫描（处理选项跨行或标签无分隔符的情况）──
    lines = raw_text.split('\n')
    raw_options: dict[str, list[str]] = {}  # label → content lines
    ordered_labels: list[str] = []  # 保持顺序
    current_label: str = ""
    current_content: list[str] = []
    pre_label_content: list[str] = []  # 第一个标签出现前的内容（OCR丢掉A标签时用）

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # 跳过噪声行
        if _RE_NOISE_LINE.match(stripped):
            continue

        # 检查是否是选项标签行
        label_match = _RE_OPTION_LINE.match(stripped)
        if label_match:
            label = label_match.group(1)
            content = label_match.group(2).strip()

            # 保存上一个选项
            if current_label and current_label not in raw_options:
                raw_options[current_label] = current_content
                ordered_labels.append(current_label)

            # 开始新选项
            if label not in raw_options:
                current_label = label
                current_content = [content] if content else []
            else:
                current_label = ""
                current_content = []
        else:
            # 续行：属于当前选项的内容
            if current_label:
                current_content.append(stripped)
            elif not ordered_labels:
                # 还没看到任何标签，积累（可能是OCR丢了A标签）
                pre_label_content.append(stripped)

    # 保存最后一个选项
    if current_label and current_label not in raw_options:
        raw_options[current_label] = current_content
        ordered_labels.append(current_label)

    # 如果A标签没出现但之前有孤儿内容，取最后一行作为A
    if 'A' not in raw_options and pre_label_content:
        raw_options['A'] = [pre_label_content[-1]]
        ordered_labels.insert(0, 'A')

    # ── 补全缺失标签 & 孤儿内容分配 ──
    # 根据实际出现的最大标签决定标签范围（A-D 或 A-E）
    seen_labels = [l for l in ordered_labels if l in raw_options]
    max_label = 'D'
    for l in ['G', 'F', 'E', 'D', 'C', 'B', 'A']:
        if any(label == l for label in seen_labels):
            max_label = l
            break
    all_labels = []
    for l in ['A', 'B', 'C', 'D', 'E', 'F', 'G']:
        all_labels.append(l)
        if l == max_label:
            break

    # 补全缺失标签
    for label in all_labels:
        if label not in raw_options:
            raw_options[label] = []

    # 只对空标签 + 超行标签做重新分配，已正确的单行标签不动
    empty_labels = [l for l in all_labels if not raw_options.get(l)]
    overflow_labels = [l for l in all_labels if len(raw_options.get(l, [])) > 1]

    if empty_labels and overflow_labels:
        # 收集超行标签的多余行
        pool: list[str] = []
        for label in overflow_labels:
            # 保留第一行，多余的放入池
            pool.extend(raw_options[label][1:])
            raw_options[label] = raw_options[label][:1]
        # 分配给空标签
        for j, label in enumerate(empty_labels):
            if j < len(pool):
                raw_options[label] = [pool[j]]

    # 合并为字符串
    options: dict[str, str] = {}
    for label in all_labels:
        lines_list = raw_options.get(label, [])
        if lines_list:
            options[label] = _clean_option_text(' '.join(lines_list))

    if len(options) >= 2:
        return options

    return {}


def _clean_option_text(text: str) -> str:
    """清理选项文本中的噪声"""
    if not text:
        return ""
    # 去掉常见的 UI 噪声
    for noise in ['• 标记', '交卷', '上一题', '下一题', '©', '•', '<', '>', '~', '标记', '确定']:
        text = text.replace(noise, '')
    # 去掉页码
    text = re.sub(r'\d+/\d+', '', text)
    # 去掉首尾标点/空白
    text = re.sub(r'\s+', ' ', text).strip('，,。\.、：:；; \t')
    return text

