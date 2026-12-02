"""Sanitized errors shared by story and worker routes."""


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **details):
        self.status, self.code, self.message = status, code, message
        self.details = details
