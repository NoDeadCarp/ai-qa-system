"""
FastAPI 应用入口

启动方式:
    uvicorn main:app --host 0.0.0.0 --port 8000 --reload
    或 python run.py（上级目录）
"""
import json
import logging
import time
from collections import deque
from pathlib import Path

import shutil

from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from loader import load_question_bank
from matcher import match_question, remap_answer
from ocr_cleaner import clean_ocr_text, extract_options
from converter import convert_xlsx, parse_exam_result, is_section_header
from models import (
    MatchRequest,
    MatchResult,
    MatchFail,
    QuestionListResponse,
    HealthResponse,
    AppendQuestionsRequest,
    AppendQuestionsResponse,
)

# ─── 日志配置 ──────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("qa-match")

# ─── 日志内存缓冲（供前端轮询） ─────────────────────────────
_log_buffer: deque[str] = deque(maxlen=60)

class _BufferHandler(logging.Handler):
    """将日志同时写入 buffer 和 stream"""
    def __init__(self, stream_handler):
        super().__init__()
        self.stream_handler = stream_handler
    def emit(self, record):
        msg = self.format(record)
        _log_buffer.append(msg)
        # 也输出到控制台
        self.stream_handler.emit(record)

_stream_h = logging.StreamHandler()
_stream_h.setFormatter(logging.Formatter("%(asctime)s  %(message)s", datefmt="%H:%M:%S"))
logger.addHandler(_BufferHandler(_stream_h))
logger.propagate = False  # 避免和 root logger 重复输出

# ─── 应用初始化 ────────────────────────────────────────────────

app = FastAPI(
    title="AI智能题库匹配系统",
    description="提交OCR问题文本，在xlsx题库中智能模糊匹配并返回答案",
    version="1.0.0",
)


# ─── 请求体日志中间件 ─────────────────────────────────────────

@app.middleware("http")
async def log_raw_body(request: Request, call_next):
    """记录原始请求体，方便排查 iOS 快捷指令传了什么"""
    if request.url.path == "/api/match" and request.method == "POST":
        body = await request.body()
        logger.info("[RAW] %s", body.decode("utf-8", errors="replace")[:2000])
        async def receive():
            return {"type": "http.request", "body": body}
        request._receive = receive
    response = await call_next(request)
    return response

# ─── 题库加载 ──────────────────────────────────────────────────

# 题库文件路径（优先从项目 data 目录查找）
# 优先级: converted_bank.xlsx > question_bank.xlsx
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_CONVERTED_BANK = DATA_DIR / "converted_bank.xlsx"
_ORIGINAL_BANK = DATA_DIR / "question_bank.xlsx"

if _CONVERTED_BANK.exists():
    BANK_FILE = _CONVERTED_BANK
elif _ORIGINAL_BANK.exists():
    BANK_FILE = _ORIGINAL_BANK
else:
    BANK_FILE = _ORIGINAL_BANK  # 默认路径（不存在）

question_bank: list = []
_active_bank_file: str = ""  # 当前加载的题库文件名
_current_bank_path: Path | None = None  # 当前题库文件完整路径


def _reload_bank(file_path: Path) -> int:
    """重新加载题库，返回题目数量"""
    global question_bank, _active_bank_file, _current_bank_path
    question_bank = load_question_bank(str(file_path))
    _active_bank_file = file_path.name
    _current_bank_path = file_path
    count = len(question_bank)
    logger.info("[题库] 加载: %s (%d 题)", file_path.name, count)
    return count


@app.on_event("startup")
async def startup():
    """服务启动时加载题库"""
    global question_bank
    if BANK_FILE.exists():
        try:
            _reload_bank(BANK_FILE)
            print(f"[OK] 题库加载成功: {len(question_bank)} 道题  ({BANK_FILE.name})")
        except Exception as e:
            print(f"[ERROR] 题库加载失败: {e}")
            question_bank = []
    else:
        print(f"[WARN] 题库文件不存在: {BANK_FILE}")
        question_bank = []


# ─── API 路由 ──────────────────────────────────────────────────


@app.get("/api/logs")
async def get_logs():
    """返回最近的后端处理日志（供前端实时展示）"""
    return {"logs": list(_log_buffer)}


@app.get("/api/health", response_model=HealthResponse)
async def health_check():
    """健康检查"""
    types = list(set(q.question_type for q in question_bank))
    return HealthResponse(
        status="ok" if question_bank else "no_data",
        question_count=len(question_bank),
        question_types=types,
    )


