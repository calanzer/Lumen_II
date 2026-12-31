import { useEffect, useState } from 'react'

import { PageHeader } from '@/components/PageHeader'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import type { ActivityEntry } from '@/lib/types'

const EVERYONE = 'everyone' // a Select item can't have an empty value

const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' })

function about(entry: ActivityEntry): string {
  if (entry.client_id) return entry.client_name ?? entry.client_id
  return entry.detail ?? ''
}

/** Who signed in, and who saw or changed what. Administrators only; the server enforces it. */
export function Activity() {
  const [person, setPerson] = useState(EVERYONE)
  const [people, setPeople] = useState<string[]>([])
  const [entries, setEntries] = useState<ActivityEntry[] | null>(null)
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const username = person === EVERYONE ? undefined : person

  useEffect(() => {
    let current = true // a slow answer for the previous person must not replace this one
    api
      .activity(undefined, username)
      .then((page) => {
        if (!current) return
        setEntries(page.entries)
        setMore(page.more)
        setPeople(page.usernames)
        setError(null)
      })
      .catch((e) => current && setError(e instanceof Error ? e.message : 'Could not load the activity log.'))
    return () => {
      current = false
    }
  }, [username])

  async function loadOlder() {
    if (!entries?.length) return
    setBusy(true)
    try {
      const page = await api.activity(entries[entries.length - 1].id, username)
      setEntries([...entries, ...page.entries])
      setMore(page.more)
      setError(null)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load older activity.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader title="Activity log" description="Who signed in, and who viewed or changed client records. Entries can't be edited.">
        <Select value={person} onValueChange={setPerson} disabled={busy}>
          <SelectTrigger aria-label="Person" className="w-48">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={EVERYONE}>Everyone</SelectItem>
            {people.map((name) => (
              <SelectItem key={name} value={name}>
                {name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </PageHeader>

      {error && (
        <Alert variant="destructive" className="mb-4">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {!entries && !error && <Skeleton className="h-64 w-full" />}
      {entries && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>When</TableHead>
              <TableHead>Person</TableHead>
              <TableHead>What</TableHead>
              <TableHead>Client or detail</TableHead>
              <TableHead>From</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {entries.map((entry) => (
              <TableRow key={entry.id}>
                <TableCell className="whitespace-nowrap">{when(entry.at)}</TableCell>
                <TableCell>{entry.username ?? 'Unknown'}</TableCell>
                <TableCell>
                  {entry.action} {!entry.ok && <Badge variant="destructive">Refused or failed</Badge>}
                </TableCell>
                <TableCell>{about(entry)}</TableCell>
                <TableCell className="text-muted-foreground">{entry.ip}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      {more && (
        <Button variant="outline" className="mt-4" disabled={busy} onClick={() => void loadOlder()}>
          Show older
        </Button>
      )}
    </>
  )
}
