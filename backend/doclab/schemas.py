from typing import Literal

from pydantic import BaseModel, Field, StrictInt


class FolderInput(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class DocumentInput(BaseModel):
    name: str | None = Field(default=None, max_length=180)
    favorite: bool | None = None
    folder_id: str | None = None
    tags: list[str] | None = Field(default=None, max_length=12)


class TaskInput(BaseModel):
    operation: Literal["merge", "split", "rotate", "extract", "text", "markdown", "png"]
    documents: list[str] = Field(min_length=1, max_length=10)
    ranges: str = Field(default="", max_length=256)
    angle: Literal[90, 180, 270] = 90
    page_numbers: list[StrictInt] | None = Field(default=None, min_length=1, max_length=500)
    output_name: str | None = Field(default=None, max_length=180)
