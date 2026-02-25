"""
统一数据 Schema 定义
所有 agent/算子之间的数据交换必须遵循这些 schema

数据流向:
  原始数据 → EvalItem (数据准备)
           → RoutedItem/RoutedBatch (路由)
           → EvalResult (算子评估)
           → OperatorResults (算子汇总)
           → EvalReport (最终报告)

关键字段语义约定:
  EvalItem（数据容器，字段是"槽位"，具体含义由编排器通过 config 传递）:
  - input_text: 输入/上下文（如用户查询、prompt）
  - output_text: 数据集中需要被评估的内容（如模型输出、策略产出）
  - expected: 参考标准（如人工标注、强模型输出），可选

  EvalResult（评估产出）:
  - prediction: 算子/LLM 做出的判断结果（如二分类 0/1、评分 0/1/2）
  - expected: 用于对比的标准答案（从数据集或前序步骤获得）
"""
from pydantic import BaseModel, Field
from typing import Optional, Any
from enum import Enum
from datetime import datetime


class EvalStatus(str, Enum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


# ============ 数据准备阶段 ============

class EvalItem(BaseModel):
    """单条评估数据（从原始数据集标准化而来）"""
    eval_id: str = Field(description="唯一标识")
    input_text: str = Field(description="原始查询/问题")
    output_text: str = Field(description="待评估的内容（需要被判断好坏的对象）")
    expected: Optional[str] = Field(default=None, description="人工标注的标准答案/真值标签（如有）")
    metadata: dict = Field(default_factory=dict, description="附加元数据: content_type, source 等")


class PreparedData(BaseModel):
    """数据准备阶段的输出"""
    total_count: int
    items: list[EvalItem]
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())


class DataSummary(BaseModel):
    """数据摘要"""
    total_count: int
    valid_count: int
    invalid_count: int
    category_distribution: dict[str, int] = Field(default_factory=dict)
    sample_ids: list[str] = Field(default_factory=list, description="前 5 条的 ID")


# ============ 路由阶段 ============

class RoutedItem(BaseModel):
    """路由后的评估任务"""
    eval_id: str
    operator: str = Field(description="目标算子名称，如 multiclass-classification, quality-scoring, plan-tree-evaluation")
    eval_item: EvalItem
    config: dict = Field(default_factory=dict, description="该算子的评估配置")


class RoutedBatch(BaseModel):
    """分配给某个算子的一批任务"""
    operator: str = Field(description="算子名称")
    items: list[RoutedItem]
    total_count: int
    config: dict = Field(
        default_factory=dict,
        description=(
            "算子级别的批次配置（可覆盖全局 llm_config.yaml 的设置）。"
            "llm_profile: 指定该批次使用的 LLM profile 名称（如 'judge_default'、'gold_gemini'）。"
            "示例: {'llm_profile': 'judge_default', 'batch_size': 5}"
        ),
    )


# ============ 评估执行阶段 ============

class EvalResult(BaseModel):
    """单条评估结果（所有算子统一输出格式）

    核心区分:
    - prediction: 算子/LLM 做出的判断（评估的产出）
    - expected: 数据集中人工标注的真值（评估的标准答案）
    - score: 归一化评分 0-1
    """
    eval_id: str
    operator: str = Field(description="执行评估的算子名称")
    prediction: Optional[Any] = Field(default=None, description="算子/LLM 的判断结果（如: 二分类 0/1, 评分 0/1/2）")
    expected: Optional[Any] = Field(default=None, description="数据集中的标准答案/真值标签（用于和 prediction 对比）")
    score: float = Field(ge=0.0, le=1.0, description="归一化分数 0-1")
    passed: bool = Field(description="是否通过")
    status: EvalStatus = Field(default=EvalStatus.SUCCESS)
    reasoning: str = Field(default="", description="LLM 的判断理由")
    llm_prompt: Optional[str] = Field(default=None, description="发送给 LLM 的完整 prompt")
    llm_raw_response: Optional[str] = Field(default=None, description="LLM 的完整原始回复")
    error_message: Optional[str] = Field(default=None, description="错误信息（status=FAILED 时填写）")
    latency_ms: Optional[float] = Field(default=None, description="LLM 调用耗时(毫秒)")


class OperatorResults(BaseModel):
    """某个算子的完整输出"""
    operator: str = Field(description="算子名称")
    results: list[EvalResult]
    total_count: int
    success_count: int
    failed_count: int
    metrics: dict = Field(default_factory=dict, description="算子级别的聚合指标")
    executed_at: str = Field(default_factory=lambda: datetime.now().isoformat())


# ============ 报告阶段 ============

class OperatorReport(BaseModel):
    """单个算子的报告"""
    operator: str
    description: str = Field(default="", description="算子评估内容描述")
    total_count: int
    metrics: dict = Field(default_factory=dict, description="算子级别的聚合指标")
    failed_examples: list[dict] = Field(default_factory=list, description="失败/低分案例(最多 5 条)")


class EvalReport(BaseModel):
    """最终评估报告"""
    report_id: str
    task_description: str = Field(default="", description="评估任务描述")
    total_evaluated: int
    operators: list[OperatorReport]
    summary: str = Field(default="", description="综合分析摘要")
    recommendations: list[str] = Field(default_factory=list, description="改进建议")
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat())
