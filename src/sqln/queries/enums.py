from enum import Enum


class Order(Enum):
    ASC = "ASC"
    DESC = "DESC"


class DialectType(Enum):
    BASIC = "basic"
    POSTGRES = "psql"
    SQLITE = "sqlite"


class ParamsStyle(Enum):
    NUMERIC = "numeric"  # :1,:2,:3
    HOLDER = "holder"  # $1, $2, $3
    FORMAT = "format"  # %s, %s, %s
    QMARK = "qmark"  # ?, ?, ?


class JoinType(Enum):
    LEFT = "left"
