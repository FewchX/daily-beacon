"""Load the ontology and add the facts a reasoner can infer from it.

Inference happens in two steps:
  1. HermiT (OWL 2 DL reasoner, via owlready2) classifies the ontology: new
     subclass axioms (Journalist ⊑ Author) and new types of individuals
     (news_001 is a BreakingNews and a PopularPublication).
  2. Simple rules spell out what owlready2 keeps only implicitly: inverse
     properties (hasAuthor -> isAuthorOf), symmetric and transitive properties,
     sub-properties (hasInterviewee -> mentions) and every superclass of each
     individual (a Journalist is also MediaStaff, Author and Person).

The result is cached in backend/data/inferred.ttl together with the SHA-256 of
the .owl file, so HermiT only runs again after the ontology changes. With the
cache in place the backend does not need Java at all.
"""
import hashlib
import logging
import os
import shutil
import tempfile
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph, URIRef

from .config import INFERRED_FILE, NS, ONTOLOGY_FILE

log = logging.getLogger(__name__)

HASH_PREFIX = "# source-sha256: "
JAVA_MEMORY_MB = 1000  # 32-bit Java 8 cannot reserve owlready2's default 2000 MB


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_graphs(owl_file: Path = ONTOLOGY_FILE, cache_file: Path = INFERRED_FILE) -> tuple[Graph, Graph]:
    """Return (asserted, inferred) graphs; `inferred` holds only the new triples."""
    asserted = Graph().parse(owl_file, format="xml")
    digest = sha256(owl_file)

    cached = _read_cache(cache_file, digest)
    if cached is not None:
        log.info("inferred facts loaded from %s (%d triples)", cache_file.name, len(cached))
        return asserted, cached

    try:
        hermit = run_hermit(owl_file)
        hermit_ok = True
    except Exception as exc:  # Java missing, wrong version, ...
        log.warning("HermiT could not run (%s); only rule-based inferences are available", exc)
        hermit, hermit_ok = Graph(), False

    inferred = expand(asserted, hermit)
    if hermit_ok:
        _write_cache(cache_file, inferred, digest)
    log.info("inferred %d new triples", len(inferred))
    return asserted, inferred


def run_hermit(owl_file: Path) -> Graph:
    from owlready2 import World, sync_reasoner

    _setup_hermit()
    world = World()
    try:
        world.get_ontology("file://" + str(owl_file).replace("\\", "/")).load()
        sync_reasoner(world, infer_property_values=True, debug=0)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "inferred.nt"
            world.get_ontology("http://inferrences/").save(file=str(out), format="ntriples")
            return Graph().parse(out, format="nt")
    finally:
        world.close()


def _setup_hermit() -> None:
    """Java 8 on Windows cannot read a classpath with Cyrillic letters in it."""
    import owlready2.reasoning as reasoning

    reasoning.JAVA_MEMORY = JAVA_MEMORY_MB
    hermit = Path(reasoning.__file__).parent / "hermit"
    if str(hermit).isascii():
        return
    copy = Path(tempfile.gettempdir()) / "owlready2_hermit"
    if not (copy / "HermiT.jar").exists():
        shutil.copytree(hermit, copy, dirs_exist_ok=True)
    reasoning._HERMIT_CLASSPATH = os.pathsep.join([str(copy), str(copy / "HermiT.jar")])


def expand(asserted: Graph, hermit: Graph) -> Graph:
    """Apply property and class-hierarchy rules until nothing new appears."""
    full = Graph()
    for t in asserted:
        full.add(t)
    for t in hermit:
        full.add(t)

    inverses = [(p, q) for p, q in full.subject_objects(OWL.inverseOf)]
    inverses += [(q, p) for p, q in inverses]
    symmetric = list(full.subjects(RDF.type, OWL.SymmetricProperty))
    transitive = list(full.subjects(RDF.type, OWL.TransitiveProperty))
    sub_props = [(p, q) for p, q in full.subject_objects(RDFS.subPropertyOf) if isinstance(q, URIRef)]

    while True:
        new = set()
        for p, q in inverses:
            new |= {(o, q, s) for s, o in full.subject_objects(p)}
        for p in symmetric:
            new |= {(o, p, s) for s, o in full.subject_objects(p)}
        for p, q in sub_props:
            new |= {(s, q, o) for s, o in full.subject_objects(p)}
        for p in transitive:
            for s in set(full.subjects(p)):
                new |= {(s, p, o) for o in full.transitive_objects(s, p) if o != s}
        for ind in set(full.subjects(RDF.type, OWL.NamedIndividual)):
            for cls in list(full.objects(ind, RDF.type)):
                if isinstance(cls, URIRef) and cls.startswith(NS):
                    new |= {(ind, RDF.type, sup) for sup in full.transitive_objects(cls, RDFS.subClassOf)
                            if isinstance(sup, URIRef) and sup.startswith(NS)}
        new = {t for t in new if t not in full}
        if not new:
            break
        for t in new:
            full.add(t)

    inferred = Graph()
    inferred.bind("", NS)
    for t in full:
        if t not in asserted:
            inferred.add(t)
    return inferred


def _read_cache(cache_file: Path, digest: str) -> Graph | None:
    if not cache_file.exists():
        return None
    with cache_file.open(encoding="utf-8") as f:
        first = f.readline().strip()
    if first != HASH_PREFIX + digest:
        return None
    return Graph().parse(cache_file, format="turtle")


def _write_cache(cache_file: Path, inferred: Graph, digest: str) -> None:
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    header = (HASH_PREFIX + digest + "\n"
              "# Facts inferred from ontology/news-ontology.owl by HermiT plus property rules.\n"
              "# Generated by backend/app/reasoning.py; deleted or outdated files are rebuilt on start.\n\n")
    cache_file.write_text(header + inferred.serialize(format="turtle"), encoding="utf-8")
