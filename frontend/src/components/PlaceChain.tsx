import type { Ref } from '../types'
import { EntityLink } from './EntityLink'

/** Manchester › Greater Manchester › United Kingdom */
export function PlaceChain({ places }: { places: Ref[] }) {
  return (
    <span className="place-chain" title="locatedIn is transitive: each place is inside all the ones after it">
      {places.map((p, i) => (
        <span key={p.id}>
          {i > 0 && <span className="chain-sep"> › </span>}
          <EntityLink entity={p} />
        </span>
      ))}
    </span>
  )
}
