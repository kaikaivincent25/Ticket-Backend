from collections import defaultdict, deque
from time import monotonic

from fastapi import Depends, HTTPException, Request

from ..config import RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW_SECONDS

_requests: dict[str, deque[float]] = defaultdict(deque)


def enforce_rate_limit(request: Request, scope: str = "api") -> None:
    key = f"{scope}:{request.client.host if request.client else 'unknown'}"
    now = monotonic()
    bucket = _requests[key]
    while bucket and now - bucket[0] >= RATE_LIMIT_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_REQUESTS:
        raise HTTPException(status_code=429, detail="Too many requests")
    bucket.append(now)


def rate_limit(scope: str):
    def dependency(request: Request) -> None:
        enforce_rate_limit(request, scope)

    return Depends(dependency)
