import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { StructureResult } from '@/components/results/StructureResult'
import type { StructureResponse } from '@/lib/api'

const svg = '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 0,0" style="fill:#FFF"/></svg>'
const ethanol: StructureResponse = {
  smiles: 'CCO',
  inchikey: 'LFQSCWFLJHTTHZ-UHFFFAOYSA-N',
  svg,
  warnings: [],
  source: 'tool',
  synonym: null,
}

describe('StructureResult', () => {
  it('shows the drawing as an image, with a text alternative', () => {
    render(<StructureResult result={ethanol} input="ethanol" />)

    const drawing = screen.getByRole('img', { name: 'Drawing of ethanol, SMILES CCO' })
    const [header, body] = drawing.getAttribute('src')!.split(',')
    expect(header).toBe('data:image/svg+xml;charset=utf-8')
    // The # of a colour has to be escaped, or the browser drops everything after it
    expect(body).not.toContain('#')
    expect(decodeURIComponent(body)).toBe(svg)
  })

  it('never puts the SVG into the page itself', () => {
    const { container } = render(
      <StructureResult
        result={{ ...ethanol, svg: '<svg id="inlined"><script>alert(1)</script></svg>' }}
        input="ethanol"
      />
    )
    expect(container.querySelector('#inlined, script')).toBeNull()
  })

  it('shows the SMILES and the InChIKey, and asks the user to check', () => {
    render(<StructureResult result={ethanol} input="ethanol" />)

    expect(screen.getByText('CCO')).toBeInTheDocument()
    expect(screen.getByText('LFQSCWFLJHTTHZ-UHFFFAOYSA-N')).toBeInTheDocument()
    expect(screen.getByText(/Check that the drawing shows the molecule/)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('names the molecule it shows, because the form may hold another name', () => {
    render(<StructureResult result={ethanol} input="ethanol" />)
    expect(screen.getByText('You entered:', { exact: false })).toHaveTextContent(
      'You entered: ethanol'
    )
  })

  it('links to the entry that a synonym was matched to', () => {
    render(
      <StructureResult
        result={{
          ...ethanol,
          source: 'synonym',
          synonym: {
            id: 'CHEBI:16236',
            name: 'ethanol',
            url: 'https://www.ebi.ac.uk/chebi/CHEBI:16236',
          },
        }}
        input="grain alcohol"
      />
    )

    expect(screen.getByText('Matched as a synonym')).toBeInTheDocument()
    expect(screen.getByText('You entered:', { exact: false })).toHaveTextContent(
      'You entered: grain alcohol. In the ChEBI database, this is ethanol (CHEBI:16236).'
    )
    expect(screen.getByRole('link', { name: 'ethanol (CHEBI:16236)' })).toHaveAttribute(
      'href',
      'https://www.ebi.ac.uk/chebi/CHEBI:16236'
    )
  })

  it('does not mention ChEBI for a name that was read piece by piece', () => {
    render(<StructureResult result={ethanol} input="ethanol" />)
    expect(screen.queryByText(/ChEBI/)).not.toBeInTheDocument()
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })

  it('leaves the InChIKey out when there is none', () => {
    render(<StructureResult result={{ ...ethanol, inchikey: null }} input="poly(ethylene)" />)
    expect(screen.queryByText(/InChIKey/)).not.toBeInTheDocument()
  })

  it('shows every warning', () => {
    render(
      <StructureResult
        result={{ ...ethanol, warnings: ['First warning.', 'Second warning.'] }}
        input="ethanol"
      />
    )
    expect(screen.getByRole('alert')).toHaveTextContent('First warning.Second warning.')
  })
})
