import { expect, test } from '@playwright/test';

test('loads BriefReady scaffold page', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'BriefReady' })).toBeVisible();
});
