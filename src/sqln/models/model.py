from __future__ import annotations

import dataclasses as dc


@dc.dataclass(kw_only=True)
class Model:
    # __sqlmeta__: t.ClassVar[MetaInfo] = None
    #
    class SqlMeta:
        pass
