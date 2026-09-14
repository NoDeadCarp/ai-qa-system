"""把 11 道错题逐条打到线上 /api/match-web，核对返回的屏幕答案是否等于试卷的正确答案。"""
import io, json, sys, urllib.error, urllib.request
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
backend = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(backend))
from converter import parse_exam_result

URL = sys.argv[1] if len(sys.argv) > 1 else "https://aiqa.nuit-v6.stzze.cn"
text = (Path(__file__).resolve().parent / "exam.txt").read_text(encoding="utf-8")
# 试卷上每题的「正确答案」（字母对应屏幕上显示的选项标签）
KEY = {"调拨人员": "A", "出生日期": "C", "单笔大额现金收付": "A", "分期通借记卡": "D",
       "藏族": "B", "不相容岗位": "D", "大额现金定期存入": "B", "代销贵金属": "A",
       "外币现钞存入": "C", "假币上缴": "AC", "司法协助": "B"}

parsed = parse_exam_result(text)


def call(question, options):
    payload = json.dumps({"question": question, "screen_options": options},
                         ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(URL.rstrip("/") + "/api/match-web", data=payload,
                                 headers={"Content-Type": "application/json; charset=utf-8"},
                                 method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


print(f"目标服务: {URL}\n")
bad = []
for item in parsed:
    kw = next((k for k in KEY if k in item["question"]), None)
    if kw is None:
        continue
    want = KEY[kw]
    screen = item["options"]

    print("=" * 90)
    print(f"【{kw}】 期望屏幕答案 {want}")
    print(f"  题干: {item['question'][:70]}")
    for k, v in screen.items():
        print(f"    {k}. {v}")

    try:
        data = call(item["question"], screen)
    except (urllib.error.HTTPError, urllib.error.URLError, RuntimeError) as e:
        print(f"  [请求失败] {e}")
        bad.append((kw, "请求失败"))
        continue

    if data.get("success") != 1:
        print(f"  [未匹配] {data.get('message')}")
        bad.append((kw, "未匹配"))
        continue

    bank_ans = data.get("answer")
    remapped = data.get("remapped_answer")
    final = remapped or bank_ans
    sim = data.get("similarity")

    print(f"  相似度 {sim}%　题库答案 {bank_ans}　映射 {data.get('screen_options') or '(无)'}　"
          f"屏幕答案 {final}")

    ok = final == want
    if not ok:
        bad.append((kw, f"得到 {final}，应为 {want}"))
        print(f"  [NG] 得到 {final}，应为 {want}")
    else:
        print("  [OK]")

print("=" * 90)
if bad:
    print(f"\n有 {len(bad)} 道题结果不对:")
    for kw, why in bad:
        print(f"  - {kw}: {why}")
else:
    print("\n11 道全部正确")
