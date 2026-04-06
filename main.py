import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

driver = webdriver.Firefox()
driver.get("https://www.amtrak.com/home")

reject_button = WebDriverWait(driver, 10).until(
    EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Reject All')]"))
)
reject_button.click()

WebDriverWait(driver, 10).until(
    EC.presence_of_element_located((By.CSS_SELECTOR, ".station-input"))
)

results = []
boxes = driver.find_elements(By.CSS_SELECTOR, ".station-input")
driver.find_element(By.ID, "am-form-field-control-0").send_keys("SYR")
driver.find_element(By.ID, "am-form-field-control-2").send_keys("NYP")
driver.find_element(By.ID, "am-form-field-control-4").send_keys("04/16/2026")
# fare-finder-findtrains-button
# find_trains_button is a button with class search-btn. we should wait for it to be clickable and then click it.
find_trains_button = WebDriverWait(driver, 10).until(
    EC.element_to_be_clickable((By.CLASS_NAME, "search-btn"))
)

find_trains_button.click()

time.sleep(5)
driver.quit()
