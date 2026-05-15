import { test, expect } from '@playwright/test';

test('TC_BD_003: Verify complete flight booking flow with valid passenger and payment details', async ({ page }) => {
  // Step 1 & 2: Navigate to the BlazeDemo homepage
  await page.goto('https://blazedemo.com/');
  await page.waitForLoadState('networkidle');

  // Step 3: Select 'Paris' as the departure city
  const fromPortDropdown = page.locator('[name="fromPort"]');
  await expect(fromPortDropdown).toBeVisible();
  await page.selectOption('[name="fromPort"]', 'Paris');
  await expect(fromPortDropdown).toHaveValue('Paris');

  // Step 4: Select 'Rome' as the destination city
  const toPortDropdown = page.locator('[name="toPort"]');
  await expect(toPortDropdown).toBeVisible();
  await page.selectOption('[name="toPort"]', 'Rome');
  await expect(toPortDropdown).toHaveValue('Rome');

  // Step 5: Click the 'Find Flights' button
  const findFlightsButton = page.getByRole('button', { name: 'Find Flights' });
  await expect(findFlightsButton).toBeVisible();
  await expect(findFlightsButton).toBeEnabled();
  await findFlightsButton.click();

  // Wait for results page to load
  await page.waitForLoadState('networkidle');
  await page.locator('body').waitFor({ state: 'visible' });

  // Verify we are on the flights results page
  const resultsHeading = page.getByRole('heading', { name: 'Flights from Paris to Rome:' });
  await expect(resultsHeading).toBeVisible();

  // Step 6: Click the first 'Choose This Flight' button
  const chooseFlightButton = page.getByRole('button', { name: 'Choose This Flight' }).first();
  await expect(chooseFlightButton).toBeVisible();
  await expect(chooseFlightButton).toBeEnabled();
  await chooseFlightButton.click();

  // Wait for the purchase page to load
  await page.waitForLoadState('networkidle');
  await page.locator('body').waitFor({ state: 'visible' });

  // Verify we are on the purchase page
  const reservationHeading = page.getByRole('heading', { level: 2 });
  await expect(reservationHeading).toBeVisible();
  await expect(page.locator('p', { hasText: 'Please submit the form below to purchase the flight.' })).toBeVisible();

  // Step 7: Enter passenger details

  // Name: John Doe
  const nameInput = page.locator('#inputName');
  await expect(nameInput).toBeVisible();
  await nameInput.clear();
  await nameInput.fill('John Doe');

  // Address: 123 Main Street
  const addressInput = page.locator('#address');
  await expect(addressInput).toBeVisible();
  await addressInput.clear();
  await addressInput.fill('123 Main Street');

  // City: New York
  const cityInput = page.locator('#city');
  await expect(cityInput).toBeVisible();
  await cityInput.clear();
  await cityInput.fill('New York');

  // State: NY
  const stateInput = page.locator('#state');
  await expect(stateInput).toBeVisible();
  await stateInput.clear();
  await stateInput.fill('NY');

  // Zip Code: 10001
  const zipCodeInput = page.locator('#zipCode');
  await expect(zipCodeInput).toBeVisible();
  await zipCodeInput.clear();
  await zipCodeInput.fill('10001');

  // Step 8: Enter payment details

  // Credit Card Number: 4111111111111111
  const creditCardNumberInput = page.locator('#creditCardNumber');
  await expect(creditCardNumberInput).toBeVisible();
  await creditCardNumberInput.clear();
  await creditCardNumberInput.fill('4111111111111111');

  // Month: 12
  const creditCardMonthInput = page.locator('#creditCardMonth');
  await expect(creditCardMonthInput).toBeVisible();
  await creditCardMonthInput.clear();
  await creditCardMonthInput.fill('12');

  // Year: 2028
  const creditCardYearInput = page.locator('#creditCardYear');
  await expect(creditCardYearInput).toBeVisible();
  await creditCardYearInput.clear();
  await creditCardYearInput.fill('2028');

  // Name on Card: John Doe
  const nameOnCardInput = page.locator('#nameOnCard');
  await expect(nameOnCardInput).toBeVisible();
  await nameOnCardInput.clear();
  await nameOnCardInput.fill('John Doe');

  // Step 9: Check the 'Remember Me' option
  const rememberMeCheckbox = page.locator('#rememberMe');
  await expect(rememberMeCheckbox).toBeVisible();
  if (!(await rememberMeCheckbox.isChecked())) {
    await rememberMeCheckbox.check();
  }
  await expect(rememberMeCheckbox).toBeChecked();

  // Step 10: Click the 'Purchase Flight' button
  const purchaseFlightButton = page.getByRole('button', { name: 'Purchase Flight' });
  await expect(purchaseFlightButton).toBeVisible();
  await expect(purchaseFlightButton).toBeEnabled();
  await purchaseFlightButton.click();

  // Wait for the confirmation page to load
  await page.waitForLoadState('networkidle');
  await page.locator('body').waitFor({ state: 'visible' });

  // Step 11 & 12: Observe the confirmation page and verify purchase confirmation message and ID are displayed

  // Verify the confirmation heading is displayed
  const confirmationHeading = page.getByRole('heading', { name: 'Thank you for your purchase today!', level: 1 });
  await expect(confirmationHeading).toBeVisible();

  // Verify the confirmation table is present
  const confirmationTable = page.locator('table.table');
  await expect(confirmationTable).toBeVisible();

  // Verify that a purchase ID is displayed (table contains 'Id' label)
  await expect(confirmationTable).toContainText('Id');

  // Verify that the status is displayed
  await expect(confirmationTable).toContainText('Status');
  await expect(confirmationTable).toContainText('PendingCapture');

  // Verify that the card number (masked) is present
  await expect(confirmationTable).toContainText('Card Number');

  // Verify that the page title indicates confirmation
  await expect(page).toHaveTitle(/BlazeDemo/);
});