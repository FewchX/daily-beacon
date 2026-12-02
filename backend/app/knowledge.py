"""Read the knowledge graph (asserted + inferred facts) and shape it as JSON for the website."""
import re

from rdflib import OWL, RDF, RDFS, XSD, BNode, Graph, Literal, URIRef
from rdflib.collection import Collection

from .config import NS

ID_PATTERN = re.compile(r"^[A-Za-z0-9_]+$")

SECTION_ORDER = ["Politics", "Business", "Sport", "Technology", "Culture", "Science", "Society"]
PUBLICATION_KINDS = ["NewsArticle", "Interview", "Analysis", "OpinionColumn", "PhotoReport", "VideoReport", "Podcast"]
FLAGS = {"breaking": "BreakingNews", "popular": "PopularPublication",
         "longRead": "LongRead", "multimedia": "Multimedia"}
# what kind of page an entity gets in the frontend
ENTITY_KINDS = [("Publication", "news"), ("Person", "person"), ("Organisation", "organisation"),
                ("Event", "event"), ("Location", "place"), ("Category", "section"), ("Tag", "tag"),
                ("MediaFile", "media"), ("Comment", "comment")]


def local(uri) -> str:
    return str(uri)[len(str(NS)):] if str(uri).startswith(str(NS)) else str(uri)


