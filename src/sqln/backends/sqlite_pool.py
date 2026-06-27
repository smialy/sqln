from __future__ import annotations

import asyncio
import contextlib as cl
import typing as t


class IPoolable(t.Protocol):
    """Minimal connection interface required by :class:`SqlitePool`."""

    async def close(self) -> None: ...


async def _close_quietly(conn: IPoolable) -> None:
    with cl.suppress(Exception):
        await conn.close()


class SqlitePool[TConn: IPoolable]:
    """
    Minimal bounded pool for embedded SQLite connections.

    Unlike a network-database pool it does no per-acquire validation
    (``SELECT 1``) and no connection recycling: a connection to a local
    file does not go stale. Idle connections are always reused before new
    ones are created, and ``maxsize`` is only a safety ceiling — a
    sequential workload never opens more than one connection.

    :meth:`acquire` hands out exclusive connections, which is what makes
    concurrent ``transaction()`` blocks safe: BEGIN/COMMIT of one holder
    can never interleave with another's on the same connection. With
    ``journal_mode=WAL`` enabled, extra connections give concurrent
    readers real parallelism while writes stay serialized database-wide.
    """

    def __init__(
        self,
        connection_factory: t.Callable[[], t.Awaitable[TConn]],
        *,
        maxsize: int = 5,
    ) -> None:
        """
        :param connection_factory: async callable producing a new connection
        :param maxsize: upper bound on simultaneously open connections
        """
        self._connection_factory = connection_factory
        self._maxsize = maxsize
        self._free: asyncio.Queue[TConn] = asyncio.Queue()
        self._size = 0
        self._closed = False
        self._create_lock = asyncio.Lock()
        self._terminate_tasks: set[asyncio.Task[None]] = set()

    def __len__(self) -> int:
        """Number of currently open connections."""
        return self._size

    async def _acquire(self) -> TConn:
        if self._closed:
            raise RuntimeError("Pool is closed")
        # Fast path: reuse an idle connection.
        try:
            return self._free.get_nowait()
        except asyncio.QueueEmpty:
            pass

        create = False
        async with self._create_lock:
            if self._size < self._maxsize:
                self._size += 1
                create = True
        if create:
            try:
                return await self._connection_factory()
            except BaseException:
                self._size -= 1
                raise

        # Pool is saturated: wait for a released connection.
        return await self._free.get()

    async def _release(self, conn: TConn) -> None:
        if self._closed:
            self._size -= 1
            await _close_quietly(conn)
        else:
            self._free.put_nowait(conn)

    @cl.asynccontextmanager
    async def acquire(self) -> t.AsyncGenerator[TConn, None]:
        """
        Acquire a connection, yielding it for the context duration.

        :returns: Async context manager producing a pooled connection
        """
        conn = await self._acquire()
        try:
            yield conn
        finally:
            await self._release(conn)

    async def close(self, timeout: float | None = None) -> None:
        """
        Close the pool, destroying idle connections.

        Connections still held by users are destroyed on release.
        Acquiring after close raises :class:`RuntimeError`.

        :param timeout: accepted for interface parity; local closes are fast
        """
        self._closed = True
        while True:
            try:
                conn = self._free.get_nowait()
            except asyncio.QueueEmpty:
                return
            self._size -= 1
            await _close_quietly(conn)

    def terminate(self) -> None:
        """
        Immediately abandon pooled connections without waiting.

        Idle connections are closed in fire-and-forget tasks; connections
        still in use are closed by their holders on release.
        """
        self._closed = True
        loop = asyncio.get_running_loop()
        while True:
            try:
                conn = self._free.get_nowait()
            except asyncio.QueueEmpty:
                break
            self._size -= 1
            task = loop.create_task(_close_quietly(conn))
            self._terminate_tasks.add(task)
            task.add_done_callback(self._terminate_tasks.discard)
