"""Domain-level errors mapped to HTTP responses in routers."""


class NotFoundError(Exception):
    """Resource does not exist (404)."""


class BadRequestError(Exception):
    """Client error such as inactive target (400)."""