@app.get("/api/bank-info")
async def bank_info():
    """当前题库文件信息"""
    types = list(set(q.question_type for q in question_bank))
    return {
        "file_name": _active_bank_file,
        "question_count": len(question_bank),
        "question_types": types,
        "loaded": len(question_bank) > 0,
    }


@app.get("/api/download-bank")
async def download_bank():
    """下载当前题库 xlsx 文件"""
    if not _current_bank_path or not _current_bank_path.exists():
        raise HTTPException(status_code=404, detail="题库文件不存在，请先上传题库")
    return FileResponse(
        str(_current_bank_path),
        filename=_active_bank_file or "question_bank.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/api/dedup-bank")
async def dedup_bank():
    """
    题库去重：题目文本相似度 >= 90% 视为重复，保留第一条，删除后续重复项。
    去重后重写 xlsx 并重新加载。
    """
    if not question_bank:
        raise HTTPException(status_code=503, detail="题库为空")
    if not _current_bank_path:
        raise HTTPException(status_code=503, detail="题库文件未找到")

    from rapidfuzz import fuzz
    from matcher import _preprocess

    DEDUP_THRESHOLD = 98.0

    all_removed: list[dict] = []
    current_bank = list(question_bank)

    def _has_answer(q) -> bool:
        """判断题目是否有有效答案"""
        return bool(q.answer and q.answer.strip() and q.answer != "未知")

    # 循环直到没有新的重复被发现（保证幂等）
    while True:
        n = len(current_bank)
        keep_indices: set[int] = set(range(n))
        round_removed: list[dict] = []

        for i in range(n):
            if i not in keep_indices:
                continue
            processed_i = _preprocess(current_bank[i].question)
            for j in range(i + 1, n):
                if j not in keep_indices:
                    continue
                processed_j = _preprocess(current_bank[j].question)
                score = fuzz.ratio(processed_i, processed_j)
                if score >= DEDUP_THRESHOLD:
                    has_i = _has_answer(current_bank[i])
                    has_j = _has_answer(current_bank[j])
                    # 优先保留有答案的
                    if not has_i and has_j:
                        # i 无答案、j 有答案 → 删除 i，j 成为代表
                        round_removed.append({
                            "kept": current_bank[j].question[:60],
                            "removed": current_bank[i].question[:60],
                            "similarity": score,
                        })
                        keep_indices.discard(i)
                        break  # i 已删除，跳出 j 循环
                    else:
                        # i 有答案 或 两者相同 → 删除 j
                        round_removed.append({
                            "kept": current_bank[i].question[:60],
                            "removed": current_bank[j].question[:60],
                            "similarity": score,
                        })
                        keep_indices.discard(j)

        if not round_removed:
            break

        all_removed.extend(round_removed)
        current_bank = [current_bank[i] for i in sorted(keep_indices)]

    dup_count = len(all_removed)
    if dup_count == 0:
        return {"success": True, "removed_count": 0, "total": len(question_bank), "removed_items": []}

    # 保留未被标记为重复的题目
    kept_items = current_bank

    # 重写 xlsx
    from openpyxl import Workbook, load_workbook

    headers = ["题型", "题目", "选项A", "选项B", "选项C", "选项D",
               "选项E", "选项F", "选项G", "答案"]

    # 备份
    backup = _current_bank_path.parent / f"_backup_{_current_bank_path.name}"
    shutil.copy(str(_current_bank_path), str(backup))

    try:
        wb = Workbook()
        ws = wb.active
        ws.title = "题库"
        ws.append(headers)
        for q in kept_items:
            ws.append([
                q.question_type, q.question,
                q.option_a, q.option_b, q.option_c, q.option_d,
                q.option_e, q.option_f, q.option_g, q.answer,
            ])
        wb.save(str(_current_bank_path))
        wb.close()

        total = _reload_bank(_current_bank_path)
        if backup.exists():
            backup.unlink()

        logger.info("[去重] 删除 %d 条重复，题库共 %d 题", dup_count, total)
        return {
            "success": True,
            "removed_count": dup_count,
            "total": total,
            "removed_items": all_removed,
        }
    except Exception as e:
        if backup.exists():
            shutil.move(str(backup), str(_current_bank_path))
            _reload_bank(_current_bank_path)
        raise HTTPException(status_code=400, detail=f"去重失败: {e}")


