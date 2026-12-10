import contextlib as cl
import dataclasses as dt
import typing as t

from .abc import ParamsProvider, ParamsProviderFactory
from .enums import DialectType, ParamsStyle
from .params import StaticFactory, params_style_factory
from .register import resolve_compiler


def create_compiler(dialect_type: DialectType, params_style: ParamsStyle) -> "Compiler":
    """
    Create a Compiler instance for the given dialect and parameter style.

    :param dialect_type: The SQL dialect to compile for
    :param params_style: The parameter placeholder style
    :returns: A configured Compiler instance
    """
    params_factory = params_style_factory(params_style)
    return Compiler(dialect_type=dialect_type, params_factory=params_factory)


class Compiler:
    """
    Compiles SQL query nodes into SQL strings with parameter placeholders.

    The Compiler uses a visitor pattern to traverse AST nodes and produce
    SQL strings compatible with the target database dialect.
    """

    def __init__(self, dialect_type: DialectType, params_factory: ParamsProviderFactory):
        """
        Initialize the Compiler.

        :param dialect_type: The SQL dialect to compile for
        :param params_factory: Factory for creating parameter placeholder providers
        """
        self._dialect_type = dialect_type
        self._params_factory = params_factory
        # Resolved visitors cached per node class. The Compiler is long-lived
        # and bound to a single dialect, so a miss only happens once per class.
        # Keyed by type (identity hash) instead of (type, DialectType): hashing
        # an Enum is expensive (it hashes by name string) and this lookup is
        # the hottest operation in the whole compile path.
        self._dispatch: dict[type, t.Callable[..., None]] = {}
        # Static param styles ("?", "%s") yield the same placeholder every
        # time; skip the iterator machinery for them.
        self._static_param = (
            params_factory.value if isinstance(params_factory, StaticFactory) else None
        )

    def compile(self, node: t.Any) -> tuple[str, tuple[t.Any, ...]]:
        """
        Compile a query node into SQL string and parameters.

        :param node: The query node to compile
        :returns: A tuple of (SQL string, parameters tuple)
        :raises TypeError: If node is a string
        """
        compile_method = getattr(node, "compile", None)
        if compile_method and callable(compile_method):
            return compile_method(self)  # type: ignore[no-any-return]

        params_provider = self._params_factory.create()
        visitor = BufferNodeVisitor(
            self._dialect_type, params_provider, self._dispatch, self._static_param
        )
        if isinstance(node, str):
            raise TypeError(f"unexpected string {node!r}")

        visitor.visit(node)
        return visitor.finish()


def is_namedtuple(obj: t.Any) -> bool:
    """
    Check if an object is a namedtuple.

    :param obj: The object to check
    :returns: True if obj is a namedtuple, False otherwise
    """
    return isinstance(obj, tuple) and hasattr(obj, "_fields")


def get_node_name(node: t.Any) -> str:
    """
    Get the class name of a node for debugging/display purposes.

    :param node: The node to get the name for
    :returns: The class name of the node
    """
    obj: t.Any = node
    if dt.is_dataclass(obj) or is_namedtuple(obj):
        return str(obj.__class__.__name__)
    return type(node).__name__


class IVisitorContext(t.Protocol):
    """
    Protocol defining the interface for node visitors.

    Visitors traverse SQL AST nodes and build SQL strings.
    """

    def traverse(self, node: t.Any, *, sep: str | None = None) -> None:
        """Traverse a node or list of nodes."""

    def state(self, name: str) -> cl.AbstractContextManager[None]:
        """Enter a named state context."""

    def fill(self, text: str = "") -> None:
        """Write text with preceding space if output is not empty."""

    def write(self, text: str) -> None:
        """Write text to the output buffer."""


class _StateContext:
    """Lightweight named-state context for the visitor.

    Avoids the ``@contextmanager`` generator overhead in the hot path.
    """

    __slots__ = ("_name", "_visitor")

    def __init__(self, visitor: "BufferNodeVisitor", name: str) -> None:
        self._visitor = visitor
        self._name = name

    def __enter__(self) -> None:
        self._visitor._states.append(self._name)

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self._visitor._states.pop()


