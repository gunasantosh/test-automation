import { test, expect } from '@playwright/test';

test('TC_BD_002: Verify that users can search for available flights between two cities', async ({ page }) => {
  // Step 1 & 2: Navigate to the BlazeDemo homepage
  await page.goto('https://blazedemo.com/');
  await page.waitForLoadState('networkidle');

  // Step 3: Select 'Boston' from the departure city dropdown
  const fromPortDropdown = page.locator('[name="fromPort"]');
  await expect(fromPortDropdown).toBeVisible();
  await page.selectOption('[name="fromPort"]', 'Boston');
  await expect(fromPortDropdown).toHaveValue('Boston');

  // Step 4: Select 'London' from the destination city dropdown
  const toPortDropdown = page.locator('[name="toPort"]');
  await expect(toPortDropdown).toBeVisible();
  await page.selectOption('[name="toPort"]', 'London');
  await expect(toPortDropdown).toHaveValue('London');

  // Step 5: Click the 'Find Flights' button
  const findFlightsButton = page.getByRole('button', { name: 'Find Flights' });
  await expect(findFlightsButton).toBeVisible();
  await expect(findFlightsButton).toBeEnabled();
  await findFlightsButton.click();

  // Wait for the results page to load
  await page.waitForLoadState('networkidle');
  await page.locator('body').waitFor({ state: 'visible' });

  // Step 6 & 7: Observe the search results page and verify the list of flights is displayed
  const resultsHeading = page.getByRole('heading', { name: 'Flights from Boston to London:' });
  await expect(resultsHeading).toBeVisible();

  // Verify the flights table is present
  const flightsTable = page.locator('table.table');
  await expect(flightsTable).toBeVisible();

  // Verify the table header columns are present
  const tableHeaders = flightsTable.locator('thead th');
  await expect(tableHeaders).toContainText(['Choose', 'Flight #', 'Airline', 'Departs: Boston', 'Arrives: London', 'Price']);

  // Verify that flight rows are displayed (at least one row in tbody)
  const flightRows = flightsTable.locator('tbody tr');
  const rowCount = await flightRows.count();
  expect(rowCount).toBeGreaterThan(0);

  // Step 8: Verify that each flight row contains airline, flight number, price, and choose flight option
  // Verify 'Choose This Flight' buttons are present for each row
  const chooseFlightButtons = page.getByRole('button', { name: 'Choose This Flight' });
  const buttonCount = await chooseFlightButtons.count();
  expect(buttonCount).toBeGreaterThan(0);

  // Verify specific known flight data from the DOM trace is present in the table body
  const tableBody = flightsTable.locator('tbody');

  // Verify Virgin America flight 43 details
  await expect(tableBody).toContainText('43');
  await expect(tableBody).toContainText('Virgin America');
  await expect(tableBody).toContainText('$472.56');

  // Verify United Airlines flight 234 details
  await expect(tableBody).toContainText('234');
  await expect(tableBody).toContainText('United Airlines');
  await expect(tableBody).toContainText('$432.98');

  // Verify Aer Lingus flight 9696 details
  await expect(tableBody).toContainText('9696');
  await expect(tableBody).toContainText('Aer Lingus');
  await expect(tableBody).toContainText('$200.98');

  // Verify all 'Choose This Flight' buttons are enabled
  for (let i = 0; i < buttonCount; i++) {
    await expect(chooseFlightButtons.nth(i)).toBeVisible();
    await expect(chooseFlightButtons.nth(i)).toBeEnabled();
  }
});