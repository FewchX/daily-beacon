// Shapes of the JSON returned by the FastAPI backend (backend/app/knowledge.py, main.py).

export type EntityKind =
  | 'news' | 'person' | 'organisation' | 'event' | 'place'
  | 'section' | 'tag' | 'media' | 'comment' | 'other'

export interface Ref {
  id: string
  label: string
  kind: EntityKind
  type: string
}

export interface ClassRef {
  id: string
  label: string
}

export interface Flags {
  breaking: boolean
  popular: boolean
  longRead: boolean
  multimedia: boolean
}

export type FlagName = keyof Flags

export interface NewsCard {
  id: string
  kind: string
  kindLabel: string
  title: string
  summary: string | null
  date: string | null
  views: number | null
  readingTime: number | null
  section: Ref | null
  author: Ref | null
  tags: Ref[]
  flags: Flags
}

export interface Media {
  id: string
  kind: 'Photo' | 'Video' | 'Audio' | 'MediaFile'
  label: string
  url: string | null
  durationSeconds: number | null
}

export interface ReaderComment {
  id: string
  author: Ref | null
  text: string | null
  on: Ref | null
}

export interface EventRef extends Ref {
  place: Ref[]
}

export interface Classification {
  asserted: ClassRef[]
  inferred: ClassRef[]
}

export interface NewsDetail extends NewsCard {
  body: string | null
  editor: Ref | null
  publisher: Ref | null
  source: Ref | null
  interviewees: Ref[]
  mentions: Ref[]
  event: EventRef | null
  media: Media[]
  related: NewsCard[]
  comments: ReaderComment[]
  reasoner: Classification
}

export interface CountedRef extends Ref {
  count: number
}

/** A person, organisation, event, place, section or tag page. Fields depend on `kind`. */
export interface Entity extends Ref {
  description: string | null
  types: Classification
  // person
  organisation?: Ref | null
  wrote?: NewsCard[]
  edited?: NewsCard[]
  interviewedIn?: NewsCard[]
  mentionedIn?: NewsCard[]
  events?: Ref[]
  comments?: ReaderComment[]
  // organisation
  place?: Ref[]
  founded?: number | null
  url?: string | null
  people?: Ref[]
  sourceOf?: NewsCard[]
  publishedCount?: number
  // event
  participants?: Ref[]
  coverage?: NewsCard[]
  // place
  capital?: Ref | null
  contains?: Ref[]
  organisations?: Ref[]
  // place, section, tag
  news?: NewsCard[]
}

export interface OntologyClass {
  id: string
  label: string
  comment: string | null
  defined: boolean
  parents: { id: string; inferred: boolean }[]
  assertedInstances: number
  instances: number
}

export interface OntologyProperty {
  id: string
  kind: 'object' | 'datatype'
  comment: string | null
  domain: string[]
  range: string[]
  characteristics: string[]
  inverseOf: string | null
  subPropertyOf: string[]
}

export interface OntologyData {
  classes: OntologyClass[]
  properties: OntologyProperty[]
  stats: {
    classes: number
    objectProperties: number
    datatypeProperties: number
    individuals: number
    publications: number
    assertedTriples: number
    inferredTriples: number
  }
}

export interface Cell {
  value: string
  id: string | null
  type: 'uri' | 'literal' | 'bnode'
  datatype?: string | null
}

export interface SparqlResult {
  columns: string[]
  rows: (Cell | null)[][]
  truncated: boolean
  elapsedMs: number
}

export interface SparqlExample {
  title: string
  note: string
  query: string
}

/** A PDF in weekly/pdf (an issue of The Beacon Weekly). */
export interface DocumentInfo {
  id: string
  title: string
  subject: string
  pages: number
  file: string
  url: string
  passages: number
  headings: string[]
}

/** A passage of a PDF: a search hit or a source cited by the assistant. */
export interface DocumentHit {
  id: string
  document: string
  title: string
  page: number
  heading: string
  snippet: string
  url: string
  headings?: string[]
}

export interface AskResponse {
  question: string
  answer: string
  method: 'hybrid' | 'vector' | 'none'
  sparql: string | null
  columns: string[]
  rows: (Cell | null)[][]
  sources: NewsCard[]
  documents: DocumentHit[]
  steps: string[]
  cached: boolean
}

export interface Health {
  status: string
  publications: number
  assertedTriples: number
  inferredTriples: number
  documents: number
  passages: number
  rag: boolean
  ragError: string | null
  models: { answers: string | null; embeddings: string | null } | null
}
