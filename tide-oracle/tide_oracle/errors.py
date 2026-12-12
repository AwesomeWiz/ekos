"""Error types shared by the oracle modules."""


class OracleInputError(ValueError):
    """A packet violates the AT01 packet v1 contract as the oracle understands it.

    `path` locates the offending value, for example ``packets[3].facts[0].tx_to``.
    Messages describe structure only and never echo fact payloads.
    """

    def __init__(self, path: str, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


class QueryBindingError(OracleInputError):
    """The packet query cannot be bound to a supported template.

    `code` follows proposed contract C-01: ``invalid_query`` for malformed input to
    a supported template, ``unsupported`` for an unknown template or version.
    """

    def __init__(self, path: str, code: str, message: str) -> None:
        if code not in ("invalid_query", "unsupported"):
            raise ValueError(f"unknown query binding code {code!r}")
        super().__init__(path, f"{code}: {message}")
        self.code = code
