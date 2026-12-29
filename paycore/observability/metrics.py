"""Dependency-free Prometheus text metrics."""
from collections import Counter, defaultdict
from threading import Lock

_lock = Lock()
_requests = Counter()
_latency_sum = defaultdict(float)
_in_flight = 0

def request_started():
    global _in_flight
    with _lock:
        _in_flight += 1

def request_finished(method: str, route: str, status_code: int, elapsed: float):
    global _in_flight
    with _lock:
        _in_flight = max(0, _in_flight - 1)
        key = (method, route, str(status_code))
        _requests[key] += 1
        _latency_sum[key] += max(0.0, elapsed)

def render_metrics() -> str:
    with _lock:
        lines = [
            "# HELP paycore_http_requests_total Total completed HTTP requests",
            "# TYPE paycore_http_requests_total counter",
        ]
        for (method, route, status), count in sorted(_requests.items()):
            lines.append(f'paycore_http_requests_total{{method="{method}",route="{route}",status="{status}"}} {count}')
        lines += ["# HELP paycore_http_request_duration_seconds_sum Cumulative request duration",
                  "# TYPE paycore_http_request_duration_seconds_sum counter"]
        for (method, route, status), value in sorted(_latency_sum.items()):
            lines.append(f'paycore_http_request_duration_seconds_sum{{method="{method}",route="{route}",status="{status}"}} {value:.6f}')
        lines += ["# HELP paycore_http_requests_in_flight Current in-flight requests",
                  "# TYPE paycore_http_requests_in_flight gauge", f"paycore_http_requests_in_flight {_in_flight}"]
        return "\n".join(lines) + "\n"

def reset_metrics():
    global _in_flight
    with _lock:
        _requests.clear()
        _latency_sum.clear()
        _in_flight = 0
