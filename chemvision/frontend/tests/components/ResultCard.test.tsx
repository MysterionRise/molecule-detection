import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ResultCard } from '@/components/results/ResultCard'

// Store original clipboard
const originalClipboard = navigator.clipboard

describe('ResultCard', () => {
  const user = userEvent.setup()
  const mockWriteText = vi.fn().mockResolvedValue(undefined)

  beforeEach(() => {
    vi.clearAllMocks()
    // Mock navigator.clipboard using defineProperty
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: mockWriteText },
      writable: true,
      configurable: true,
    })
    // Mock URL methods
    global.URL.createObjectURL = vi.fn(() => 'blob:test-url')
    global.URL.revokeObjectURL = vi.fn()
  })

  afterEach(() => {
    // Restore original clipboard
    Object.defineProperty(navigator, 'clipboard', {
      value: originalClipboard,
      writable: true,
      configurable: true,
    })
    vi.restoreAllMocks()
  })

  it('renders SMILES result correctly', () => {
    render(<ResultCard title="SMILES Notation" result="CC(C)CC" source="demo" type="smiles" />)

    expect(screen.getByText('SMILES Notation')).toBeInTheDocument()
    expect(screen.getByText('CC(C)CC')).toBeInTheDocument()
    expect(screen.getByText('Successfully converted')).toBeInTheDocument()
  })

  it('renders name result correctly', () => {
    render(<ResultCard title="IUPAC Name" result="isopentane" source="ml" type="name" />)

    expect(screen.getByText('IUPAC Name')).toBeInTheDocument()
    expect(screen.getByText('isopentane')).toBeInTheDocument()
  })

  it('shows correct source badge for demo', () => {
    render(<ResultCard title="Test" result="test" source="demo" type="smiles" />)

    expect(screen.getByText('Demo')).toBeInTheDocument()
  })

  it('shows correct source badge for ML', () => {
    render(<ResultCard title="Test" result="test" source="ml" type="smiles" />)

    expect(screen.getByText('ML Model')).toBeInTheDocument()
  })

  it('shows correct source badge for tool', () => {
    render(<ResultCard title="Test" result="test" source="tool" type="smiles" />)

    expect(screen.getByText('Chemical Tool')).toBeInTheDocument()
  })

  it('copies result to clipboard when copy button clicked', async () => {
    render(<ResultCard title="Test" result="CC(C)CC" source="demo" type="smiles" />)

    const copyButton = screen.getByRole('button', { name: /Copy/i })
    await user.click(copyButton)

    expect(mockWriteText).toHaveBeenCalledWith('CC(C)CC')
  })

  it('shows copied confirmation after copying', async () => {
    render(<ResultCard title="Test" result="CC(C)CC" source="demo" type="smiles" />)

    const copyButton = screen.getByRole('button', { name: /Copy/i })
    await user.click(copyButton)

    await waitFor(() => {
      expect(screen.getByText('Copied!')).toBeInTheDocument()
    })
  })

  it.each([
    { type: 'smiles', result: 'CC(C)CC', filename: 'molecule.smi' },
    { type: 'name', result: '2-methylbutane', filename: 'molecule.txt' },
  ] as const)('downloads a $type result as $filename', async ({ type, result, filename }) => {
    // jsdom cannot follow the link, so record what would have been downloaded.
    let download: { name: string; from: string } | undefined
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement
    ) {
      download = { name: this.download, from: this.href }
    })
    render(<ResultCard title="Test" result={result} source="demo" type={type} />)

    await user.click(screen.getByRole('button', { name: /Download/i }))

    expect(download).toEqual({ name: filename, from: 'blob:test-url' })
    const blob = vi.mocked(URL.createObjectURL).mock.calls[0][0] as Blob
    await expect(blob.text()).resolves.toBe(result)
  })

  it('has accessible copy button', () => {
    render(<ResultCard title="Test" result="test" source="demo" type="smiles" />)

    const copyButton = screen.getByRole('button', { name: /Copy to clipboard/i })
    expect(copyButton).toBeInTheDocument()
  })

  it('has accessible download button', () => {
    render(<ResultCard title="Test" result="test" source="demo" type="smiles" />)

    const downloadButton = screen.getByRole('button', { name: /Download result/i })
    expect(downloadButton).toBeInTheDocument()
  })

  it('displays result in monospace font area', () => {
    render(<ResultCard title="Test" result="CC(C)CC" source="demo" type="smiles" />)

    const resultArea = screen.getByText('CC(C)CC')
    expect(resultArea.closest('div')).toHaveClass('font-mono')
  })

  it('uses aria-live for dynamic result', () => {
    render(<ResultCard title="Test" result="CC(C)CC" source="demo" type="smiles" />)

    const resultArea = screen.getByText('CC(C)CC').closest('[aria-live]')
    expect(resultArea).toHaveAttribute('aria-live', 'polite')
  })
})
