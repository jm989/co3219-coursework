"""PostgreSQL-compatible input strings."""
from typing import Annotated
from pydantic import AfterValidator, StringConstraints


def reject_nul(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL characters are not supported")
    return value


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Text must not be blank")
    return value


DatabaseText = Annotated[str, AfterValidator(reject_nul)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1),
                      AfterValidator(reject_nul)]
# Result/identity strings retain their exact whitespace for duplicate comparison.
NonblankText = Annotated[str, AfterValidator(reject_nul), AfterValidator(nonblank)]
