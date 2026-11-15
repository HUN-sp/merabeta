"""Clear, secret-free errors for the external APIs."""


class ApiError(Exception):
    """Base class. Messages must never contain API keys."""


class GnaniError(ApiError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class GnaniAuthError(GnaniError):  # 401
    pass


class GnaniCreditsError(GnaniError):  # 402
    pass


class GnaniForbiddenError(GnaniError):  # 403
    pass


class GnaniRateLimitError(GnaniError):  # 429 after all retries
    pass


class GnaniCreditLimitError(GnaniError):  # our own local guard
    pass


class GroqError(ApiError):
    pass


class LiveCallLimitError(ApiError):
    """Our own live-call counter reached its limit. Raised BEFORE any request is sent."""


class OfflineError(GnaniError):
    """Offline demo mode: the network is deliberately off."""
