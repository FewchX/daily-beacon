"""Check ontology/news-ontology.owl against the assignment requirements.

    python ontology/tools/check_requirements.py          # build + full check
    python ontology/tools/check_requirements.py --fast   # skip the reasoner
    (--force is passed on to build.py)

Prints every requirement with PASS/FAIL, the reasoner's inferences, the
negative tests (deliberate mistakes that must make the ontology inconsistent)
and the results of the SPARQL queries in ontology/sparql-queries.txt.
Exits with code 1 if any check fails.
"""
import re
import sys
import warnings
from pathlib import Path

from rdflib import BNode, Graph, Literal, OWL, RDF, RDFS, URIRef

from build import OUT, ROOT, build, file_url
from reasoner import setup_reasoner

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")

SPARQL = ROOT / "sparql-queries.txt"
NS = "http://www.semanticweb.org/student/ontologies/2026/9/news-ontology#"
CYRILLIC = re.compile(r"[Ѐ-ӿ]")

failures: list[str] = []


def short(x) -> str:
    return str(x).replace(NS, "")


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f": {detail}" if detail else ""))
    if not ok:
        failures.append(name)


def restriction_kinds(g: Graph, node, seen=None) -> set[str]:
    """All restriction kinds (some/only/value/exactly/min/max) inside a class expression."""
    seen = seen if seen is not None else set()
    if node in seen or not isinstance(node, BNode):
        return set()
    seen.add(node)
    kinds = set()
    if (node, RDF.type, OWL.Restriction) in g:
        for p, k in [(OWL.someValuesFrom, "some"), (OWL.allValuesFrom, "only"), (OWL.hasValue, "value"),
                     (OWL.qualifiedCardinality, "exactly"), (OWL.cardinality, "exactly"),
                     (OWL.minQualifiedCardinality, "min"), (OWL.minCardinality, "min"),
                     (OWL.maxQualifiedCardinality, "max"), (OWL.maxCardinality, "max")]:
            if (node, p, None) in g:
                kinds.add(k)
    for _, _, o in g.triples((node, None, None)):
        kinds |= restriction_kinds(g, o, seen)
    return kinds


def static_checks(g: Graph) -> None:
    text = OUT.read_text(encoding="utf-8")
    classes = sorted(c for c in g.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef))
    oprops = sorted(g.subjects(RDF.type, OWL.ObjectProperty))
    dprops = sorted(g.subjects(RDF.type, OWL.DatatypeProperty))
    inds = sorted(g.subjects(RDF.type, OWL.NamedIndividual))

    print("\n=== REQUIREMENTS ===")
    check("1. at least 30 classes", len(classes) >= 30, str(len(classes)))
    inverse_pairs = len(list(g.triples((None, OWL.inverseOf, None))))
    check("2. at least 10 object properties", len(oprops) >= 10,
          f"{len(oprops)} ({inverse_pairs} inverseOf pairs)")
    chars = {}
    for t in (OWL.FunctionalProperty, OWL.InverseFunctionalProperty, OWL.SymmetricProperty,
              OWL.AsymmetricProperty, OWL.TransitiveProperty, OWL.ReflexiveProperty, OWL.IrreflexiveProperty):
        found = sorted(short(x) for x in g.subjects(RDF.type, t))
        if found:
            chars[short(t).split("#")[-1]] = found
    check("3. at least one property characteristic", bool(chars),
          "; ".join(f"{k}: {', '.join(v)}" for k, v in chars.items()))
    check("4. at least 2 datatype properties", len(dprops) >= 2, str(len(dprops)))

    all_kinds, missing = set(), []
    for c in classes:
        kinds = set()
        for p in (RDFS.subClassOf, OWL.equivalentClass):
            for o in g.objects(c, p):
                kinds |= restriction_kinds(g, o)
        all_kinds |= kinds
        if not kinds:
            missing.append(short(c))
    check("6. every class has a restriction", not missing,
          f"missing: {missing}" if missing else f"kinds used: {', '.join(sorted(all_kinds))}")
    no_range = [short(p) for p in oprops + dprops if (p, RDFS.range, None) not in g]
    no_domain = [short(p) for p in oprops + dprops if (p, RDFS.domain, None) not in g]
    check("7. every property has a range", not no_range, f"missing: {no_range}" if no_range else "")
    check("   every property has a domain (extra)", not no_domain, f"missing: {no_domain}" if no_domain else "")
    check("8. at least 20 individuals", len(inds) >= 20, str(len(inds)))

    print("\n=== DATA QUALITY ===")
    cyr = CYRILLIC.findall(text)
    check("no Cyrillic in the .owl file", not cyr, f"{len(cyr)} characters" if cyr else "")
    langs = sorted(set(re.findall(r'xml:lang="([^"]+)"', text)))
    check("only English language tags", langs in ([], ["en"]), str(langs))
    pubs = set(g.query(f"""SELECT ?p WHERE {{
        ?p a ?t . ?t <{RDFS.subClassOf}>* <{NS}Publication> . FILTER(isIRI(?p)) }}"""))
    pubs = sorted({r[0] for r in pubs if (r[0], RDF.type, OWL.NamedIndividual) in g})
    check("publications", len(pubs) >= 40, str(len(pubs)))
    for prop in ("title", "summary", "body", "publicationDate", "hasAuthor", "hasCategory", "publishedOn"):
        lacking = [short(p) for p in pubs if (p, URIRef(NS + prop), None) not in g]
        check(f"every publication has {prop}", not lacking, f"missing: {lacking}" if lacking else "")
    words = [len(str(o).split()) for p in pubs for o in g.objects(p, URIRef(NS + "body"))]
    print(f"  body length in words: min {min(words)}, max {max(words)}, total {sum(words)}")


