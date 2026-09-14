import io, sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

backend = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend))
from converter import parse_exam_result, is_section_header

text = (Path(__file__).resolve().parent / "exam.txt").read_text(encoding="utf-8")

print("=== 章节标题识别 ===")
for line in ["二、多选题", "三、判断题", "单选题", "一、单选题", "四、简答题", "多选题"]:
    print(f"  {line!r:14} -> {is_section_header(line)}")

results = parse_exam_result(text)
print(f"\n=== 解析到 {len(results)} 道题 ===")

keys = [(2, "调拨人员", "A"), (5, "出生日期", "C"), (8, "单笔大额现金收付", "A"),
        (9, "分期通借记卡", "D"), (22, "藏族", "B"), (24, "不相容岗位", "D"),
        (30, "大额现金定期存入", "B"), (32, "代销贵金属", "A"),
        (35, "外币现钞存入", "C"), (43, "假币上缴", "AC"), (74, "司法协助", "B")]

print("\n=== 逐题核对 ===")
bad = []
matched = set()
for num, kw, exp in keys:
    hit = None
    for r in results:
        if kw in r.get("question", ""):
            hit = r
            break
    if not hit:
        print(f"[X] 第{num}题({kw}) 未解析出来")
        bad.append(num)
        continue
    matched.add(id(hit))
    got = (hit.get("answer") or "").strip()
    opts = {k.upper(): hit.get("option_" + k) for k in "abcdefg" if hit.get("option_" + k)}
    if got == exp:
        print(f"[OK] 第{num:>2}题 答案={got:<3} 题型={hit.get('question_type'):<4} 选项={list(opts)}")
    else:
        print(f"[NG] 第{num:>2}题 答案={got!r} 应为 {exp!r}  题型={hit.get('question_type')}")
        print(f"       题干: {hit.get('question')[:90]}")
        print(f"       选项: {opts}")
        bad.append(num)

print("\n=== 未被核对命中的解析结果（可能是脏数据） ===")
for r in results:
    if id(r) not in matched:
        print(f"  [{r.get('question_type')}] 答案={r.get('answer')!r} 题干={r.get('question','')[:70]!r}")

print()
print("全部通过" if not bad else f"有问题的题号: {bad}")
