const { test, expect } = require('@playwright/test')

test.use({ serviceWorkers: 'block' })

test('the home page renders without startup errors', async ({ page, baseURL }) => {
  const origin = new URL(baseURL ?? 'http://127.0.0.1:4277').origin
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin !== origin) return route.abort()
    if (/^\/(api|_network|uploaded-assets)\//.test(url.pathname))
      return route.fulfill({ json: {} })
    return route.continue()
  })

  await page.goto(origin)
  expect(errors).toEqual([])
  await expect(page.getByRole('heading', { level: 1, name: 'Solana Classic' })).toBeVisible()
  expect(errors).toEqual([])
})
