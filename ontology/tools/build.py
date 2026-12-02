"""Build ontology/news-ontology.owl from the Turtle sources in ontology/src.

    python ontology/tools/build.py            # refuses to overwrite edits made in Protege
    python ontology/tools/build.py --force    # overwrite anyway

The sources are merged with rdflib, then re-saved through owlready2 so that the
RDF/XML layout looks like a file saved by Protege. Finally the result is parsed
again and compared with the sources (the graphs must be isomorphic).
"""
import sys
import tempfile
import warnings
from pathlib import Path

from rdflib import Graph, Literal, XSD
from rdflib.compare import isomorphic

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
OUT = ROOT / "news-ontology.owl"


def file_url(path: Path) -> str:
    return "file://" + str(path).replace("\\", "/")


def load_sources() -> Graph:
    g = Graph()
    for ttl in sorted(SRC_DIR.glob("*.ttl")):
        g.parse(ttl, format="turtle")
    return g


def normalise(graph: Graph) -> Graph:
    """owlready2 writes plain literals as xsd:string; treat both forms as equal."""
    n = Graph()
    for s, p, o in graph:
        if isinstance(o, Literal) and o.datatype is None and o.language is None:
            o = Literal(str(o), datatype=XSD.string)
        n.add((s, p, o))
    return n


def build(force: bool = False) -> Graph:
    from owlready2 import World

    src = load_sources()
    if OUT.exists() and not force:
        newest_source = max(p.stat().st_mtime for p in SRC_DIR.glob("*.ttl"))
        if OUT.stat().st_mtime > newest_source and not isomorphic(
                normalise(src), normalise(Graph().parse(OUT, format="xml"))):
            sys.exit(f"STOP: {OUT.name} was changed after the last build (for example in Protege), so building "
                     "from ontology/src would throw those changes away. Move the edits into ontology/src/*.ttl, "
                     "or run with --force to overwrite the .owl file.")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_owl = Path(tmp) / "merged.owl"
        src.serialize(destination=str(tmp_owl), format="xml", encoding="utf-8")
        world = World()
        world.get_ontology(file_url(tmp_owl)).load().save(file=str(OUT), format="rdfxml")
        world.close()

    out = Graph().parse(OUT, format="xml")
    same = isomorphic(normalise(src), normalise(out))
    print(f"built {OUT.name}: {len(src)} source triples, {len(out)} in .owl, identical: {same}")
    if not same:
        sys.exit("ERROR: the .owl file does not match the Turtle sources")
    return out


if __name__ == "__main__":
    build(force="--force" in sys.argv)
