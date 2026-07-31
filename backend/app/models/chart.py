from typing import Literal, List, Dict, Any, Optional, Union
from pydantic import BaseModel, field_validator


class ChartDetails(BaseModel):
    """Chart configuration details."""
    type: Literal["bar", "line", "pie", "area", "scatter"]
    x: str                               # column for X‑axis / categories
    y: Union[str, List[str]]            # either a single column name or a list of column names
    series: Optional[str] = None         # optional grouping column
    title: str                           # title of the chart

    @field_validator("y")
    def ensure_y_is_str_or_list(cls, v):
        if isinstance(v, str):
            return v
        if isinstance(v, list) and all(isinstance(item, str) for item in v):
            return v
        raise ValueError("y must be a string or a list of strings")


class ChartConfig(BaseModel):
    """Strict schema for the JSON that the LLM must return."""
    type: Literal["table", "chart"]
    chart: Optional[ChartDetails] = None
    description: str

    @field_validator("chart", mode="before")
    def validate_chart_presence(cls, v, info):
        config_type = info.data.get("type")
        if config_type == "chart" and v is None:
            raise ValueError("chart must be provided when type is 'chart'")
        if config_type == "table" and v is not None:
            raise ValueError("chart must not be provided when type is 'table'")
        return v
