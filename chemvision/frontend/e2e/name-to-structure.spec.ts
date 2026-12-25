import { expect, test, type Page } from '@playwright/test'

const nameField = (page: Page) => page.getByLabel('Chemical Name')
const drawing = (page: Page) => page.getByRole('img', { name: /^Drawing of/ })

async function convert(page: Page, name: string) {
  await nameField(page).fill(name)
  await page.getByRole('button', { name: 'Show structure' }).click()
}

test.beforeEach(async ({ page }) => {
  await page.goto('/')
})

test('draws the molecule for a systematic name', async ({ page }) => {
  await convert(page, '3-Ethyl-2,4-dimethylpentane-2,3,4-triol')

  await expect(drawing(page)).toBeVisible()
  // The browser accepted the SVG, so this is not a broken image
  expect(await drawing(page).evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(480)
  await expect(page.getByText('UWTWIMGVGHIDEU-UHFFFAOYSA-N')).toBeVisible()
  await expect(page.getByText('CCC(O)(C(C)(C)O)C(C)(C)O', { exact: true })).toBeVisible()
  await expect(page.getByText('You entered: 3-Ethyl-2,4-dimethylpentane-2,3,4-triol')).toBeVisible()
})

test('finds an everyday name, and links to where it was found', async ({ page }) => {
  await convert(page, 'Aspirin')

  await expect(drawing(page)).toBeVisible()
  await expect(page.getByText('Matched as a synonym')).toBeVisible()
  await expect(
    page.getByRole('link', { name: 'acetylsalicylic acid (CHEBI:15365)' })
  ).toHaveAttribute('href', 'https://www.ebi.ac.uk/chebi/CHEBI:15365')
})

test('lists the meanings of a name that is used for several molecules', async ({ page }) => {
  await convert(page, 'vitamin D')

  await expect(page.getByText(/Do you mean "vitamin D2" or "vitamin D3"\?/)).toBeVisible()
  await expect(drawing(page)).toBeHidden()
})

test('warns about a name that fits several molecules', async ({ page }) => {
  await convert(page, 'dichlorobenzene')

  await expect(page.getByText(/This name can mean more than one molecule/)).toBeVisible()
  await expect(drawing(page)).toBeVisible()
})

test('explains why a name has no result, and recovers with the next one', async ({ page }) => {
  await convert(page, 'definitely-not-a-molecule')
  await expect(page.getByText(/We found no molecule for this name/)).toBeVisible()
  await expect(drawing(page)).toBeHidden()

  await convert(page, 'ethanol')
  await expect(drawing(page)).toBeVisible()
  await expect(page.getByText(/We found no molecule for this name/)).toBeHidden()
})

test('works with the keyboard only', async ({ page, isMobile }) => {
  test.skip(isMobile, 'Phones have no Tab key')

  for (let presses = 0; presses < 10; presses++) {
    await page.keyboard.press('Tab')
    if (await nameField(page).evaluate((field) => field === document.activeElement)) break
  }
  await expect(nameField(page)).toBeFocused()
  await page.keyboard.type('propan-2-one')
  await page.keyboard.press('Enter')

  await expect(drawing(page)).toBeVisible()
})

test('copies the SMILES', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await convert(page, 'propan-2-one')

  await page.getByRole('button', { name: 'Copy to clipboard' }).click()

  await expect(page.getByRole('button', { name: 'Copied to clipboard' })).toBeVisible()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe('CC(C)=O')
})

test('fits the screen, also with a very long name', async ({ page }) => {
  // Without a space or hyphen near the start, where a line could break
  const positions = Array.from({ length: 26 }, (_, index) => index + 2).join(',')
  await convert(page, `${positions}-hexacosamethyloctacosane`)
  await expect(drawing(page)).toBeVisible()

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  )
  expect(overflow).toBeLessThanOrEqual(0)
})

test('says so when the server cannot be reached', async ({ page }) => {
  await page.route('**/api/name-to-structure', (route) => route.abort())

  await convert(page, 'ethanol')

  await expect(page.getByText(/Cannot reach the server/)).toBeVisible()
})