def load_world():
    from owlready2 import World
    w = World()
    return w, w.get_ontology(file_url(OUT)).load()


def reasoning_checks() -> None:
    from owlready2 import OwlReadyInconsistentOntologyError, Thing, sync_reasoner
    setup_reasoner()

    w, o = load_world()
    before = {c.name: {d.name for d in c.descendants()} for c in o.classes()}
    with o:
        class Q_Emily(Thing):
            equivalent_to = [o.Publication & o.hasAuthor.value(o.Emily_Clarke)]

        class Q_Manchester(Thing):
            equivalent_to = [o.Publication & o.aboutEvent.some(o.tookPlaceIn.value(o.Manchester))]

        class Q_TechLong(Thing):
            equivalent_to = [o.LongRead & o.TechNews]

        try:
            sync_reasoner(w, infer_property_values=True, debug=0)
            consistent = True
        except OwlReadyInconsistentOntologyError:
            consistent = False

    print("\n=== REASONER (HermiT) ===")
    check("ontology is consistent", consistent)
    if not consistent:
        return
    bad = list(w.inconsistent_classes())
    check("no unsatisfiable classes", not bad, str(bad) if bad else "")
    gained = {}
    for c in o.classes():
        if c.name.startswith("Q_"):
            continue
        new = {d.name for d in c.descendants()} - before.get(c.name, set())
        new = {n for n in new if not n.startswith("Q_")}
        if new:
            gained[c.name] = sorted(new)
    check("5. at least 2 classes get inferred subclasses", len(gained) >= 2,
          "; ".join(f"{k} <- {', '.join(v)}" for k, v in gained.items()))

    print("\n=== INFERRED INDIVIDUALS ===")
    for n in ["BreakingNews", "PopularPublication", "LongRead", "Multimedia", "SportNews", "PoliticsNews",
              "BusinessNews", "TechNews", "CultureNews", "ScienceNews", "SocietyNews", "Author", "Newsmaker"]:
        names = sorted(i.name for i in o[n].instances())
        print(f"  {n} ({len(names)}): {', '.join(names)}")
    print("  Manchester locatedIn:", sorted(x.name for x in o.Manchester.locatedIn))
    print("  news_001 relatedTo:", sorted(x.name for x in o.news_001.relatedTo))
    print("  PressLine isSourceOf:", sorted(x.name for x in o.PressLine.isSourceOf))
    for q in (Q_Emily, Q_Manchester, Q_TechLong):
        print(f"  DL query {q.name}: {sorted(i.name for i in q.instances())}")

    print("\n=== NEGATIVE TESTS (each mistake must be caught) ===")

    def negative(name, mutate):
        w, o = load_world()
        with o:
            mutate(o)
            try:
                sync_reasoner(w, debug=0)
                caught = False
            except OwlReadyInconsistentOntologyError:
                caught = True
        check(name, caught, "inconsistent, as expected" if caught else "NOT caught")

    def photo_duration(o):
        o.photo_001.durationSeconds = 30

    def short_analysis(o):
        o.news_003.readingTimeMinutes = 4

    negative("news_001 gets a second section", lambda o: o.news_001.hasCategory.append(o.Politics))
    negative("photo report news_004 gets a video", lambda o: o.news_004.hasMedia.append(o.video_001))
    negative("Manchester is also a Country", lambda o: o.Manchester.is_a.append(o.Country))
    negative("photo_001 gets a duration", photo_duration)
    negative("analysis news_003 takes 4 minutes to read", short_analysis)


def sparql_checks(g: Graph) -> None:
    print("\n=== SPARQL (bonus) ===")
    raw = SPARQL.read_text(encoding="utf-8")
    chunks = re.split(r"\n# -{20,}\n(?=# Query)", raw)[1:]
    for ch in chunks:
        header = ch.splitlines()[0]
        query = "\n".join(line for line in ch.splitlines() if not line.lstrip().startswith("#"))
        rows = list(g.query(query))
        print(f"{header}  ->  {len(rows)} rows")
        for r in rows[:12]:
            print("    ", " | ".join(short(v) for v in r))
        if len(rows) > 12:
            print(f"     ... and {len(rows) - 12} more")
    check("at least 3 SPARQL queries", len(chunks) >= 3, str(len(chunks)))


if __name__ == "__main__":
    graph = build(force="--force" in sys.argv)
    static_checks(graph)
    if "--fast" not in sys.argv:
        reasoning_checks()
    sparql_checks(graph)
    print("\n" + ("ALL CHECKS PASSED" if not failures else f"FAILED: {failures}"))
    sys.exit(1 if failures else 0)
