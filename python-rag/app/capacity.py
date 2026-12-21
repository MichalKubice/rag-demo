from fastapi import HTTPException

from app.config import settings


class QueryCapacity:
    """Immediate admission on the single ASGI event loop, with no waiting queue."""

    def __init__(self):
        self.active = 0

    def acquire(self):
        if self.active >= settings.query_capacity:
            raise HTTPException(status_code=503, detail={"code": "SERVICE_UNAVAILABLE", "message": "Query capacity reached"},
                                headers={"Retry-After": "1"})
        self.active += 1

    def release(self):
        self.active -= 1


capacity = QueryCapacity()
