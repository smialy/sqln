from datetime import date, datetime, time
from typing import Annotated

AutoIdField = Annotated[int, "AutoIdField"]
IntField = Annotated[int, "IntField"]
SmallIntField = Annotated[int, "SmallIntField"]
BigIntField = Annotated[int, "BigIntField"]
FloatField = Annotated[float, "FloatField"]
DecimalField = Annotated[float, "DecimalField"]
TextField = Annotated[str, "TextField"]
BooleanField = Annotated[bool, "BooleanField"]
ForeignKeyField = Annotated[int, "ForeignKeyField"]
BlobField = Annotated[bytes, "BlobField"]
DateField = Annotated[date, "DateField"]
DateTimeField = Annotated[datetime, "DateTimeField"]
TimeField = Annotated[time, "TimeField"]