class NewsGraph:
    def __init__(self, asserted: Graph, inferred: Graph):
        self.asserted = asserted
        self.inferred = inferred
        self.g = Graph()
        self.g.bind("", NS)
        for t in asserted:
            self.g.add(t)
        for t in inferred:
            self.g.add(t)

    # ------------------------------------------------------------------ basics

    def uri(self, entity_id: str) -> URIRef | None:
        if not ID_PATTERN.match(entity_id or ""):
            return None
        u = NS[entity_id]
        return u if (u, RDF.type, None) in self.g else None

    def is_a(self, x, cls: str) -> bool:
        return (x, RDF.type, NS[cls]) in self.g

    def value(self, x, prop: str):
        v = self.g.value(x, NS[prop])
        return v.toPython() if isinstance(v, Literal) else v

    def objects(self, x, prop: str) -> list:
        return sorted(set(self.g.objects(x, NS[prop])), key=str)

    def subjects(self, prop: str, x) -> list:
        return sorted(set(self.g.subjects(NS[prop], x)), key=str)

    def label(self, x) -> str:
        for prop in (NS.fullName, NS.title):
            v = self.g.value(x, prop)
            if v is not None:
                return str(v)
        labels = list(self.g.objects(x, RDFS.label))
        for lab in labels:
            if getattr(lab, "language", None) == "en":
                return str(lab)
        return str(labels[0]) if labels else local(x)

    def comment(self, x) -> str | None:
        v = self.g.value(x, RDFS.comment)
        return str(v) if v is not None else None

    def kind(self, x) -> str:
        for cls, kind in ENTITY_KINDS:
            if self.is_a(x, cls):
                return kind
        return "other"

    def asserted_types(self, x) -> list[URIRef]:
        return sorted({t for t in self.asserted.objects(x, RDF.type)
                       if isinstance(t, URIRef) and str(t).startswith(str(NS))}, key=str)

    def type_label(self, x) -> str:
        types = self.asserted_types(x)
        return self.label(types[0]) if types else ""

    def reasoner_types(self, x) -> list[dict]:
        """Classes of x that are neither asserted nor plain superclasses of asserted ones."""
        asserted = set(self.asserted_types(x))
        hierarchy = set()
        for t in asserted:
            hierarchy |= set(self.asserted.transitive_objects(t, RDFS.subClassOf))
        found = {t for t in self.g.objects(x, RDF.type)
                 if isinstance(t, URIRef) and str(t).startswith(str(NS)) and t not in hierarchy}
        return [{"id": local(t), "label": self.label(t)} for t in sorted(found, key=str)]

    def ref(self, x) -> dict | None:
        if x is None:
            return None
        return {"id": local(x), "label": self.label(x), "kind": self.kind(x), "type": self.type_label(x)}

    def refs(self, xs) -> list[dict]:
        return sorted((self.ref(x) for x in xs), key=lambda r: r["label"])

    def place_chain(self, place) -> list[dict]:
        """Manchester -> Greater Manchester -> United Kingdom (follows asserted locatedIn)."""
        chain, current = [], place
        while current is not None and len(chain) < 10:
            chain.append(self.ref(current))
            current = self.asserted.value(current, NS.locatedIn)
        return chain

    # ------------------------------------------------------------ publications

    def publications(self) -> list[URIRef]:
        pubs = [p for p in self.g.subjects(RDF.type, NS.Publication) if isinstance(p, URIRef)]
        return sorted(pubs, key=lambda p: str(self.g.value(p, NS.publicationDate)), reverse=True)

    def publication_kind(self, p) -> str:
        for k in PUBLICATION_KINDS:
            if (p, RDF.type, NS[k]) in self.asserted:
                return k
        return "Publication"

    def card(self, p) -> dict:
        kind = self.publication_kind(p)
        date = self.g.value(p, NS.publicationDate)
        return {
            "id": local(p),
            "kind": kind,
            "kindLabel": self.label(NS[kind]),
            "title": self.label(p),
            "summary": self.value(p, "summary"),
            "date": str(date) if date is not None else None,
            "views": self.value(p, "viewsCount"),
            "readingTime": self.value(p, "readingTimeMinutes"),
            "section": self.ref(self.g.value(p, NS.hasCategory)),
            "author": self.ref(self.g.value(p, NS.hasAuthor)),
            "tags": self.refs(self.objects(p, "hasTag")),
            "flags": {flag: self.is_a(p, cls) for flag, cls in FLAGS.items()},
        }

    def cards(self, pubs) -> list[dict]:
        pubs = sorted(set(pubs), key=lambda p: str(self.g.value(p, NS.publicationDate)), reverse=True)
        return [self.card(p) for p in pubs]

    def list_news(self, section=None, tag=None, author=None, q=None, flag=None, limit=None) -> list[dict]:
        result = []
        needle = q.lower().strip() if q else None
        for p in self.publications():
            if section and (p, NS.hasCategory, NS[section]) not in self.g:
                continue
            if tag and (p, NS.hasTag, NS[tag]) not in self.g:
                continue
            if author and (p, NS.hasAuthor, NS[author]) not in self.g:
                continue
            if flag and not self.is_a(p, FLAGS.get(flag, "-")):
                continue
            if needle:
                text = " ".join(str(self.g.value(p, NS[f]) or "") for f in ("title", "summary", "body"))
                if needle not in text.lower():
                    continue
            result.append(self.card(p))
        return result[:limit] if limit else result

    def news_detail(self, p) -> dict:
        data = self.card(p)
        event = self.g.value(p, NS.aboutEvent)
        interviewees = self.objects(p, "hasInterviewee")
        data.update({
            "body": self.value(p, "body"),
            "editor": self.ref(self.g.value(p, NS.editedBy)),
            "publisher": self.ref(self.g.value(p, NS.publishedOn)),
            "source": self.ref(self.g.value(p, NS.hasSource)),
            "interviewees": self.refs(interviewees),
            "mentions": self.refs(m for m in self.objects(p, "mentions") if m not in interviewees),
            "event": self.event_ref(event) if event is not None else None,
            "media": [self.media(m) for m in self.objects(p, "hasMedia")],
            "related": self.cards(self.objects(p, "relatedTo")),
            "comments": [self.comment_data(c) for c in self.objects(p, "hasComment")],
            "reasoner": {"asserted": [{"id": local(t), "label": self.label(t)} for t in self.asserted_types(p)],
                         "inferred": self.reasoner_types(p)},
        })
        return data

    def media(self, m) -> dict:
        kind = next((k for k in ("Photo", "Video", "Audio") if self.is_a(m, k)), "MediaFile")
        return {"id": local(m), "kind": kind, "label": self.label(m),
                "url": self.value(m, "url"), "durationSeconds": self.value(m, "durationSeconds")}

    def comment_data(self, c) -> dict:
        return {"id": local(c), "author": self.ref(self.g.value(c, NS.writtenBy)),
                "text": self.value(c, "commentText"), "on": self.ref(self.g.value(c, NS.commentOn))}

    def event_ref(self, e) -> dict:
        data = self.ref(e)
        place = self.g.value(e, NS.tookPlaceIn)
        data["place"] = self.place_chain(place) if place is not None else []
        return data

    # ---------------------------------------------------------------- sections

    def sections(self) -> list[dict]:
        cats = list(self.g.subjects(RDF.type, NS.Category))
        order = {name: i for i, name in enumerate(SECTION_ORDER)}
        cats.sort(key=lambda c: (order.get(local(c), 99), self.label(c)))
        return [{**self.ref(c), "count": len(self.objects(c, "isCategoryOf"))} for c in cats]

    def tags(self) -> list[dict]:
        tags = [{**self.ref(t), "count": len(self.objects(t, "isTagOf"))}
                for t in self.g.subjects(RDF.type, NS.Tag)]
        return sorted(tags, key=lambda t: (-t["count"], t["label"]))

    # ------------------------------------------------------------ entity pages

    def entity(self, x) -> dict:
        kind = self.kind(x)
        data = {**self.ref(x), "description": self.comment(x),
                "types": {"asserted": [{"id": local(t), "label": self.label(t)} for t in self.asserted_types(x)],
                          "inferred": self.reasoner_types(x)}}
        builder = {"person": self._person, "organisation": self._organisation, "event": self._event,
                   "place": self._place, "section": self._section, "tag": self._tag}.get(kind)
        if builder:
            data.update(builder(x))
        return data

    def _person(self, x) -> dict:
        interviewed = [p for p in self.subjects("hasInterviewee", x)]
        return {
            "organisation": self.ref(self.g.value(x, NS.worksFor)),
            "wrote": self.cards(self.objects(x, "isAuthorOf")),
            "edited": self.cards(self.objects(x, "edits")),
            "interviewedIn": self.cards(interviewed),
            "mentionedIn": self.cards(p for p in self.objects(x, "mentionedIn") if p not in interviewed),
            "events": self.refs(self.objects(x, "participatesIn")),
            "comments": [self.comment_data(c) for c in self.objects(x, "wroteComment")],
        }

    def _organisation(self, x) -> dict:
        city = self.g.value(x, NS.basedIn)
        return {
            "place": self.place_chain(city) if city is not None else [],
            "founded": self.value(x, "foundedYear"),
            "url": self.value(x, "url"),
            "people": self.refs(self.objects(x, "employs")),
            "mentionedIn": self.cards(self.objects(x, "mentionedIn")),
            "sourceOf": self.cards(self.objects(x, "isSourceOf")),
            "publishedCount": len(self.objects(x, "publishes")),
        }

    def _event(self, x) -> dict:
        place = self.g.value(x, NS.tookPlaceIn)
        return {
            "place": self.place_chain(place) if place is not None else [],
            "participants": self.refs(self.objects(x, "hasParticipant")),
            "coverage": self.cards(self.objects(x, "coveredIn")),
        }

    def _place(self, x) -> dict:
        inside = {s for s in self.g.subjects(NS.locatedIn, x)} | {x}
        events = {e for e in self.g.subjects(NS.tookPlaceIn, None) if self.g.value(e, NS.tookPlaceIn) in inside}
        orgs = {o for o in self.g.subjects(NS.basedIn, None) if self.g.value(o, NS.basedIn) in inside}
        news = {p for e in events for p in self.g.objects(e, NS.coveredIn)}
        capital = self.g.value(x, NS.hasCapital)
        return {
            "place": self.place_chain(x),
            "capital": self.ref(capital),
            "contains": self.refs(self.asserted.subjects(NS.locatedIn, x)),
            "events": self.refs(events),
            "organisations": self.refs(orgs),
            "news": self.cards(news),
        }

    def _section(self, x) -> dict:
        return {"news": self.list_news(section=local(x))}

    def _tag(self, x) -> dict:
        return {"news": self.list_news(tag=local(x))}

    # ---------------------------------------------------------------- ontology

    def class_expression(self, node) -> str:
        if isinstance(node, URIRef):
            text = str(node)
            if text.startswith(str(XSD)):
                return "xsd:" + text[len(str(XSD)):]
            return local(node)
        if isinstance(node, BNode):
            union = self.asserted.value(node, OWL.unionOf)
            if union is not None:
                return " or ".join(self.class_expression(m) for m in Collection(self.asserted, union))
        return "(complex expression)"

    def ontology(self) -> dict:
        a = self.asserted
        classes = []
        for c in sorted((c for c in a.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef)), key=str):
            parents = [{"id": local(p), "inferred": False} for p in a.objects(c, RDFS.subClassOf) if isinstance(p, URIRef)]
            parents += [{"id": local(p), "inferred": True} for p in self.inferred.objects(c, RDFS.subClassOf)
                        if isinstance(p, URIRef) and str(p).startswith(str(NS))]
            classes.append({
                "id": local(c),
                "label": self.label(c),
                "comment": self.comment(c),
                "defined": (c, OWL.equivalentClass, None) in a,
                "parents": parents,
                "assertedInstances": len({i for i in a.subjects(RDF.type, c)}),
                "instances": len({i for i in self.g.subjects(RDF.type, c)}),
            })

        characteristics = {OWL.FunctionalProperty: "functional", OWL.InverseFunctionalProperty: "inverse functional",
                           OWL.SymmetricProperty: "symmetric", OWL.TransitiveProperty: "transitive"}
        properties = []
        for kind, cls in (("object", OWL.ObjectProperty), ("datatype", OWL.DatatypeProperty)):
            for p in sorted(a.subjects(RDF.type, cls), key=str):
                inverse = a.value(p, OWL.inverseOf) or a.value(None, OWL.inverseOf, p)
                properties.append({
                    "id": local(p),
                    "kind": kind,
                    "comment": self.comment(p),
                    "domain": [self.class_expression(d) for d in a.objects(p, RDFS.domain)],
                    "range": [self.class_expression(r) for r in a.objects(p, RDFS.range)],
                    "characteristics": sorted(name for t, name in characteristics.items() if (p, RDF.type, t) in a),
                    "inverseOf": local(inverse) if inverse is not None else None,
                    "subPropertyOf": [local(s) for s in a.objects(p, RDFS.subPropertyOf)],
                })

        individuals = set(a.subjects(RDF.type, OWL.NamedIndividual))
        return {
            "classes": classes,
            "properties": properties,
            "stats": {
                "classes": len(classes),
                "objectProperties": sum(1 for p in properties if p["kind"] == "object"),
                "datatypeProperties": sum(1 for p in properties if p["kind"] == "datatype"),
                "individuals": len(individuals),
                "publications": len(self.publications()),
                "assertedTriples": len(self.asserted),
                "inferredTriples": len(self.inferred),
            },
        }
