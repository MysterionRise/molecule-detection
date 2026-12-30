import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { NameResult } from '@/components/results/NameResult'
import type { NameResponse } from '@/lib/api'

const svg = '<svg id="drawing" xmlns="http://www.w3.org/2000/svg"/>'
const ethanol: NameResponse = {
  name: 'ethanol',
  source: 'tool',
  smiles: 'CCO',
  inchikey: 'LFQSCWFLJHTTHZ-UHFFFAOYSA-N',
  svg,
}

describe('NameResult', () => {
  it('shows the name, the drawing, the InChIKey and what was entered', () => {
    const { container } = render(<NameResult result={ethanol} input="OCC" />)

    expect(screen.getByText('ethanol')).toBeInTheDocument()
    expect(screen.getByText('LFQSCWFLJHTTHZ-UHFFFAOYSA-N')).toBeInTheDocument()
    expect(screen.getByText('You entered:', { exact: false })).toHaveTextContent('You entered: OCC')
    const src = screen.getByRole('img', { name: 'Drawing of OCC' }).getAttribute('src')!
    expect(decodeURIComponent(src)).toBe(`data:image/svg+xml;charset=utf-8,${svg}`)
    expect(container.querySelector('#drawing')).toBeNull()
  })

  it('says what was checked, and does not call it the IUPAC name', () => {
    const { container } = render(<NameResult result={ethanol} input="OCC" />)

    expect(screen.getByText('Verified systematic name')).toBeInTheDocument()
    expect(screen.getByText(/gives back exactly the molecule in the drawing/)).toBeInTheDocument()
    expect(container).not.toHaveTextContent('IUPAC')
  })

  it('leaves out the InChIKey if there is none', () => {
    render(<NameResult result={{ ...ethanol, inchikey: null }} input="OCC" />)
    expect(screen.queryByText(/InChIKey/)).not.toBeInTheDocument()
  })
})
