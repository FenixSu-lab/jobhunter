"""Headless browser smoke test for the local Web workbench.

Run the test Web server against a temporary SQLite database first.
"""
from __future__ import annotations

from pathlib import Path
import os
from datetime import datetime

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


def main() -> None:
    driver_root = (
        Path(os.environ.get("USERPROFILE", str(Path.home())))
        / ".cache"
        / "selenium"
        / "chromedriver"
        / "win64"
    )
    driver_candidates = (
        sorted(driver_root.iterdir()) if driver_root.exists() else []
    )
    driver_candidates = [
        item / "chromedriver.exe"
        for item in driver_candidates
        if (item / "chromedriver.exe").exists()
    ]
    if not driver_candidates:
        raise RuntimeError("找不到 Selenium ChromeDriver")
    options = webdriver.ChromeOptions()
    for argument in (
        "--headless=new",
        "--disable-gpu",
        "--disable-gpu-sandbox",
        "--use-gl=swiftshader",
        "--no-sandbox",
        "--window-size=1440,1000",
    ):
        options.add_argument(argument)
    driver = webdriver.Chrome(
        service=Service(str(driver_candidates[-1])), options=options
    )
    try:
        wait = WebDriverWait(driver, 15)
        driver.get("http://127.0.0.1:8765/")
        wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//h1[contains(., '让每次投递都有证据')]")
            )
        )
        print("dashboard: ok")

        driver.find_element(
            By.XPATH, "//button[normalize-space()='简历版本']"
        ).click()
        wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//h2[normalize-space()='简历工作台']")
            )
        )
        field = driver.find_element(
            By.CSS_SELECTOR, "input[placeholder='新简历名称']"
        )
        smoke_name = f"自动化 UI 验证简历 {datetime.now():%H%M%S}"
        field.send_keys(smoke_name)
        driver.find_element(By.XPATH, "//button[normalize-space()='+']").click()
        wait.until(
            EC.presence_of_element_located(
                (By.XPATH, f"//strong[contains(., '{smoke_name}')]")
            )
        )
        print("resume create: ok")

        driver.find_element(
            By.XPATH, "//button[normalize-space()='任务中心']"
        ).click()
        wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//h2[normalize-space()='创建任务']")
            )
        )
        checkboxes = driver.find_elements(By.CSS_SELECTOR, "input[type='checkbox']")
        if checkboxes and not checkboxes[0].is_selected():
            checkboxes[0].click()
        driver.find_element(
            By.XPATH, "//button[normalize-space()='下发任务']"
        ).click()
        wait.until(
            EC.presence_of_element_located(
                (By.XPATH, "//*[contains(., '任务已进入队列')]")
            )
        )
        print("task create: ok")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()

