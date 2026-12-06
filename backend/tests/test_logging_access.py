"""The sensitive-data log filter must not break uvicorn's access log.

uvicorn's AccessFormatter unpacks record.args; the filter used to replace
them with None, so every request logged a TypeError (found while running
the integrated app). Secrets in the request line are still redacted.
"""

import logging

from uvicorn.logging import AccessFormatter

from app.security.logging_filter import SensitiveDataFilter


def access_record(path: str) -> logging.LogRecord:
    return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                             '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:5000", "GET", path, "1.1", 200), None)


def test_access_log_still_formats_after_the_filter():
    record = access_record("/api/sessions/abc/transcript")
    assert SensitiveDataFilter().filter(record) is True
    line = AccessFormatter(fmt='%(client_addr)s - "%(request_line)s" %(status_code)s', use_colors=False).format(record)
    assert line == '127.0.0.1:5000 - "GET /api/sessions/abc/transcript HTTP/1.1" 200 OK'


def test_secrets_in_the_request_line_are_redacted():
    record = access_record("/x?api_key=sk-live-123&session_token=abc")
    SensitiveDataFilter().filter(record)
    line = AccessFormatter(fmt="%(request_line)s", use_colors=False).format(record)
    assert "sk-live-123" not in line and "abc" not in line and "[REDACTED]" in line
