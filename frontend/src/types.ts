// The shapes returned by the backend. See backend/patient_memory/agent.py.
export interface Reading { date: string; value: number }

export interface PastEvent {
  body_system: string
  what_happened: string
  date: string
  effect: string
  harmed: boolean
  linked_to: string[]
  record_id: string | null // the hospital record it was traced to
  date_confirmed: boolean // whether that record really has this date
}

export interface RememberedEvent extends PastEvent {
  correction: Correction | null
}

export interface Correction { id: string; doctor: string; note: string }

export interface Trend {
  test: string
  unit: string
  low: number
  high: number
  now: Reading[]
  past: Reading[]
}

export interface Alert {
  kind: 'memory' | 'out_of_range'
  system: string
  tests: string[]
  message: string
  past_event: (PastEvent & { present_again: string[] }) | null
  evidence: { memory: string; record: { date: string; text: string } | null }[]
  trends: Trend[]
}

export interface Decision {
  doctor: string
  note: string
  limit_test: string | null
  limit_side: 'below' | 'above' | null
  limit_value: number | null
}

export interface Result {
  name: string
  system: string
  unit: string
  low: number
  high: number
  readings: Reading[]
  in_range: boolean
  near_limit: boolean
  drift: Reading[]
}

export type Status = 'review' | 'clear' | 'not_checked' | 'memory_unavailable'

export interface Person {
  id: string
  name: string
  age: number
  sex: string
  summary: string
  exposures: string[]
}

export interface PatientView {
  patient: Person
  status: Status
  history_up_to_date: boolean
  memory_error: string
  alerts: Alert[]
  cleared: (Alert & { cleared_by: Decision })[]
  without_memory: string
  results: Result[]
  past_events: RememberedEvent[]
  records: { id: string; date: string; kind: string; text: string }[]
  activity: { who: string; what: string; at: string }[]
}

// What was read from a lab report. Nothing is saved until a person confirms it.
export interface Report {
  date: string | null
  printed_name: string | null
  right_patient: boolean | null // null when the report shows no name
  found: { test: string; value: number; line: string }[]
  unclear: { test: string; line: string; why: string }[]
}

// One step of the replay: what the agent could say once it knew this record.
export interface Lesson extends Pick<PatientView, 'status' | 'alerts' | 'cleared' | 'past_events'> {
  record: { date: string; kind: string; text: string } | null // null before the first record
  learned: string[]
}

export interface Card extends Person {
  status: Status
  alerts: string[]
  without_memory: string
}

export interface Usage {
  version?: number // missing in the first version of the backend
  mode: 'practice' | 'live'
  questions_used: number
  questions_allowed: number
  estimated_cost_usd: number
  cost_per_history_check_usd: number
  cost_per_question_usd?: number
  cost_per_order_check_usd?: number
}

export interface TestInfo { name: string; system: string; unit: string }

export interface HandoverNote { id?: string; status?: Status; title: string; summary: string; points: string[] }

export interface WardHandover {
  counts: Record<Status, number>
  patients: (HandoverNote & { id: string; status: Status })[]
}

// What the latest memory read did, step by step. Read from the backend while it runs.
export interface TraceStep {
  key: string
  label: string
  state: 'doing' | 'done' | 'failed'
  detail: string
  source: 'retain' | 'reflect' | 'code' | 'sample' | '' // who did this step
  at: number // seconds after the read started
}

export interface Trace { running: boolean; seconds: number; steps: TraceStep[] }

// A free question put to one patient's memory, with the original records behind the answer.
export interface Asked {
  question: string
  answer: string
  sources: { date: string; kind: string; text: string }[]
  unsupported: number // facts Hindsight named that could not be traced to a record
}

// Before a medicine is ordered: earlier reactions to it or to a relative, with their records.
export interface OrderReaction {
  medicine: string
  what_happened: string
  date: string
  effect: string
  same_medicine: boolean
  record_id: string | null
  date_confirmed: boolean
}

export interface OrderCheck {
  medicine: string
  verdict: 'review' | 'none_recorded' | 'no_records'
  summary: string
  already_taking: boolean
  reactions: OrderReaction[]
  sources: { date: string; kind: string; text: string }[]
}

// What Hindsight itself stored for one patient (a free look, no question asked).
export interface StoredFact {
  id: string
  text: string
  kind: string // 'experience' | 'world' | 'observation'
  record_id: string
  from_record: boolean
  date: string
  entities: string[]
  seen: number
}
export interface Inside {
  mode: 'practice' | 'live'
  available: boolean
  total: number
  records: number
  kinds: Record<string, number>
  facts: StoredFact[]
  rules: string[] // the standing rules really set on this memory
}
