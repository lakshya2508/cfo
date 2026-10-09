"""Low-cardinality service metrics for Prometheus scraping."""

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS = Counter(
    "ai_finance_http_requests_total",
    "Completed HTTP requests",
    ("method", "route", "status"),
)
HTTP_LATENCY = Histogram(
    "ai_finance_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ("method", "route"),
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
QUERY_TOTAL = Counter(
    "ai_finance_queries_total", "Completed orchestrated queries", ("intent", "status")
)
QUERY_LATENCY = Histogram(
    "ai_finance_query_duration_seconds",
    "Orchestrated query duration in seconds",
    ("intent",),
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
TOOL_TOTAL = Counter(
    "ai_finance_tool_executions_total", "Orchestration tool executions", ("tool", "status")
)
TOOL_LATENCY = Histogram(
    "ai_finance_tool_duration_seconds",
    "Orchestration tool duration in seconds",
    ("tool",),
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
MODEL_LATENCY = Histogram(
    "ai_finance_model_duration_seconds",
    "Model execution duration in seconds",
    ("status",),
    buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
MODEL_TOKENS = Counter(
    "ai_finance_model_tokens_total", "Model tokens reported by providers", ("direction",)
)


def metrics_response() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
