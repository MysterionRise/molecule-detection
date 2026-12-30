/**
 * API client for ChemVision backend communication.
 */

const REQUEST_TIMEOUT_MS = 30_000

// Types matching backend schemas
export type ResultSource = 'ml' | 'tool' | 'synonym'

/** The database entry that a name was matched to. */
export interface SynonymMatch {
  /** For example "CHEBI:15365". */
  id: string
  /** The main name of the entry. */
  name: string
  url: string
}

export interface StructureResponse {
  smiles: string
  /** Null for molecules that InChI cannot describe, such as polymer units. */
  inchikey: string | null
  /** Drawing of the molecule, as an SVG document. */
  svg: string
  /** Reasons to check the result with extra care, in plain words. */
  warnings: string[]
  source: ResultSource
  /** Null unless the source is "synonym". */
  synonym: SynonymMatch | null
}

export interface NameResponse {
  /** Reading this name gives back exactly this molecule. */
  name: string
  source: ResultSource
  smiles: string
  /** Null for molecules that InChI cannot describe. */
  inchikey: string | null
  /** Drawing of the molecule, as an SVG document. */
  svg: string
}

export interface ErrorDetail {
  error_code: string
  message: string
  details: Record<string, unknown> | null
  correlation_id: string
}

/**
 * Custom error class for API errors with correlation ID support.
 */
export class ApiError extends Error {
  public readonly errorCode: string
  public readonly correlationId: string
  public readonly details: Record<string, unknown> | null
  /** 0 if the server did not answer. */
  public readonly statusCode: number

  constructor(
    message: string,
    errorCode: string,
    correlationId: string,
    statusCode: number,
    details: Record<string, unknown> | null = null
  ) {
    super(message)
    this.name = 'ApiError'
    this.errorCode = errorCode
    this.correlationId = correlationId
    this.statusCode = statusCode
    this.details = details
  }
}

/**
 * Get the API base URL from environment or default to localhost.
 */
function getApiUrl(): string {
  if (typeof window !== 'undefined') {
    // Client-side: use NEXT_PUBLIC env variable
    return process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
  }
  // Server-side: use internal Docker network or localhost
  return process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
}

/**
 * Create a fetch request with a timeout via AbortController.
 */
async function fetchWithTimeout(
  url: string,
  options: RequestInit,
  timeoutMs: number = REQUEST_TIMEOUT_MS
): Promise<Response> {
  const controller = new AbortController()
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs)

  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } catch {
    // fetch only fails when there is no response at all
    throw controller.signal.aborted
      ? new ApiError('The server took too long to answer.', 'TIMEOUT', 'unknown', 0)
      : new ApiError(
          'Cannot reach the server. Check that the backend is running.',
          'NETWORK_ERROR',
          'unknown',
          0
        )
  } finally {
    clearTimeout(timeoutId)
  }
}

/**
 * Parse error response from the API.
 */
async function parseErrorResponse(response: Response): Promise<ApiError> {
  const correlationId = response.headers.get('X-Correlation-ID') || 'unknown'

  try {
    const data = await response.json()

    // Handle validation errors (422) — FastAPI returns {"detail": [{loc, msg, type}, ...]}
    if (response.status === 422 && Array.isArray(data.detail)) {
      const validationErrors = data.detail.map((e: { msg: string }) => e.msg).join(', ')
      return new ApiError(
        validationErrors || 'Validation error',
        'VALIDATION_ERROR',
        correlationId,
        response.status
      )
    }

    // Handle FastAPI's HTTPException format (wrapped in "detail")
    if (data.detail && typeof data.detail === 'object' && !Array.isArray(data.detail)) {
      const detail = data.detail as ErrorDetail
      return new ApiError(
        detail.message || 'An error occurred',
        detail.error_code || 'UNKNOWN_ERROR',
        detail.correlation_id || correlationId,
        response.status,
        detail.details
      )
    }

    // Handle global exception handler format (no "detail" wrapper)
    if (data.error_code && data.message) {
      return new ApiError(
        data.message,
        data.error_code,
        data.correlation_id || correlationId,
        response.status,
        data.details || null
      )
    }

    // Fallback for other error formats
    return new ApiError(
      data.message || data.detail || 'An error occurred',
      data.error_code || 'UNKNOWN_ERROR',
      correlationId,
      response.status,
      data.details || null
    )
  } catch {
    // JSON parsing failed
    return new ApiError(
      `Request failed with status ${response.status}`,
      'REQUEST_FAILED',
      correlationId,
      response.status
    )
  }
}

/**
 * API client for ChemVision endpoints.
 */
export const apiClient = {
  /**
   * Convert a chemical name to a structure.
   */
  async nameToStructure(name: string): Promise<StructureResponse> {
    const response = await fetchWithTimeout(`${getApiUrl()}/api/name-to-structure`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ name }),
    })

    if (!response.ok) {
      throw await parseErrorResponse(response)
    }

    return response.json() as Promise<StructureResponse>
  },

  /**
   * Convert SMILES notation to a systematic chemical name.
   */
  async structureToName(smiles: string): Promise<NameResponse> {
    const response = await fetchWithTimeout(`${getApiUrl()}/api/structure-to-name`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ smiles }),
    })

    if (!response.ok) {
      throw await parseErrorResponse(response)
    }

    return response.json() as Promise<NameResponse>
  },

  /**
   * Read a structure from an image.
   */
  async imageToStructure(file: File): Promise<StructureResponse> {
    const formData = new FormData()
    formData.append('image', file)

    const response = await fetchWithTimeout(`${getApiUrl()}/api/image-to-structure`, {
      method: 'POST',
      body: formData,
    })

    if (!response.ok) {
      throw await parseErrorResponse(response)
    }

    return response.json() as Promise<StructureResponse>
  },
}
