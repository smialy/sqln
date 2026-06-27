import contextvars
import typing as t

from .compiler import Compiler, create_compiler
from .enums import DialectType, ParamsStyle

current_compiler: contextvars.ContextVar[Compiler | None] = contextvars.ContextVar(
    "current_compiler", default=None
)

_DEFAULT_COMPILER = create_compiler(DialectType.BASIC, ParamsStyle.QMARK)


def get_current_compiler() -> Compiler:
    compiler = current_compiler.get()
    return compiler if compiler is not None else _DEFAULT_COMPILER


class DialectContext:
    """
    Binds the dialect compiler for the duration of a ``with`` block.

    One instance is shared by every ``acquire()`` of an engine, so the
    token stack cannot live on the instance: concurrent tasks entering
    the same context would pop each other's tokens (and reset them in
    the wrong execution context). Instead the stack is kept in a
    ``ContextVar`` — each task (execution context) gets its own stack,
    and nested acquisitions inside one task stay correctly paired.
    """

    def __init__(self, dialect_type: DialectType, params_style: ParamsStyle) -> None:
        self._compiler = create_compiler(dialect_type, params_style)
        self._tokens: contextvars.ContextVar[list[t.Any] | None] = contextvars.ContextVar(
            "dialect_context_tokens", default=None
        )

    def __enter__(self) -> None:
        # copy-on-write: a plain default list would be shared by every
        # context created after the first ``set`` (copies keep references)
        stack = list(self._tokens.get() or ())
        stack.append(current_compiler.set(self._compiler))
        self._tokens.set(stack)

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        stack = self._tokens.get() or []
        token = stack.pop()
        self._tokens.set(stack)
        current_compiler.reset(token)
