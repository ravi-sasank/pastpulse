import type { Asked, Inside, Card, OrderCheck, WardHandover, HandoverNote, Lesson, PatientView, Report, TestInfo, Trace, Usage } from './types'

export class ApiError extends Error {
  status: number // 0 when the backend could not be reached
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

// Every call to the backend goes through here. A file is sent as it is.
async function call<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  let reply: Response
  try {
    reply = await fetch(`/api${path}`, {
      method,
      headers: body ? { 'Content-Type': body instanceof File ? 'application/pdf' : 'application/json' } : undefined,
      body: body instanceof File ? body : body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError('The backend is not running. Start it with backend.sh, then try again.', 0)
  }
  const data = await reply.json().catch(() => null)
  if (!reply.ok) throw new ApiError(readError(data), reply.status)
  return data as T
}

function readError(data: { detail?: unknown } | null): string {
  const detail = data?.detail
  if (typeof detail === 'string') return detail
  // FastAPI lists one entry per wrong field.
  if (Array.isArray(detail)) {
    return detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, '')).join(' ')
  }
  return 'The backend could not complete this. Check the Terminal window for details.'
}

const patient = (id: string) => `/patients/${encodeURIComponent(id)}`

export const api = {
  status: () => call<Usage>('/status'),
  patients: () => call<Card[]>('/patients'),
  addPatient: (body: unknown) => call<PatientView>('/patients', 'POST', body),
  setTreatment: (id: string, body: unknown) => call<PatientView>(`${patient(id)}/exposures`, 'PUT', body),
  tests: () => call<TestInfo[]>('/tests'),
  patient: (id: string) => call<PatientView>(patient(id)),
  check: (id: string) => call<PatientView>(`${patient(id)}/check`, 'POST'),
  trace: (id: string) => call<Trace>(`${patient(id)}/trace`),
  ask: (id: string, question: string) => call<Asked>(`${patient(id)}/ask`, 'POST', { question }),
  checkOrder: (id: string, medicine: string) => call<OrderCheck>(`${patient(id)}/order`, 'POST', { medicine }),
  learning: (id: string) => call<Lesson[]>(`${patient(id)}/learning`),
  wardHandover: () => call<WardHandover>('/handover'),
  inside: (id: string) => call<Inside>(`${patient(id)}/inspect`),
  handover: (id: string) => call<HandoverNote>(`${patient(id)}/handover`),
  readReport: (id: string, file: File) => call<Report>(`${patient(id)}/report`, 'POST', file),
  addResults: (id: string, body: unknown) => call<PatientView>(`${patient(id)}/results`, 'POST', body),
  addRecord: (id: string, body: unknown) => call<PatientView>(`${patient(id)}/records`, 'POST', body),
  clearAlert: (id: string, body: unknown) => call<PatientView>(`${patient(id)}/decisions`, 'POST', body),
  correct: (id: string, body: unknown) => call<PatientView>(`${patient(id)}/corrections`, 'POST', body),
  undoCorrection: (id: string, correction: string) =>
    call<PatientView>(`${patient(id)}/corrections/${encodeURIComponent(correction)}`, 'DELETE'),
}
