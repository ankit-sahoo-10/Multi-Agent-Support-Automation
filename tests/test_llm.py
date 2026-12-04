from google.genai import errors

from app.llm import _retry_delay


def test_retry_delay_parsed_from_retry_info():
    body = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota",
                      "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "6649s"}]}}
    assert _retry_delay(errors.ClientError(429, body)) == 6649.0
    assert _retry_delay(errors.ClientError(429, {"error": {"code": 429, "message": "x"}})) is None
