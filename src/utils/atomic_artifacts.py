import os
import tempfile
from pathlib import Path
from typing import Callable, Optional


def caminho_temporario_irmao(target: Path, suffix: Optional[str] = None) -> Path:
    fd, name = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=suffix or ".tmp",
        dir=target.parent,
    )
    os.close(fd)
    return Path(name)


def substituir_artefato_atomico(target: Path, writer: Callable[[Path], None], suffix: Optional[str] = None) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = caminho_temporario_irmao(target, suffix=suffix)
    try:
        writer(temporary)
        os.replace(temporary, target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return target
