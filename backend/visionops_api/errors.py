"""One error shape for the whole API. Messages are safe to show to users."""


class Problem(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def not_built(what: str) -> Problem:
    return Problem(503, "not_available", f"{what} is not built yet, so this action is not available.")
