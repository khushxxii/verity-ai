"""Domain errors.

Services raise these. The API layer turns them into one JSON shape, so no route builds its own
error response and no internal detail reaches a client.
"""


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or type(self).code
        self.details = details or {}


class NotFoundError(AppError):
    """Also raised for things the caller may not see, so that ids cannot be probed."""

    status_code = 404
    code = "not_found"


class PermissionDeniedError(AppError):
    status_code = 403
    code = "permission_denied"


class AuthenticationError(AppError):
    status_code = 401
    code = "not_authenticated"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class ValidationFailedError(AppError):
    status_code = 422
    code = "invalid_input"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


class DemoLimitError(AppError):
    """A daily limit of the public demo is used up. Waiting a minute does not help."""

    status_code = 429
    code = "demo_limit"


class ConfigurationError(ServiceUnavailableError):
    """A required credential or setting is missing. The message says which."""

    code = "not_configured"
