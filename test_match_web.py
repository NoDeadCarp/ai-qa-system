"""
/api/match-web 接口测试脚本

用法:
    python test_match_web.py                          # 测试线上服务
    python test_match_web.py --url http://localhost:8000
    python test_match_web.py --question "题目" --options "A、xxx" "B、yyy"

默认测试用例：中职卡业务题（正序 + 乱序各发一次，对比结果）
"""
import argparse
import io
import json
import sys
import urllib.error
import urllib.request

# 强制 UTF-8 输出，解决 Windows GBK 控制台乱码
if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

DEFAULT_URL = "https://aiqa.nuit-v6.stzze.cn"

# ─── 默认测试数据 ──────────────────────────────────────────────

QUESTION = "中职卡以下（）业务可全国建行任一网点办理。"

# 正序：屏幕上选项的顺序
ORDERED = {
    "A": "到期换卡",
    "B": "挂失销户",
    "C": "损坏换卡",
    "D": "挂失/解除挂失",
    "E": "到期换卡",
}

# 乱序：选项位置被打乱（内容不变，标签变了）
SHUFFLED = {
    "A": "损坏换卡",        # 原 C
    "B": "挂失/解除挂失",    # 原 D
    "C": "到期换卡",        # 原 A
    "D": "挂失销户",        # 原 B
    "E": "到期换卡",        # 原 E
}


# ─── 请求 ──────────────────────────────────────────────────────

def call_match_web(base_url: str, question: str, options: dict[str, str]) -> dict:
    """调用 /api/match-web，返回响应 JSON"""
    url = base_url.rstrip("/") + "/api/match-web"
    payload = json.dumps(
        {"question": question, "screen_options": options},
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {body}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"连接失败: {e.reason}") from None


# ─── 输出 ──────────────────────────────────────────────────────

def print_result(title: str, options: dict[str, str], data: dict,
                 raw: bool = False) -> None:
    if raw:
        print("=" * 62)
        print(f"【{title}】原始返回")
        print("-" * 62)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        print()
        return

    print("=" * 62)
    print(f"【{title}】")
    print("-" * 62)
    print("屏幕选项:")
    for k, v in options.items():
        print(f"  {k}. {v}")
    print("-" * 62)

    if data.get("success") != 1:
        print(f"❌ 匹配失败: {data.get('message', '未知错误')}")
        for i in (1, 2, 3):
            s = data.get(f"suggestion_{i}")
            if s:
                print(f"   候选{i}: {s}")
        print()
        return

    print(f"题型    : {data.get('question_type')}")
    print(f"匹配题目: {data.get('matched_question')}")
    print(f"相似度  : {data.get('similarity')}%")
    print()
    print("题库选项:")
    for k in "ABCDEFG":
        v = data.get(f"option_{k.lower()}")
        if v:
            mark = " ← 题库答案" if k in (data.get("answer") or "") else ""
            print(f"  {k}. {v}{mark}")
    print()
    print(f"题库答案  : {data.get('answer')}")

    remapped = data.get("remapped_answer")
    if remapped and remapped != data.get("answer"):
        print(f"屏幕答案  : {remapped}  🔀 (乱序已重映射)")
        print(f"映射关系  : {data.get('screen_options')}")
    else:
        print("屏幕答案  : 与题库答案一致（未发生重映射）")

    # 校验：重映射后指向的内容是否与题库选项内容一致
    bank_opts = {k: data.get(f"option_{k.lower()}") for k in "ABCDEFG"}
    final = remapped or data.get("answer") or ""
    bank_answer_text = bank_opts.get((data.get("answer") or "?")[:1], "")
    screen_text = options.get(final[:1], "") if final else ""
    if bank_answer_text and screen_text:
        ok = bank_answer_text.strip() == screen_text.strip()
        print()
        print(f"✅ 内容校验通过: 屏幕{final}「{screen_text}」== 题库{data.get('answer')}「{bank_answer_text}」"
              if ok else
              f"⚠️  内容不匹配: 屏幕{final}「{screen_text}」!= 题库{data.get('answer')}「{bank_answer_text}」")
    print()


# ─── 主流程 ────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="/api/match-web 接口测试")
    parser.add_argument("--url", default=DEFAULT_URL, help=f"服务地址 (默认: {DEFAULT_URL})")
    parser.add_argument("--question", help="自定义题目文本")
    parser.add_argument("--options", nargs="+", help='自定义选项，如 "A、xxx" "B、yyy"')
    parser.add_argument("--raw", action="store_true", help="只输出原始 JSON 返回")
    args = parser.parse_args()

    # 自定义题目/选项
    if args.question:
        question = args.question
        filtered = {"A": "到期换卡", "B": "挂失销户", "C": "损坏换卡",
                    "D": "挂失/解除挂失", "E": "到期换卡"}
        if args.options:
            filtered = {}
            for item in args.options:
                for sep in "、.．,，":
                    if sep in item:
                        label, _, content = item.partition(sep)
                        filtered[label.strip().upper()] = content.strip()
                        break
        print(f"目标服务: {args.url}")
        data = call_match_web(args.url, question, filtered)
        print_result("自定义用例", filtered, data)
        return

    print(f"目标服务: {args.url}")
    print(f"题目    : {QUESTION}")
    print()

    cases = [("正序", ORDERED), ("乱序", SHUFFLED)]
    failed = 0

    for title, options in cases:
        try:
            data = call_match_web(args.url, QUESTION, options)
            print_result(title, options, data, raw=args.raw)
        except RuntimeError as e:
            print("=" * 62)
            print(f"【{title}】")
            print(f"❌ {e}")
            print()
            failed += 1

    if failed:
        print(f"完成，{failed} 个用例请求失败")
        sys.exit(1)


if __name__ == "__main__":
    main()
