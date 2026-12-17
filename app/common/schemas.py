from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


# Columns hold naive UTC; responses carry an explicit offset.
UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]
