"""
Pydantic 数据模型定义
"""
from pydantic import BaseModel, Field
from typing import Optional


class MatchRequest(BaseModel):
    """匹配请求"""
    question: str = Field(..., description="用户提交的问题文本（可含OCR误差）", min_length=1)
    screen_options: dict[str, str] = Field(
        default_factory=dict,
        description="屏幕上看到的选项。留空则自动从 question 文本中提取。",
    )
    options_json: str = Field(
        default="",
        description="iOS快捷指令传入的选项JSON字符串。",
    )
    option_a: str = Field(default="")
    option_b: str = Field(default="")
    option_c: str = Field(default="")
    option_d: str = Field(default="")


class QuestionItem(BaseModel):
    """题库中的一道题（字段平铺，兼容 iOS 快捷指令）"""
    index: int = Field(..., description="题目序号")
    question_type: str = Field(..., description="题型：单选/多选/判断")
    question: str = Field(..., description="题目文本")
    option_a: str = Field(default="")
    option_b: str = Field(default="")
    option_c: str = Field(default="")
    option_d: str = Field(default="")
    option_e: str = Field(default="")
    option_f: str = Field(default="")
    option_g: str = Field(default="")
    answer: str = Field(..., description="正确答案")


class MatchResult(BaseModel):
    """匹配成功的结果（字段全平铺，兼容 iOS 快捷指令）"""
    success: int = Field(default=1, description="1=成功 0=失败（数字，非布尔，iOS快捷指令用「等于1」判断）")
    question_type: str = Field(..., description="题型：单选/多选/判断")
    matched_question: str = Field(..., description="题库中匹配到的原始题目")
    option_a: str = Field(default="", description="选项A")
    option_b: str = Field(default="", description="选项B")
    option_c: str = Field(default="", description="选项C")
    option_d: str = Field(default="")
    option_e: str = Field(default="")
    option_f: str = Field(default="")
    option_g: str = Field(default="")
    answer: str = Field(..., description="题库中的正确答案（题库的选项标签）")
    remapped_answer: str | None = Field(default=None)
    screen_options: str | None = Field(default=None)
    extracted_options: dict[str, str] = Field(default_factory=dict)
    similarity: float = Field(..., description="相似度分数 0-100")


class MatchFail(BaseModel):
    """匹配失败"""
    success: int = Field(default=0, description="1=成功 0=失败（数字，非布尔）")
    message: str = Field(default="未找到匹配的题目")
    suggestion_1: str = Field(default="")
    suggestion_2: str = Field(default="")
    suggestion_3: str = Field(default="")
    extracted_options: dict[str, str] = Field(default_factory=dict, description="从OCR文本中提取出的屏幕选项")


class QuestionListResponse(BaseModel):
    """题库列表响应"""
    total: int = Field(..., description="题库总数")
    questions: list[QuestionItem] = Field(..., description="题目列表")


class HealthResponse(BaseModel):
    """健康检查响应"""
    status: str = Field(..., description="服务状态")
    question_count: int = Field(..., description="已加载题目数量")
    question_types: list[str] = Field(..., description="题型分布")


class AppendQuestionsRequest(BaseModel):
    """追加试题请求"""
    text: str = Field(..., min_length=1, description="考试结果文本")


class AppendQuestionsResponse(BaseModel):
    """追加试题响应"""
    success: bool = Field(..., description="是否成功")
    appended: int = Field(default=0, description="成功追加的题目数量")
    total: int = Field(default=0, description="题库总题目数")
    message: str = Field(default="", description="结果描述")
