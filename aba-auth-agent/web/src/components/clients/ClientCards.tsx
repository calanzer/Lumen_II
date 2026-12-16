import { ArrowDown, ArrowUp, CalendarClock, MoreHorizontal } from 'lucide-react'

import { DeadlineBadge } from '@/components/clients/DeadlineBadge'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { Sort, SortKey } from '@/lib/clients'
import { formatDate } from '@/lib/deadlines'
import type { Client } from '@/lib/types'
import { cn } from '@/lib/utils'

const SORTS: { key: SortKey; label: string }[] = [
  { key: 'deadline', label: 'Authorization' },
  { key: 'name', label: 'Name' },
  { key: 'payor', label: 'Payor' },
]

/** Pill buttons that pick the sort; pressing the current one flips its direction. */
export function SortPills({ sort, onSort }: { sort: Sort; onSort: (key: SortKey) => void }) {
  return (
    <div role="group" aria-label="Sort clients" className="flex items-center gap-1 rounded-full bg-card p-1 shadow-xs ring-1 ring-foreground/10">
      <span className="px-2 text-xs text-muted-foreground">Sort</span>
      {SORTS.map(({ key, label }) => {
        const active = sort.key === key
        const Icon = sort.dir === 'asc' ? ArrowUp : ArrowDown
        return (
          <button
            key={key}
            type="button"
            aria-pressed={active}
            aria-label={active ? `${label}, ${sort.dir === 'asc' ? 'ascending' : 'descending'}` : undefined}
            onClick={() => onSort(key)}
            className={cn(
              'inline-flex items-center gap-1 rounded-full px-3 py-1 text-sm transition-colors outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50',
              active ? 'bg-primary font-medium text-primary-foreground' : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground',
            )}
          >
            {label}
            {active && <Icon className="size-3.5" aria-hidden />}
          </button>
        )
      })}
    </div>
  )
}

function initials(name: string): string {
  const letters = name
    .split(/[\s,]+/)
    .filter(Boolean)
    .map((part) => part[0])
  return letters.slice(0, 2).join('').toUpperCase()
}

function Detail({ label, title, children }: { label: string; title?: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="truncate text-sm" title={title}>
        {children}
      </dd>
    </div>
  )
}

export interface ClientCardsProps {
  clients: Client[]
  onOpen: (client: Client) => void
  onImport: (client: Client) => void
  onArchive: (client: Client) => void
}

/** One card per client, most useful facts first: who, how urgent, then the details. */
export function ClientCards({ clients, onOpen, onImport, onArchive }: ClientCardsProps) {
  return (
    <ul aria-label="Active clients" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {clients.map((client) => (
        <li
          key={client.id}
          aria-label={client.display_name}
          onDoubleClick={() => onOpen(client)}
          className="flex cursor-pointer flex-col gap-4 rounded-xl bg-card p-5 text-card-foreground shadow-xs ring-1 ring-foreground/10 transition-shadow hover:shadow-md"
        >
          <div className="flex items-start gap-3">
            <span aria-hidden className="flex size-10 shrink-0 items-center justify-center rounded-full bg-accent text-sm font-semibold text-accent-foreground">
              {initials(client.display_name)}
            </span>
            <button type="button" className="min-w-0 flex-1 rounded-sm text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50" onClick={() => onOpen(client)}>
              <div className="truncate font-semibold">{client.display_name}</div>
              <div className="truncate text-xs text-muted-foreground">{client.client_identifier ?? 'No client ID'}</div>
            </button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon" className="-mt-1 -mr-2 rounded-full" aria-label={`Actions for ${client.display_name}`}>
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => onOpen(client)}>View details</DropdownMenuItem>
                <DropdownMenuItem onSelect={() => onImport(client)}>Import a report</DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem variant="destructive" onSelect={() => onArchive(client)}>
                  Archive
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>

          <dl className="grid grid-cols-2 gap-3">
            <Detail label="Payor" title={client.payor_name}>{client.payor_name}</Detail>
            <Detail label="Diagnosis">
              {client.diagnosis_codes.length ? client.diagnosis_codes.join(', ') : <span className="text-muted-foreground">—</span>}
            </Detail>
          </dl>

          <div className="mt-auto flex items-center justify-between gap-2 rounded-lg bg-muted px-3 py-2">
            {client.latest_period ? (
              <>
                <span className="flex items-center gap-1.5 text-sm">
                  <CalendarClock className="size-4 text-muted-foreground" aria-hidden />
                  Ends {formatDate(client.latest_period.period_end)}
                </span>
                <DeadlineBadge period={client.latest_period} />
              </>
            ) : (
              <span className="text-sm text-muted-foreground">No reports yet</span>
            )}
          </div>
        </li>
      ))}
    </ul>
  )
}
