from pydantic import BaseModel

from app.common.schemas import UtcDatetime


class AuditItem(BaseModel):
    """Words made for reading. What was stored with the entry is never sent as it is."""

    id: int
    created_at: UtcDatetime
    # None: the website or an import, not a person
    administrator: str | None
    action: str
    module: str
    detail: str


class AuditPage(BaseModel):

    items: list[AuditItem]
    total: int
    page: int
    page_size: int


class FilterChoice(BaseModel):

    value: str
    label: str


class AuditFilters(BaseModel):

    modules: list[FilterChoice]
    actions: list[FilterChoice]
    administrators: list[FilterChoice]