class BufferNodeVisitor(IVisitorContext):
    """
    Visitor that builds SQL strings by traversing AST nodes.

    This visitor accumulates SQL text in a buffer and tracks parameter
    placeholders for later binding.
    """

    def __init__(
        self,
        dialect_type: DialectType,
        params_provider: ParamsProvider,
        dispatch: dict[type, t.Callable[..., None]] | None = None,
        static_param: str | None = None,
    ):
        """
        Initialize the visitor.

        :param dialect_type: The SQL dialect being compiled for
        :param params_provider: Iterator yielding parameter placeholders
        :param dispatch: Shared visitor dispatch cache (keyed by node class)
        :param static_param: Constant placeholder for static param styles, if any
        """
        self._dialect_type = dialect_type
        self._params_provider = params_provider
        self._dispatch = dispatch if dispatch is not None else {}
        self._static_param = static_param
        self._source: list[str] = []
        self._indent = 0
        self._states: list[str] = []
        self.params: list[t.Any] = []

    def visit(self, node: t.Any) -> None:
        """
        Visit and traverse a node.

        :param node: The node to visit
        """
        self.traverse(node)

    def _visit(self, node: t.Any) -> None:
        """
        Internal method to find and invoke the appropriate visitor.

        :param node: The node to visit
        :raises NotImplementedError: If no visitor is found for the node type
        """
        cls = node.__class__
        visitor = self._dispatch.get(cls)
        if visitor is None:
            visitor = self._resolve_visitor(cls, node)
        visitor(self, node)

    def _resolve_visitor(self, cls: type, node: t.Any) -> t.Callable[..., None]:
        """Resolve (once per class) and cache the visitor for ``cls``."""
        visitor = resolve_compiler(cls, self._dialect_type)
        if visitor is None:
            raise NotImplementedError(
                f"no visitor {node!r} {[f'visit_{b.__name__}' for b in cls.__mro__[:-1]]}"
            )
        self._dispatch[cls] = visitor
        return visitor

    def state(self, name: str) -> cl.AbstractContextManager[None]:
        """
        Enter a named state context.

        :param name: The name of the state
        """
        return _StateContext(self, name)

    def is_state(self, name: str) -> bool:
        """
        Check if a state is currently active.

        :param name: The state name to check
        :returns: True if the state is active
        """
        return name in self._states

    def fill(self, text: str = "") -> None:
        """
        Write text with preceding space if output is not empty.

        :param text: The text to write
        """
        if self._source:
            text = " " + text
        self._source.append(text + " ")

    def write(self, text: str) -> None:
        """
        Write text to the output buffer.

        :param text: The text to write
        """
        self._source.append(text)

    def traverse(self, node: t.Any, *, sep: str | None = None) -> None:
        """
        Traverse a node or list of nodes.

        ``None`` nodes are compiled as NULL parameter placeholders, including
        inside lists (e.g. INSERT VALUES) and assignments.

        :param node: The node or list of nodes to traverse
        :param sep: Optional separator string between nodes in a list
        """
        if isinstance(node, list):
            if not node:
                return
            if sep is None:
                for n in node:
                    if isinstance(n, list):
                        self.traverse(n)
                    else:
                        self._visit(n)
            else:
                for i, n in enumerate(node):
                    if i:
                        self.write(sep)
                    if isinstance(n, list):
                        self.traverse(n)
                    else:
                        self._visit(n)
        else:
            self._visit(node)

    def next_param(self) -> str:
        """
        Get the next parameter placeholder.

        :returns: The next parameter placeholder string
        """
        if self._static_param is not None:
            return self._static_param
        return next(self._params_provider)

    def finish(self) -> tuple[str, tuple[t.Any, ...]]:
        """
        Finalize and return the compiled SQL.

        :returns: A tuple of (SQL string, parameters tuple)
        """
        return "".join(self._source).strip(), tuple(self.params)