@app.post("/api/clean-bank")
async def clean_bank():
    """
    题库净化：过滤掉 section 标题行（如"一、单选题""三、判断题"等）和空答案题目。
    净化后重写 xlsx 并重新加载。
    """
    if not question_bank:
        raise HTTPException(status_code=503, detail="题库为空")
    if not _current_bank_path:
        raise HTTPException(status_code=503, detail="题库文件未找到")

    removed: list[str] = []
    kept_items = []

    for q in question_bank:
        # 过滤 section 标题
        if is_section_header(q.question):
            removed.append(f"[标题] {q.question[:60]}")
            continue
        # 过滤无答案题目
        if not q.answer or q.answer == "未知":
            removed.append(f"[无答案] {q.question[:60]}")
            continue
        kept_items.append(q)

    removed_count = len(removed)
    if removed_count == 0:
        return {"success": True, "removed_count": 0, "total": len(question_bank), "removed_items": []}

    # 重写 xlsx
    from openpyxl import Workbook

    headers = ["题型", "题目", "选项A", "选项B", "选项C", "选项D",
               "选项E", "选项F", "选项G", "答案"]

    backup = _current_bank_path.parent / f"_backup_{_current_bank_path.name}"
    shutil.copy(str(_current_bank_path), str(backup))

    try:
        wb = Workbook()
        ws = wb.active
        ws.title = "题库"
        ws.append(headers)
        for q in kept_items:
            ws.append([
                q.question_type, q.question,
                q.option_a, q.option_b, q.option_c, q.option_d,
                q.option_e, q.option_f, q.option_g, q.answer,
            ])
        wb.save(str(_current_bank_path))
        wb.close()

        total = _reload_bank(_current_bank_path)
        if backup.exists():
            backup.unlink()

        logger.info("[净化] 删除 %d 条，题库共 %d 题", removed_count, total)
        return {
            "success": True,
            "removed_count": removed_count,
            "total": total,
            "removed_items": removed,
        }
    except Exception as e:
        if backup.exists():
            shutil.move(str(backup), str(_current_bank_path))
            _reload_bank(_current_bank_path)
        raise HTTPException(status_code=400, detail=f"净化失败: {e}")


