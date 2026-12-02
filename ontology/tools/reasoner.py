"""Make owlready2's bundled HermiT reasoner work on this machine.

Two problems are handled here:
  * Java 8 on Windows cannot load a classpath containing non-ASCII characters
    (the project lives in a folder named in Cyrillic), so HermiT is copied once
    into the system temp folder and owlready2 is pointed at the copy;
  * 32-bit Java cannot reserve owlready2's default 2000 MB heap, so 1000 MB is used.
"""
import os
import shutil
import tempfile
from pathlib import Path

JAVA_MEMORY_MB = 1000


def setup_reasoner() -> None:
    import owlready2.reasoning as reasoning

    reasoning.JAVA_MEMORY = JAVA_MEMORY_MB
    hermit = Path(reasoning.__file__).parent / "hermit"
    if str(hermit).isascii():
        return
    copy = Path(tempfile.gettempdir()) / "owlready2_hermit"
    if not (copy / "HermiT.jar").exists():
        shutil.copytree(hermit, copy, dirs_exist_ok=True)
    reasoning._HERMIT_CLASSPATH = os.pathsep.join([str(copy), str(copy / "HermiT.jar")])
