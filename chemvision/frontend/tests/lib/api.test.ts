import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient, ApiError } from '@/lib/api'

const fetchMock = vi.fn()

function reply(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(typeof body === 'string' ? body : JSON.stringify(body), { status, headers })
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error = await promise.then(
    () => undefined,
    (reason: unknown) => reason
  )
  expect(error).toBeInstanceOf(ApiError)
  return error as ApiError
}

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
  vi.stubEnv('NEXT_PUBLIC_API_URL', undefined)
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.useRealTimers()
  fetchMock.mockReset()
})

describe('requests', () => {
  it('posts the name as JSON and returns the structure', async () => {
    const structure = {
      smiles: 'CCC(C)C',
      inchikey: 'QWTDNUCVQCZILF-UHFFFAOYSA-N',
      svg: '<svg/>',
      warnings: [],
      source: 'tool',
    }
    fetchMock.mockResolvedValue(reply(structure))

    await expect(apiClient.nameToStructure('isopentane')).resolves.toEqual(structure)

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/api/name-to-structure')
    expect(init.method).toBe('POST')
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
    expect(JSON.parse(init.body)).toEqual({ name: 'isopentane' })
  })

  it('posts the SMILES as JSON and returns the name', async () => {
    fetchMock.mockResolvedValue(reply({ name: '2-methylbutane', source: 'tool' }))

    await expect(apiClient.structureToName('CC(C)CC')).resolves.toEqual({
      name: '2-methylbutane',
      source: 'tool',
    })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/api/structure-to-name')
    expect(JSON.parse(init.body)).toEqual({ smiles: 'CC(C)CC' })
  })

  it('posts the image as form data and lets the browser set the content type', async () => {
    fetchMock.mockResolvedValue(reply({ smiles: 'CCO', source: 'ml' }))
    const file = new File(['png'], 'molecule.png', { type: 'image/png' })

    await expect(apiClient.imageToStructure(file)).resolves.toEqual({ smiles: 'CCO', source: 'ml' })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://localhost:8000/api/image-to-structure')
    expect(init.headers).toBeUndefined()
    expect((init.body as FormData).get('image')).toBe(file)
  })

  it('uses NEXT_PUBLIC_API_URL when it is set', async () => {
    vi.stubEnv('NEXT_PUBLIC_API_URL', 'https://api.example.com')
    fetchMock.mockResolvedValue(reply({ smiles: 'C', source: 'tool' }))

    await apiClient.nameToStructure('methane')

    expect(fetchMock.mock.calls[0][0]).toBe('https://api.example.com/api/name-to-structure')
  })
})

// Bodies below follow the shapes the backend sends for each kind of error.
describe('errors', () => {
  it('reads the error wrapped in "detail" that the conversion endpoints return', async () => {
    fetchMock.mockResolvedValue(
      reply(
        {
          detail: {
            error_code: 'NOT_IMPLEMENTED',
            message: 'structure_to_name is not yet implemented. This will be available in Phase 2.',
            details: null,
            correlation_id: 'abc-123',
          },
        },
        501
      )
    )

    const error = await failure(apiClient.structureToName('CCO'))

    expect(error.message).toMatch(/not yet implemented/)
    expect(error.errorCode).toBe('NOT_IMPLEMENTED')
    expect(error.correlationId).toBe('abc-123')
    expect(error.statusCode).toBe(501)
  })

  it('reads the unwrapped error that the global handler returns', async () => {
    fetchMock.mockResolvedValue(
      reply(
        {
          error_code: 'INTERNAL_ERROR',
          message: 'An unexpected error occurred',
          details: null,
          correlation_id: 'def-456',
        },
        500
      )
    )

    const error = await failure(apiClient.nameToStructure('x'))

    expect(error.message).toBe('An unexpected error occurred')
    expect(error.errorCode).toBe('INTERNAL_ERROR')
    expect(error.correlationId).toBe('def-456')
  })

  it('joins validation messages and takes the correlation ID from the header', async () => {
    fetchMock.mockResolvedValue(
      reply(
        {
          detail: [
            {
              type: 'string_too_short',
              loc: ['body', 'name'],
              msg: 'String should have at least 1 character',
            },
            { type: 'missing', loc: ['body', 'other'], msg: 'Field required' },
          ],
        },
        422,
        { 'X-Correlation-ID': 'ghi-789' }
      )
    )

    const error = await failure(apiClient.nameToStructure(''))

    expect(error.message).toBe('String should have at least 1 character, Field required')
    expect(error.errorCode).toBe('VALIDATION_ERROR')
    expect(error.correlationId).toBe('ghi-789')
    expect(error.statusCode).toBe(422)
  })

  it('uses a plain string detail as the message', async () => {
    fetchMock.mockResolvedValue(reply({ detail: 'Not Found' }, 404))

    const error = await failure(apiClient.nameToStructure('x'))

    expect(error.message).toBe('Not Found')
    expect(error.statusCode).toBe(404)
  })

  it('reports the status when the body is not JSON', async () => {
    fetchMock.mockResolvedValue(reply('<html>Bad Gateway</html>', 502))

    const error = await failure(apiClient.nameToStructure('x'))

    expect(error.message).toBe('Request failed with status 502')
    expect(error.errorCode).toBe('REQUEST_FAILED')
    expect(error.correlationId).toBe('unknown')
  })

  it('says so when the server cannot be reached', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))

    const error = await failure(apiClient.nameToStructure('x'))

    expect(error.message).toMatch(/Cannot reach the server/)
    expect(error).toMatchObject({ errorCode: 'NETWORK_ERROR', statusCode: 0 })
  })

  it('gives up after 30 seconds', async () => {
    vi.useFakeTimers()
    fetchMock.mockImplementation(
      (_url: string, init: RequestInit) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener('abort', () =>
            reject(new DOMException('Aborted', 'AbortError'))
          )
        })
    )

    const request = apiClient.nameToStructure('x')
    const outcome = expect(request).rejects.toMatchObject({ errorCode: 'TIMEOUT' })

    await vi.advanceTimersByTimeAsync(29_999)
    expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    await outcome
  })
})
