import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'

function renderTabs(props: { value?: string; onValueChange?: (value: string) => void } = {}) {
  render(
    <Tabs defaultValue="one" {...props}>
      <TabsList>
        <TabsTrigger value="one">One</TabsTrigger>
        <TabsTrigger value="two">Two</TabsTrigger>
        <TabsTrigger value="three">Three</TabsTrigger>
      </TabsList>
      <TabsContent value="one">First panel</TabsContent>
      <TabsContent value="two">Second panel</TabsContent>
      <TabsContent value="three">Third panel</TabsContent>
    </Tabs>
  )
  return userEvent.setup()
}

const tab = (name: string) => screen.getByRole('tab', { name })

describe('Tabs', () => {
  it('shows only the selected panel, labelled by its tab', async () => {
    const user = renderTabs()
    expect(screen.getByRole('tabpanel', { name: 'One' })).toHaveTextContent('First panel')

    await user.click(tab('Two'))

    expect(tab('Two')).toHaveAttribute('aria-selected', 'true')
    expect(tab('One')).toHaveAttribute('aria-selected', 'false')
    expect(screen.getByRole('tabpanel', { name: 'Two' })).toHaveTextContent('Second panel')
    expect(screen.queryByText('First panel')).not.toBeInTheDocument()
  })

  it.each([
    { from: 'One', key: '{ArrowRight}', to: 'Two' },
    { from: 'Three', key: '{ArrowRight}', to: 'One' },
    { from: 'Two', key: '{ArrowLeft}', to: 'One' },
    { from: 'One', key: '{ArrowLeft}', to: 'Three' },
    { from: 'Three', key: '{Home}', to: 'One' },
    { from: 'One', key: '{End}', to: 'Three' },
    { from: 'Two', key: 'x', to: 'Two' },
  ])('$key on "$from" moves selection and focus to "$to"', async ({ from, key, to }) => {
    const user = renderTabs()
    await user.click(tab(from))

    await user.keyboard(key)

    expect(tab(to)).toHaveFocus()
    expect(tab(to)).toHaveAttribute('aria-selected', 'true')
  })

  it('leaves the choice to the parent when controlled', async () => {
    const onValueChange = vi.fn()
    const user = renderTabs({ value: 'two', onValueChange })

    await user.click(tab('Three'))

    expect(onValueChange).toHaveBeenCalledWith('three')
    expect(tab('Two')).toHaveAttribute('aria-selected', 'true')
  })
})