@app.post("/api/upload-bank")
async def upload_bank(file: UploadFile = File(...)):
    """
    上传题库 xlsx 文件，自动转换并加载。
    支持两种格式：
      - 已结构化的 xlsx（直接加载）
      - 单列格式的 xlsx（自动转换后加载）
    """
    if not file.filename or not file.filename.endswith('.xlsx'):
        raise HTTPException(status_code=400, detail="仅支持 .xlsx 文件")

    # 保存上传文件
    upload_dir = DATA_DIR / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = upload_dir / f"_upload_{file.filename}"
    with open(tmp_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        # 先尝试直接加载（已结构化格式）
        try:
            count = _reload_bank(tmp_path)
            # 成功，移动为正式文件（覆盖本地题库）
            final_path = DATA_DIR / "converted_bank.xlsx"
            shutil.move(str(tmp_path), str(final_path))
            _active_bank_file = final_path.name
            logger.info("[上传] 直接加载成功: %s → %s (%d 题)", file.filename, final_path.name, count)
            return {
                "success": True,
                "file_name": final_path.name,
                "question_count": count,
                "converted": False,
                "message": f"题库已加载，共 {count} 题",
            }
        except Exception:
            pass  # 直接加载失败，尝试转换

        # 转换单列格式
        converted_path = DATA_DIR / "converted_bank.xlsx"
        ok, skip, warnings = convert_xlsx(str(tmp_path), str(converted_path))
        count = _reload_bank(converted_path)

        # 清理临时文件
        if tmp_path.exists():
            tmp_path.unlink()

        logger.info("[上传] 转换加载成功: %s → %s (%d 题)", file.filename, converted_path.name, count)
        return {
            "success": True,
            "file_name": converted_path.name,
            "question_count": count,
            "converted": True,
            "converted_count": ok,
            "skipped": skip,
            "warnings": len(warnings),
            "message": f"自动转换完成，共 {count} 题",
        }

    except Exception as e:
        if tmp_path.exists():
            tmp_path.unlink()
        raise HTTPException(status_code=400, detail=f"题库处理失败: {e}")


@app.post("/api/append-questions", response_model=AppendQuestionsResponse)
async def append_questions(request: AppendQuestionsRequest):
    """
    追加题目接口：
    接收考试结果文本，解析后追加到当前题库 xlsx 文件。
    支持单选、多选、判断三种题型。
    """
    if not _current_bank_path:
        # 尝试找一下已有的题库文件
        for name in ("converted_bank.xlsx", "question_bank.xlsx"):
            candidate = DATA_DIR / name
            if candidate.exists():
                _reload_bank(candidate)
                break
    if not _current_bank_path:
        raise HTTPException(status_code=503, detail="请先上传题库文件")

    raw_text = request.text.strip()
    if not raw_text:
        raise HTTPException(status_code=400, detail="请输入有效的考试结果文本")

    # 解析文本
    parsed = parse_exam_result(raw_text)
    if not parsed:
        raise HTTPException(status_code=400, detail="未能从文本中解析出题目，请检查格式")

    target = _current_bank_path

    # 追加到 xlsx
    from openpyxl import load_workbook

    # 先备份原文件
    backup = target.parent / f"_backup_{target.name}"
    if target.exists():
        shutil.copy(str(target), str(backup))

    try:
        if target.exists():
            wb = load_workbook(str(target))
            ws = wb.active
        else:
            from openpyxl import Workbook
            wb = Workbook()
            ws = wb.active
            ws.title = "题库"
            ws.append(["题型", "题目", "选项A", "选项B", "选项C", "选项D",
                        "选项E", "选项F", "选项G", "答案"])

        appended = 0
        skipped = 0
        from matcher import _preprocess
        from rapidfuzz import fuzz

        # 预处理已有题库题目文本用于去重比对
        existing_texts = [_preprocess(q.question) for q in question_bank]

        for p in parsed:
            # 去重：与已有题目比对，相似度 >= 90% 跳过
            proc = _preprocess(p["question"])
            is_dup = False
            for existing in existing_texts:
                if fuzz.ratio(proc, existing) >= 98:
                    is_dup = True
                    break
            if is_dup:
                skipped += 1
                continue

            opt = p.get("options", {})
            ws.append([
                p["question_type"],
                p["question"],
                opt.get("A", ""),
                opt.get("B", ""),
                opt.get("C", ""),
                opt.get("D", ""),
                opt.get("E", ""),
                opt.get("F", ""),
                opt.get("G", ""),
                p["answer"],
            ])
            appended += 1
            # 新题目也加入去重集合，防止本次追加内部重复
            existing_texts.append(proc)

        wb.save(str(target))
        wb.close()

        # 重新加载题库
        total = _reload_bank(target)

        # 删除备份
        if backup.exists():
            backup.unlink()

        logger.info("[追加] 追加 %d 题，跳过 %d 题重复，题库共 %d 题", appended, skipped, total)
        msg = f"成功追加 {appended} 题"
        if skipped > 0:
            msg += f"，跳过 {skipped} 题重复"
        msg += f"，题库共 {total} 题"
        return AppendQuestionsResponse(
            success=True,
            appended=appended,
            total=total,
            message=msg,
        )

    except Exception as e:
        # 恢复备份
        if backup.exists():
            shutil.move(str(backup), str(target))
            _reload_bank(target)
        raise HTTPException(status_code=400, detail=f"追加失败: {e}")


@app.post("/api/match-web", response_model=MatchResult | MatchFail)
async def match_web(request: MatchRequest):
    """
    网页 JS 精准提取接口：
    接收 <<OPTIONS>> 标记的结构化文本，跳过 OCR 清洗，直接匹配。
    快捷指令 JS 脚本专用。
    """
    if not question_bank:
        raise HTTPException(status_code=503, detail="题库未加载")

    raw_input = request.question

    # 分离题目和选项
    if '<<OPTIONS>>' in raw_input:
        parts = raw_input.split('<<OPTIONS>>', 1)
        question_text = parts[0].strip()
    else:
        question_text = raw_input.strip()

    screen_opts = extract_options(raw_input)
    if not screen_opts:
        screen_opts = request.screen_options

    t0 = time.time()
    result = match_question(question_text, question_bank, match_threshold=90.0)
    elapsed = (time.time() - t0) * 1000
    result.extracted_options = screen_opts

    # 选项重映射
    if screen_opts and result.success == 1:
        bank_opts = {
            "A": result.option_a, "B": result.option_b,
            "C": result.option_c, "D": result.option_d,
            "E": result.option_e, "F": result.option_f, "G": result.option_g,
        }
        bank_opts = {k: v for k, v in bank_opts.items() if v}
        if bank_opts:
            remapped, map_desc = remap_answer(bank_opts, screen_opts, result.answer)
            if remapped != result.answer:
                result.remapped_answer = remapped
                result.screen_options = map_desc

    # 日志
    logger.info("=" * 60)
    logger.info("🌐 网页提取: %s", question_text[:80])
    if screen_opts:
        logger.info("   选项: %s", screen_opts)
    if result.success == 1:
        logger.info("✅ 匹配: %s | 相似度: %.1f%% | 答案: %s",
                    result.matched_question[:50], result.similarity, result.answer)
        if result.remapped_answer:
            logger.info("   🔀 屏幕答案: %s", result.remapped_answer)
    else:
        logger.info("❌ 未匹配: %s", result.message)
    logger.info("⏱ 耗时: %.0fms", elapsed)
    logger.info("=" * 60)

    return result


@app.post("/api/match", response_model=MatchResult | MatchFail)
async def match(request: MatchRequest):
    """
    智能匹配接口：
    接收用户提交的问题文本，在题库中查找最匹配的题目并返回答案。

    支持 OCR 误差容忍：错字、漏字、字序错乱等情况。
    """
    if not question_bank:
        raise HTTPException(status_code=503, detail="题库未加载，请检查 question_bank.xlsx")

    # ── 兼容 options_json（iOS快捷指令传入）──
    if not request.screen_options and request.options_json:
        try:
            parsed = json.loads(request.options_json)
            if isinstance(parsed, dict):
                request.screen_options = parsed
        except (json.JSONDecodeError, TypeError):
            pass

    # ── 兼容平铺字段 option_a/b/c/d ──
    if not request.screen_options:
        flat_opts = {}
        for k in ['A', 'B', 'C', 'D']:
            val = getattr(request, f'option_{k.lower()}', '')
            if val:
                flat_opts[k] = val
        if flat_opts:
            request.screen_options = flat_opts

    # ── OCR 清洗：去题号、UI噪声、选项、换行 ──
    raw_input = request.question
    cleaned_question = clean_ocr_text(raw_input)

    t0 = time.time()
    result = match_question(cleaned_question, question_bank)
    elapsed = (time.time() - t0) * 1000

    # ── 提取屏幕选项（前端回填用）──
    # 优先从 OCR 文本自动提取，提取不到说明本次输入没有选项内容，
    # 此时即使前端传了 screen_options 也是上一次的残留值，直接忽略。
    auto_opts = extract_options(raw_input)
    if auto_opts:
        extracted_opts = auto_opts
        logger.info("🔍 提取到屏幕选项: %s", auto_opts)
    else:
        extracted_opts = {}
        request.screen_options = {}
        logger.info("🔍 未提取到屏幕选项")
    result.extracted_options = extracted_opts

    # ── 日志输出 ──
    logger.info("=" * 60)
    logger.info("📥 OCR原始: %s", raw_input)
    if cleaned_question != raw_input:
        logger.info("🧹 清洗后: %s", cleaned_question)

    if result.success == 1:
        logger.info("✅ 匹配: %s | 相似度: %.1f%% | 题型: %s",
                    result.matched_question[:50], result.similarity, result.question_type)
        logger.info("   题库答案: %s | 选项A: %s | B: %s | C: %s | D: %s",
                    result.answer,
                    result.option_a[:20] if result.option_a else "-",
                    result.option_b[:20] if result.option_b else "-",
                    result.option_c[:20] if result.option_c else "-",
                    result.option_d[:20] if result.option_d else "-")

        # ── 选项乱序重映射 ──
        screen_opts = extracted_opts
        if screen_opts:
            bank_opts = {
                "A": result.option_a, "B": result.option_b,
                "C": result.option_c, "D": result.option_d,
                "E": result.option_e, "F": result.option_f,
                "G": result.option_g,
            }
            bank_opts = {k: v for k, v in bank_opts.items() if v}  # 去空

            if bank_opts:
                remapped, map_desc = remap_answer(bank_opts, screen_opts, result.answer)
                if remapped != result.answer:
                    result.remapped_answer = remapped
                    result.screen_options = map_desc
                    logger.info("   屏幕选项: %s", screen_opts)
                    logger.info("   🔀 乱序映射: %s", map_desc)
                    logger.info("   屏幕答案: %s（题库答案: %s）", remapped, result.answer)
    else:
        logger.info("❌ 未匹配: %s", result.message)
        if result.suggestion_1:
            logger.info("   候选: %s", result.suggestion_1)

    logger.info("⏱ 耗时: %.0fms", elapsed)
    logger.info("=" * 60)

    return result


@app.get("/api/questions", response_model=QuestionListResponse)
async def list_questions(page: int = 1, page_size: int = 20):
    """分页查看题库中的所有题目"""
    if not question_bank:
        raise HTTPException(status_code=503, detail="题库未加载")

    total = len(question_bank)
    start = (page - 1) * page_size
    end = start + page_size

    return QuestionListResponse(
        total=total,
        questions=question_bank[start:end],
    )


# ─── 前端静态文件 ──────────────────────────────────────────────

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@app.get("/")
async def serve_frontend():
    """返回前端页面"""
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    raise HTTPException(status_code=404, detail="前端页面未找到")
