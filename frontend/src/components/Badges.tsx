import type { FlagName, Flags } from '../types'

// Every badge is a class the HermiT reasoner assigns; none is stored on the story itself.
export const FLAG_INFO: Record<FlagName, { label: string; explain: string }> = {
  breaking: {
    label: 'Breaking',
    explain: 'Inferred: BreakingNews ≡ Publication and isBreaking value true',
  },
  popular: {
    label: 'Popular',
    explain: 'Inferred: PopularPublication ≡ Publication and viewsCount some integer[>= 10000]',
  },
  longRead: {
    label: 'Long read',
    explain: 'Inferred: LongRead ≡ Publication and readingTimeMinutes some integer[>= 10]',
  },
  multimedia: {
    label: 'Multimedia',
    explain: 'Photo report, video report or podcast (subclasses of Multimedia)',
  },
}

const ORDER: FlagName[] = ['breaking', 'popular', 'longRead', 'multimedia']

export function Badges({ flags, only }: { flags: Flags; only?: FlagName[] }) {
  const shown = ORDER.filter(f => flags[f] && (!only || only.includes(f)))
  if (shown.length === 0) return null
  return (
    <span className="badges">
      {shown.map(f => (
        <span key={f} className={`badge badge-${f}`} title={FLAG_INFO[f].explain}>
          {FLAG_INFO[f].label}
        </span>
      ))}
    </span>
  )
}
