import os
from pathlib import Path
from typing import Dict


def resolver_ambiente_tex() -> Dict[str, str]:
    """Garante que os diretórios do Scoop, MiKTeX e Pandoc estejam no PATH do processo atual."""
    env = os.environ.copy()
    home = Path.home()
    extra_dirs = [
        home / "scoop" / "shims",
        home / "scoop" / "apps" / "miktex" / "current" / "texmfs" / "install" / "miktex" / "bin" / "x64",
        home / "AppData" / "Local" / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64",
        home / "AppData" / "Local" / "Pandoc",
    ]
    current_path = env.get("PATH", "")
    for d in extra_dirs:
        if d.exists() and str(d) not in current_path:
            current_path = f"{d}{os.pathsep}{current_path}"
    env["PATH"] = current_path
    return env
