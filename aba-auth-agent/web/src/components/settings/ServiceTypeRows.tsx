import { Plus, Trash2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { serviceTypeDraft, type ServiceTypeDraft } from '@/lib/settings'
import type { ServiceType } from '@/lib/types'

export function ServiceTypeRows({ rows, onChange }: { rows: ServiceTypeDraft[]; onChange: (rows: ServiceTypeDraft[]) => void }) {
  const patch = (key: string, change: Partial<ServiceTypeDraft>) =>
    onChange(rows.map((row) => (row.key === key ? { ...row, ...change } : row)))

  return (
    <div className="grid gap-3">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Code</TableHead>
            <TableHead>Label</TableHead>
            <TableHead>Minutes per unit</TableHead>
            <TableHead>Delivered by</TableHead>
            <TableHead>Direct hours</TableHead>
            <TableHead>Supervision</TableHead>
            <TableHead>
              <span className="sr-only">Remove</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, i) => {
            const name = row.code.trim() || `row ${i + 1}`
            return (
              <TableRow key={row.key}>
                <TableCell>
                  <Input
                    className="w-24"
                    maxLength={20}
                    aria-label={`Code, row ${i + 1}`}
                    value={row.code}
                    onChange={(e) => patch(row.key, { code: e.target.value })}
                  />
                </TableCell>
                <TableCell>
                  <Input
                    className="min-w-56"
                    maxLength={120}
                    aria-label={`Label for ${name}`}
                    value={row.label}
                    onChange={(e) => patch(row.key, { label: e.target.value })}
                  />
                </TableCell>
                <TableCell>
                  <Input
                    className="w-20"
                    inputMode="numeric"
                    aria-label={`Minutes per unit for ${name}`}
                    value={row.minutes_per_unit}
                    onChange={(e) => patch(row.key, { minutes_per_unit: e.target.value })}
                  />
                </TableCell>
                <TableCell>
                  <Select
                    value={row.delivered_by}
                    onValueChange={(value) => patch(row.key, { delivered_by: value as ServiceType['delivered_by'] })}
                  >
                    <SelectTrigger className="w-32" aria-label={`Delivered by for ${name}`}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="bcba">BCBA</SelectItem>
                      <SelectItem value="technician">Technician</SelectItem>
                      <SelectItem value="either">Either</SelectItem>
                    </SelectContent>
                  </Select>
                </TableCell>
                <TableCell>
                  <Checkbox
                    aria-label={`${name} counts as technician direct hours`}
                    checked={row.counts_as_direct}
                    onCheckedChange={(state) => patch(row.key, { counts_as_direct: state === true })}
                  />
                </TableCell>
                <TableCell>
                  <Checkbox
                    aria-label={`${name} counts as supervision`}
                    checked={row.counts_as_supervision}
                    onCheckedChange={(state) => patch(row.key, { counts_as_supervision: state === true })}
                  />
                </TableCell>
                <TableCell>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Remove ${name}`}
                    onClick={() => onChange(rows.filter((other) => other.key !== row.key))}
                  >
                    <Trash2 />
                  </Button>
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
      <div>
        <Button variant="outline" onClick={() => onChange([...rows, serviceTypeDraft()])}>
          <Plus /> Add service type
        </Button>
      </div>
    </div>
  )
}
