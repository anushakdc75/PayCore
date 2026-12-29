import json
from paycore.observability.logging import JsonFormatter
from paycore.observability.metrics import (render_metrics, request_finished,
                                           request_started, reset_metrics)

def test_metrics_count_completed_requests():
    reset_metrics()
    request_started()
    request_finished("GET", "/health", 200, 0.012)
    output = render_metrics()
    assert 'paycore_http_requests_total{method="GET",route="/health",status="200"} 1' in output
    assert "paycore_http_requests_in_flight 0" in output

def test_json_formatter_emits_structured_fields():
    import logging
    record = logging.LogRecord("paycore.test", logging.INFO, __file__, 1,
                               "request_complete", (), None)
    record.request_id = "req-test"
    record.method = "GET"
    record.path = "/ready"
    record.status_code = 200
    record.duration_ms = 1.2
    parsed = json.loads(JsonFormatter().format(record))
    assert parsed["request_id"] == "req-test"
    assert parsed["status_code"] == 200
    assert parsed["level"] == "info"

def test_metrics_reset_is_safe():
    reset_metrics()
    assert "paycore_http_requests_total" in render_metrics()
    assert "paycore_http_requests_in_flight 0" in render_metrics()
