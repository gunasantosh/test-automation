import { test, expect } from '@playwright/test';

test('TC_BD_001: Verify that the BlazeDemo homepage loads successfully', async ({ page }) => {
  // Step 1 & 2: Navigate to the BlazeDemo homepage
  await page.goto('https://blazedemo.com/');
  await page.waitForLoadState('networkidle');

  // Step 3: Observe the homepage and ensure all main elements are visible

  // Verify page title contains BlazeDemo
  await expect(page).toHaveTitle(/BlazeDemo/);

  // Verify navigation brand link is visible
  const brandLink = page.locator('a.brand', { hasText: 'Travel The World' });
  await expect(brandLink).toBeVisible();

  // Verify the main heading is visible
  const mainHeading = page.getByRole('heading', { name: 'Welcome to the Simple Travel Agency!', level: 1 });
  await expect(mainHeading).toBeVisible();

  // Verify the departure city heading is visible
  const departureCityHeading = page.getByRole('heading', { name: 'Choose your departure city:', level: 2 });
  await expect(departureCityHeading).toBeVisible();

  // Verify the destination city heading is visible
  const destinationCityHeading = page.getByRole('heading', { name: 'Choose your destination city:', level: 2 });
  await expect(destinationCityHeading).toBeVisible();

  // Step 4: Verify that departure and destination dropdowns are displayed
  const fromPortDropdown = page.locator('[name="fromPort"]');
  await expect(fromPortDropdown).toBeVisible();

  const toPortDropdown = page.locator('[name="toPort"]');
  await expect(toPortDropdown).toBeVisible();

  // Verify default selected value for departure dropdown
  await expect(fromPortDropdown).toHaveValue('Paris');

  // Step 5: Verify that the 'Find Flights' button is visible and enabled
  const findFlightsButton = page.getByRole('button', { name: 'Find Flights' });
  await expect(findFlightsButton).toBeVisible();
  await expect(findFlightsButton).toBeEnabled();
});