import io, sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
backend = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend))
from converter import parse_exam_result

text = (Path(__file__).resolve().parent / "exam.txt").read_text(encoding="utf-8")
results = parse_exam_result(text)

# 题库里的题目文本 + 期望正确答案（用户提供的"正确答案：X"）
expected = [
    ("调拨人员", "A", "单选"), ("出生日期", "C", "单选"), ("单笔大额现金收付", "A", "单选"),
    ("分期通借记卡", "D", "单选"), ("藏族", "B", "单选"), ("不相容岗位", "D", "单选"),
    ("大额现金定期存入", "B", "单选"), ("代销贵金属", "A", "单选"), ("外币现钞存入", "C", "单选"),
    ("假币上缴", "AC", "多选"), ("司法协助", "B", "判断"),
]

problems = []
print("=" * 96)
for kw, exp_ans, exp_type in expected:
    hit = next((r for r in results if kw in r["question"]), None)
    if hit is None:
        print(f"[缺] {kw}")
        problems.append(f"{kw} 未解析")
        continue

    ans = hit["answer"]
    qtype = hit["question_type"]
    opts = hit["options"]

    # 1. 答案字母必须都能在选项里找到
    missing = [ch for ch in ans if ch not in opts]
    # 2. 答案字母必须有序（多选题顺序）
    unordered = list(ans) != sorted(ans)
    # 3. 选项标签必须连续从 A 开始
    labels = sorted(opts)
    expect_labels = [chr(ord("A") + i) for i in range(len(labels))]
    gap = labels != ["A", "B", "C", "D", "E", "F", "G"][:len(labels)]

    flags = []
    if ans != exp_ans:
        flags.append(f"答案={ans!r} 应为 {exp_ans!r}")
    if qtype != exp_type:
        flags.append(f"题型={qtype} 应为 {exp_type}")
    if missing:
        flags.append(f"答案字母 {missing} 不在选项中")
    if unordered:
        flags.append(f"多选答案未排序 {ans}")
    if gap:
        flags.append(f"选项标签不连续 {labels}")

    if flags:
        problems.append(f"{kw}: " + "; ".join(flags))
        mark = "[NG]"
    else:
        mark = "[OK]"

    print(f"{mark} {kw:<12} [{qtype}] 答案={ans:<3} "
          f"选项={ {k: (v[:14] + '…' if len(v) > 14 else v) for k, v in opts.items()} }")
    for ch in ans:
        print(f"         └ {ch}. {opts.get(ch, '<<缺失>>')}")

print("=" * 96)
if problems:
    print("发现问题:")
    for p in problems:
        print(f"  - {p}")
else:
    print("11 道题全部解析正确，无脏数据")

print(f"\n解析总数 = {len(results)}（应为 11）")
