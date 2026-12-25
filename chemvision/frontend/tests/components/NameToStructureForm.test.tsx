import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { NameToStructureForm } from '@/components/forms/NameToStructureForm'
import { apiClient, ApiError, type StructureResponse } from '@/lib/api'

// Mock the API client
vi.mock('@/lib/api', () => ({
  apiClient: {
    nameToStructure: vi.fn(),
  },
  ApiError: class ApiError extends Error {
    constructor(
      message: string,
      public errorCode: string,
      public correlationId: string,
      public statusCode: number
    ) {
      super(message)
      this.name = 'ApiError'
    }
  },
}))

const isopentane: StructureResponse = {
  smiles: 'CCC(C)C',
  inchikey: 'QWTDNUCVQCZILF-UHFFFAOYSA-N',
  svg: '<svg xmlns="http://www.w3.org/2000/svg"/>',
  warnings: [],
  source: 'tool',
  synonym: null,
}

describe('NameToStructureForm', () => {
  const user = userEvent.setup()

  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders the form with all elements', () => {
    render(<NameToStructureForm />)

    expect(screen.getByText('Name to Structure')).toBeInTheDocument()
    expect(screen.getByLabelText(/Chemical Name/i)).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/e.g., aspirin or 3,4-dimethylhexane/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Show structure/i })).toBeInTheDocument()
  })

  it('shows validation error for empty input', async () => {
    render(<NameToStructureForm />)

    const submitButton = screen.getByRole('button', { name: /Show structure/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Please enter a chemical name/i)
    })
  })

  it('submits form and displays result on success', async () => {
    vi.mocked(apiClient.nameToStructure).mockResolvedValueOnce(isopentane)

    render(<NameToStructureForm />)

    const input = screen.getByLabelText(/Chemical Name/i)
    await user.type(input, 'isopentane')

    const submitButton = screen.getByRole('button', { name: /Show structure/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText('CCC(C)C')).toBeInTheDocument()
      expect(screen.getByRole('img', { name: /Drawing of isopentane/ })).toBeInTheDocument()
    })

    expect(apiClient.nameToStructure).toHaveBeenCalledWith('isopentane')
  })

  it('shows loading state during submission', async () => {
    // Mock a slow response
    vi.mocked(apiClient.nameToStructure).mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve(isopentane), 100))
    )

    render(<NameToStructureForm />)

    const input = screen.getByLabelText(/Chemical Name/i)
    await user.type(input, 'test')

    const submitButton = screen.getByRole('button', { name: /Show structure/i })
    await user.click(submitButton)

    // Button should be disabled during loading
    expect(submitButton).toBeDisabled()
  })

  it('displays error message on API error', async () => {
    const error = new ApiError('Conversion failed', 'CONVERSION_ERROR', 'test-id', 500)
    vi.mocked(apiClient.nameToStructure).mockRejectedValueOnce(error)

    render(<NameToStructureForm />)

    const input = screen.getByLabelText(/Chemical Name/i)
    await user.type(input, 'invalid-molecule')

    const submitButton = screen.getByRole('button', { name: /Show structure/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Conversion failed')
    })
  })

  it('displays generic error for non-API errors', async () => {
    vi.mocked(apiClient.nameToStructure).mockRejectedValueOnce(new Error('Network error'))

    render(<NameToStructureForm />)

    const input = screen.getByLabelText(/Chemical Name/i)
    await user.type(input, 'test')

    const submitButton = screen.getByRole('button', { name: /Show structure/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText('An unexpected error occurred')).toBeInTheDocument()
    })
  })

  it('keeps the drawing labelled with the converted name while a new one is typed', async () => {
    vi.mocked(apiClient.nameToStructure).mockResolvedValueOnce(isopentane)
    render(<NameToStructureForm />)
    const input = screen.getByLabelText(/Chemical Name/i)

    await user.type(input, 'isopentane')
    await user.click(screen.getByRole('button', { name: /Show structure/i }))
    await screen.findByRole('img', { name: /Drawing of isopentane/ })
    await user.type(input, '-2-ol')

    expect(screen.getByRole('img', { name: /Drawing of isopentane,/ })).toBeInTheDocument()
    expect(screen.getByText(/You entered:/)).toHaveTextContent(/isopentane$/)
  })

  it('removes the old error when the next name is not valid', async () => {
    vi.mocked(apiClient.nameToStructure).mockRejectedValueOnce(
      new ApiError('This name could not be read.', 'NAME_NOT_RECOGNIZED', 'id', 422)
    )
    render(<NameToStructureForm />)
    await user.type(screen.getByLabelText(/Chemical Name/i), 'abc')
    await user.click(screen.getByRole('button', { name: /Show structure/i }))
    expect(await screen.findByText('This name could not be read.')).toBeInTheDocument()

    await user.clear(screen.getByLabelText(/Chemical Name/i))
    await user.click(screen.getByRole('button', { name: /Show structure/i }))

    expect(await screen.findByText('Please enter a chemical name')).toBeInTheDocument()
    expect(screen.queryByText('This name could not be read.')).not.toBeInTheDocument()
  })

  it('announces the result in a live region that was there before', async () => {
    vi.mocked(apiClient.nameToStructure).mockResolvedValueOnce(isopentane)
    render(<NameToStructureForm />)
    const status = screen.getByRole('status')
    expect(status).toBeEmptyDOMElement()

    await user.type(screen.getByLabelText(/Chemical Name/i), 'isopentane')
    await user.click(screen.getByRole('button', { name: /Show structure/i }))

    await waitFor(() => {
      expect(status).toHaveTextContent('Found a structure for isopentane: CCC(C)C')
    })
  })

  it('clears previous result when submitting new request', async () => {
    vi.mocked(apiClient.nameToStructure).mockResolvedValue(isopentane)

    render(<NameToStructureForm />)

    const input = screen.getByLabelText(/Chemical Name/i)

    // First submission
    await user.type(input, 'isopentane')
    await user.click(screen.getByRole('button', { name: /Show structure/i }))

    await waitFor(() => {
      expect(screen.getByText('CCC(C)C')).toBeInTheDocument()
    })

    // Clear and submit again
    await user.clear(input)
    await user.type(input, 'another')

    // Mock error for second call
    vi.mocked(apiClient.nameToStructure).mockRejectedValueOnce(
      new ApiError('Not found', 'NOT_FOUND', 'id', 404)
    )

    await user.click(screen.getByRole('button', { name: /Show structure/i }))

    await waitFor(() => {
      // Previous result should be cleared
      expect(screen.queryByText('CCC(C)C')).not.toBeInTheDocument()
      expect(screen.getByText('Not found')).toBeInTheDocument()
    })
  })
})
