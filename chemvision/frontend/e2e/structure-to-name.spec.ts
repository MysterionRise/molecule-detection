import { expect, test, type Page } from '@playwright/test'

const drawing = (page: Page) => page.getByRole('img', { name: /^Drawing of/ })

async function findName(page: Page, smiles: string) {
  await page.getByLabel('SMILES Notation').fill(smiles)
  await page.getByRole('button', { name: 'Find name' }).click()
}

test.beforeEach(async ({ page }) => {
  await page.goto('/')
  await page.getByRole('tab', { name: 'Structure → Name' }).click()
})

test('names a molecule and draws it', async ({ page }) => {
  await findName(page, 'CC(=O)Oc1ccccc1C(=O)O')

  await expect(page.getByText('Verified systematic name')).toBeVisible()
  await expect(page.getByText('2-(acetyloxy)benzoic acid', { exact: true })).toBeVisible()
  await expect(page.getByText('BSYNRYMUTXBXSQ-UHFFFAOYSA-N')).toBeVisible()
  expect(await drawing(page).evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(480)
})

test('the name leads back to the same molecule', async ({ page }) => {
  await findName(page, 'C[C@H](N)C(=O)O')
  await expect(page.getByText('(2S)-2-aminopropanoic acid', { exact: true })).toBeVisible()
  await expect(page.getByText('QNAYBMKLOCPYGJ-REOHCLBHSA-N')).toBeVisible()

  await page.getByRole('tab', { name: 'Name → Structure' }).click()
  await page.getByLabel('Chemical Name').fill('(2S)-2-aminopropanoic acid')
  await page.getByRole('button', { name: 'Show structure' }).click()

  await expect(page.getByText('QNAYBMKLOCPYGJ-REOHCLBHSA-N')).toBeVisible()
})

test('explains why there is no name, and recovers with the next one', async ({ page }) => {
  await findName(page, 'aspirin')
  await expect(page.getByText(/This is not a valid SMILES/)).toBeVisible()

  await findName(page, '*CC')
  await expect(page.getByText(/We found no name for this molecule/)).toBeVisible()
  await expect(drawing(page)).toBeHidden()

  await findName(page, 'CCO')
  await expect(page.getByText('ethanol', { exact: true })).toBeVisible()
  await expect(page.getByText(/We found no name for this molecule/)).toBeHidden()
})

test('fits the screen, also with a very long name', async ({ page }) => {
  await findName(page, `C${'C(C)'.repeat(40)}C`)
  await expect(drawing(page)).toBeVisible()

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  )
  expect(overflow).toBeLessThanOrEqual(0)
})
