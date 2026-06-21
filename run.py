"""
一键启动脚本

用法:
    python run.py                    # 默认启动
    python run.py --port 8080        # 指定端口
    python run.py --reload           # 开发模式（热重载）
    python run.py --init             # 生成示例题库
    python run.py --convert <文件>   # 转换单列xlsx为结构化题库

示例题库用于快速体验系统，包含单选、多选、判断题。
"""
import argparse
import io
import sys
from pathlib import Path

# 强制 UTF-8 输出，解决 Windows GBK 编码问题
if sys.stdout.encoding != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
if sys.stderr.encoding != "utf-8":
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

PROJECT_DIR = Path(__file__).resolve().parent
DATA_DIR = PROJECT_DIR / "data"
BANK_FILE = DATA_DIR / "question_bank.xlsx"


def create_sample_bank():
    """生成示例题库 xlsx"""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "题库"

    headers = ["题型", "题目", "选项A", "选项B", "选项C", "选项D", "答案"]
    ws.append(headers)

    questions = [
        ["单选", "Python中用于定义函数的关键字是？", "def", "function", "define", "lambda", "A"],
        ["单选", "以下哪种数据结构是先进后出的？", "队列", "栈", "链表", "数组", "B"],
        ["单选", "HTTP协议默认端口号是？", "21", "22", "80", "443", "C"],
        ["单选", "在关系型数据库中，用于查询数据的关键字是？", "INSERT", "UPDATE", "DELETE", "SELECT", "D"],
        ["单选", "人工智能的三要素不包括以下哪项？", "数据", "算法", "算力", "带宽", "D"],
        ["单选", "Linux系统中，查看当前目录路径的命令是？", "ls", "pwd", "cd", "dir", "B"],
        ["单选", "以下哪项不是面向对象编程的基本特征？", "封装", "继承", "多态", "递归", "D"],
        ["单选", "Git中用于提交代码到本地仓库的命令是？", "git push", "git commit", "git add", "git merge", "B"],
        ["多选", "以下哪些是Python的不可变数据类型？", "整数(int)", "字符串(str)", "列表(list)", "元组(tuple)", "ABD"],
        ["多选", "TCP协议的特点包括？", "面向连接", "可靠传输", "无连接", "流量控制", "ABD"],
        ["判断", "Python是一门编译型语言。", "对", "错", "", "", "错"],
        ["判断", "HTTPS比HTTP更安全，因为它使用了加密传输。", "对", "错", "", "", "对"],
        ["判断", "数据库中的主键可以包含空值(NULL)。", "对", "错", "", "", "错"],
    ]

    for q in questions:
        ws.append(q)

    # 调整列宽
    ws.column_dimensions['A'].width = 8
    ws.column_dimensions['B'].width = 45
    ws.column_dimensions['C'].width = 20
    ws.column_dimensions['D'].width = 20
    ws.column_dimensions['E'].width = 20
    ws.column_dimensions['F'].width = 20
    ws.column_dimensions['G'].width = 8

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    wb.save(str(BANK_FILE))
    print(f"[OK] 示例题库已生成: {BANK_FILE}")
    print(f"      共 {len(questions)} 道题（单选/多选/判断）")


def do_convert(source_path: str):
    """转换单列xlsx为结构化题库"""
    backend_dir = PROJECT_DIR / "backend"
    sys.path.insert(0, str(backend_dir))
    from converter import convert_xlsx

    # 优先输出到 converted_bank.xlsx（避免 question_bank.xlsx 被锁）
    converted_path = DATA_DIR / "converted_bank.xlsx"
    print(f"[转换] 源文件: {source_path}")
    print(f"[转换] 输出到: {converted_path}")
    print()

    try:
        ok, skip, warnings = convert_xlsx(source_path, str(converted_path))
    except FileNotFoundError as e:
        print(f"[ERROR] {e}")
        return
    except Exception as e:
        print(f"[ERROR] 转换失败: {e}")
        return

    print(f"[OK] 转换完成: 成功 {ok} 道, 跳过 {skip} 行")
    if warnings:
        print(f"[WARN] {len(warnings)} 条提醒:")
        for w in warnings:
            print(f"  - {w}")
    print()
    print(f"[提示] 题库已保存到: {converted_path}")
    print(f"[提示] 服务会自动加载该文件，执行 python run.py 启动服务")


def main():
    parser = argparse.ArgumentParser(description="AI智能题库匹配系统")
    parser.add_argument("--port", type=int, default=8000, help="服务端口 (默认: 8000)")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="绑定地址 (默认: 0.0.0.0)")
    parser.add_argument("--reload", action="store_true", help="开发模式热重载")
    parser.add_argument("--init", action="store_true", help="生成示例题库后退出")
    parser.add_argument("--convert", type=str, metavar="FILE",
                        help="转换单列格式的xlsx为结构化题库，输出到 data/question_bank.xlsx")

    args = parser.parse_args()

    # 处理 --init
    if args.init:
        create_sample_bank()
        return

    # 处理 --convert
    if args.convert:
        do_convert(args.convert)
        return

    # 检查题库文件
    if not BANK_FILE.exists():
        print("[WARN] 题库文件不存在，正在生成示例题库...")
        create_sample_bank()

    # 切换到 backend 目录启动 uvicorn
    backend_dir = PROJECT_DIR / "backend"
    sys.path.insert(0, str(backend_dir))

    import uvicorn

    print(f"""
╔══════════════════════════════════════════╗
║   🤖 AI 智能题库匹配系统                  ║
║   服务地址: http://{args.host}:{args.port}          ║
║   API文档:  http://localhost:{args.port}/docs     ║
║   按 Ctrl+C 停止服务                      ║
╚══════════════════════════════════════════╝
""")

    uvicorn.run(
        "main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        app_dir=str(backend_dir),
    )


if __name__ == "__main__":
    main()
