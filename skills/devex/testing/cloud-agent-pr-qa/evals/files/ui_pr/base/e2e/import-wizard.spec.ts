import { expect, test } from '@playwright/test';

test('imports a CSV with the detected column mapping', async ({ page }) => {
  await page.goto('/obligations');
  await page.getByRole('button', { name: 'Import' }).click();
  const dialog = page.getByRole('dialog', { name: 'Import obligations' });
  await dialog.getByLabel('CSV file').setInputFiles('e2e/fixtures/obligations.csv');
  await dialog.getByRole('button', { name: 'Next' }).click();
  await expect(dialog.getByLabel('Name')).toHaveValue('Obligation');
  await expect(dialog.getByLabel('Due date')).toHaveValue('Deadline');
  await dialog.getByRole('button', { name: 'Import' }).click();
  await expect(page.getByRole('row', { name: /Annual report/ })).toBeVisible();
});
