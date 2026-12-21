import httpx
from openai import APITimeoutError
from urllib3.exceptions import MaxRetryError
from urllib3.exceptions import TimeoutError as TransportTimeout


def is_provider_timeout(error: Exception) -> bool:
    if isinstance(error, (TimeoutError, httpx.TimeoutException, APITimeoutError, TransportTimeout)):
        return True
    return isinstance(error, MaxRetryError) and isinstance(error.reason, TransportTimeout)
