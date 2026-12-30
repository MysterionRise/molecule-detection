import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import Home from '@/app/page'

describe('Home Page', () => {
  it('renders the main heading', () => {
    render(<Home />)
    expect(screen.getByText('ChemVision')).toBeInTheDocument()
  })

  it('renders all three tab triggers', () => {
    render(<Home />)
    expect(screen.getByText('Image → Structure')).toBeInTheDocument()
    expect(screen.getByText('Name → Structure')).toBeInTheDocument()
    expect(screen.getByText('Structure → Name')).toBeInTheDocument()
  })

  it('opens on the conversion that works', () => {
    render(<Home />)
    expect(screen.getByRole('tab', { name: 'Name → Structure' })).toHaveAttribute(
      'aria-selected',
      'true'
    )
    expect(screen.getByLabelText('Chemical Name')).toBeInTheDocument()
  })

  it('says which conversion does not work yet', () => {
    render(<Home />)
    expect(screen.getByText(/Image → Structure is on its way/)).toBeInTheDocument()
  })
})
