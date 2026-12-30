import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StructureToNameForm } from '@/components/forms/StructureToNameForm'
import { apiClient, ApiError, type NameResponse } from '@/lib/api'

// Mock the API client
vi.mock('@/lib/api', () => ({
  apiClient: {
    structureToName: vi.fn(),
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

const methylbutane: NameResponse = {
  name: '2-methylbutane',
  source: 'tool',
  smiles: 'CCC(C)C',
  inchikey: 'QWTDNUCVQCZILF-UHFFFAOYSA-N',
  svg: '<svg xmlns="http://www.w3.org/2000/svg"/>',
}

describe('StructureToNameForm', () => {
  const user = userEvent.setup()

  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders the form with all elements', () => {
    render(<StructureToNameForm />)

    expect(screen.getByText('Structure to Name')).toBeInTheDocument()
    expect(screen.getByLabelText(/SMILES Notation/i)).toBeInTheDocument()
    expect(screen.getByPlaceholderText(/e.g., CC\(C\)CC/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Find name/i })).toBeInTheDocument()
  })

  it('shows validation error for empty input', async () => {
    render(<StructureToNameForm />)

    const submitButton = screen.getByRole('button', { name: /Find name/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Please enter a SMILES notation/i)
    })
  })

  it('submits form and displays result on success', async () => {
    vi.mocked(apiClient.structureToName).mockResolvedValueOnce(methylbutane)

    render(<StructureToNameForm />)

    await user.type(screen.getByLabelText(/SMILES Notation/i), 'CC(C)CC ')
    await user.click(screen.getByRole('button', { name: /Find name/i }))

    expect(await screen.findByText('2-methylbutane')).toBeInTheDocument()
    expect(screen.getByText('Verified systematic name')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Drawing of CC(C)CC' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Found a name: 2-methylbutane')
    expect(apiClient.structureToName).toHaveBeenCalledWith('CC(C)CC ')
  })

  it('removes the old name when the next input has none', async () => {
    vi.mocked(apiClient.structureToName)
      .mockResolvedValueOnce(methylbutane)
      .mockRejectedValueOnce(new ApiError('We found no name', 'NO_VERIFIED_NAME', 'test-id', 422))

    render(<StructureToNameForm />)

    const textarea = screen.getByLabelText(/SMILES Notation/i)
    const submitButton = screen.getByRole('button', { name: /Find name/i })
    await user.type(textarea, 'CC(C)CC')
    await user.click(submitButton)
    await screen.findByText('2-methylbutane')

    await user.clear(textarea)
    await user.type(textarea, '*CC')
    await user.click(submitButton)
    expect(await screen.findByRole('alert')).toHaveTextContent('We found no name')
    expect(screen.queryByText('2-methylbutane')).not.toBeInTheDocument()

    await user.clear(textarea)
    await user.click(submitButton)
    expect(await screen.findByRole('alert')).toHaveTextContent('Please enter a SMILES notation')
  })

  it('shows loading state during submission', async () => {
    vi.mocked(apiClient.structureToName).mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve(methylbutane), 100))
    )

    render(<StructureToNameForm />)

    const textarea = screen.getByLabelText(/SMILES Notation/i)
    await user.type(textarea, 'CC')

    const submitButton = screen.getByRole('button', { name: /Find name/i })
    await user.click(submitButton)

    expect(submitButton).toBeDisabled()
  })

  it('displays error message on API error', async () => {
    const error = new ApiError('This is not a valid SMILES.', 'INVALID_SMILES', 'test-id', 422)
    vi.mocked(apiClient.structureToName).mockRejectedValueOnce(error)

    render(<StructureToNameForm />)

    const textarea = screen.getByLabelText(/SMILES Notation/i)
    await user.type(textarea, 'CC')

    const submitButton = screen.getByRole('button', { name: /Find name/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('This is not a valid SMILES.')
    })
  })

  it('displays generic error for non-API errors', async () => {
    vi.mocked(apiClient.structureToName).mockRejectedValueOnce(new Error('Network failure'))

    render(<StructureToNameForm />)

    const textarea = screen.getByLabelText(/SMILES Notation/i)
    await user.type(textarea, 'CC')

    const submitButton = screen.getByRole('button', { name: /Find name/i })
    await user.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText('An unexpected error occurred')).toBeInTheDocument()
    })
  })

  it('uses textarea for multi-line SMILES input', () => {
    render(<StructureToNameForm />)

    const textarea = screen.getByLabelText(/SMILES Notation/i)
    expect(textarea.tagName.toLowerCase()).toBe('textarea')
    expect(textarea).toHaveAttribute('rows', '4')
  })
})
