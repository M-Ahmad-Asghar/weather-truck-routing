"""Provider errors: kept separate from validation and policy errors."""


class ProviderError(Exception):
    """An upstream service failed or returned something unusable."""

    def __init__(self, provider: str, message: str, *, status: int | None = None) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.message = message
        self.status = status
