import { useCallback, useEffect, useState } from 'react'

import { Field, LinesField, RequiredTextField } from '@/components/fields'
import { PageHeader } from '@/components/PageHeader'
import { ServiceTypeRows } from '@/components/settings/ServiceTypeRows'
import { SettingsCard } from '@/components/settings/SettingsCard'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '@/lib/api'
import {
  parsePractice,
  parseServiceTypes,
  practiceDraft,
  serviceTypeDraft,
  THRESHOLDS,
  type PracticeDraft,
  type ServiceTypeDraft,
  type ThresholdKey,
} from '@/lib/settings'
import type { Profile } from '@/lib/types'

const PACING: ThresholdKey[] = ['pace_green_percent', 'pace_yellow_percent', 'not_seen_days', 'reassessment_lead_days']
const SUPERVISION: ThresholdKey[] = ['supervision_target_percent', 'min_contacts_per_month', 'min_observations_per_month']

function Thresholds({
  title,
  hint,
  keys,
  draft,
  onChange,
}: {
  title: string
  hint: string
  keys: ThresholdKey[]
  draft: PracticeDraft
  onChange: (draft: PracticeDraft) => void
}) {
  return (
    <div className="grid content-start gap-4">
      <div>
        <h3 className="font-medium">{title}</h3>
        <p className="text-xs text-muted-foreground">{hint}</p>
      </div>
      {keys.map((key) => (
        <Field key={key} label={THRESHOLDS[key].label} htmlFor={key}>
          <div className="flex items-center gap-2">
            <Input
              id={key}
              className="w-20"
              inputMode="decimal"
              aria-describedby={`${key}-unit`}
              value={draft[key]}
              onChange={(e) => onChange({ ...draft, [key]: e.target.value })}
            />
            <span id={`${key}-unit`} className="text-sm text-muted-foreground">
              {THRESHOLDS[key].unit}
            </span>
          </div>
        </Field>
      ))}
    </div>
  )
}

export function Settings() {
  const [profile, setProfile] = useState<Profile | null>(null)
  const [practice, setPractice] = useState<PracticeDraft | null>(null)
  const [types, setTypes] = useState<ServiceTypeDraft[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const loaded = await api.settings()
      setProfile(loaded.profile)
      setPractice(practiceDraft(loaded.practice))
      setTypes(loaded.service_types.map(serviceTypeDraft))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load settings.')
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function saveProfile() {
    if (!profile?.name.trim()) return 'Enter your name.'
    setProfile(await api.saveProfile(profile))
    return null
  }

  async function savePractice() {
    const parsed = parsePractice(practice!)
    if (typeof parsed === 'string') return parsed
    setPractice(practiceDraft(await api.savePractice(parsed)))
    return null
  }

  async function saveTypes() {
    const parsed = parseServiceTypes(types!)
    if (typeof parsed === 'string') return parsed
    setTypes((await api.saveServiceTypes(parsed)).map(serviceTypeDraft))
    return null
  }

  return (
    <>
      <PageHeader title="Settings" description="Set up caseload tracking. The caseload board that uses these numbers is not built yet." />
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>
            {error}
            <Button variant="outline" size="sm" onClick={() => void load()}>
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : !profile || !practice || !types ? (
        <Skeleton className="h-64 w-full" aria-label="Loading settings" />
      ) : (
        <div className="grid gap-6">
          <SettingsCard title="About you" description="Only for your sign-in." saveLabel="Save your details" onSave={saveProfile}>
            <div className="grid gap-4 sm:grid-cols-2">
              <RequiredTextField label="Your name" value={profile.name} onChange={(name) => setProfile({ ...profile, name })} />
              <RequiredTextField
                label="Credential"
                value={profile.credential}
                onChange={(credential) => setProfile({ ...profile, credential })}
              />
            </div>
          </SettingsCard>

          <SettingsCard
            title="Caseload rules"
            description="Shared by everyone in the practice."
            saveLabel="Save caseload rules"
            onSave={savePractice}
          >
            <div className="grid gap-6 md:grid-cols-2">
              <Thresholds
                title="Pacing"
                hint="Pace is delivered hours divided by the hours expected by today."
                keys={PACING}
                draft={practice}
                onChange={setPractice}
              />
              <Thresholds
                title="Supervision"
                hint="Rules vary by credentialing body, insurer and employer. Set yours here."
                keys={SUPERVISION}
                draft={practice}
                onChange={setPractice}
              />
            </div>
            <div className="grid gap-6 md:grid-cols-2">
              <Field label="Week starts on" htmlFor="week-start" className="content-start">
                <Select
                  value={practice.week_starts_on}
                  onValueChange={(day) => setPractice({ ...practice, week_starts_on: day as PracticeDraft['week_starts_on'] })}
                >
                  <SelectTrigger id="week-start" className="w-40">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="monday">Monday</SelectItem>
                    <SelectItem value="sunday">Sunday</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <LinesField
                label="Custom client fields"
                hint="Columns from your own tracker that the app doesn't have, one per line."
                value={practice.custom_client_fields}
                onChange={(custom_client_fields) => setPractice({ ...practice, custom_client_fields })}
              />
            </div>
          </SettingsCard>

          <SettingsCard
            title="Service types"
            description="The billing codes your sessions and authorizations use. Shared by everyone in the practice."
            saveLabel="Save service types"
            onSave={saveTypes}
          >
            <ServiceTypeRows rows={types} onChange={setTypes} />
          </SettingsCard>
        </div>
      )}
    </>
  )
}
