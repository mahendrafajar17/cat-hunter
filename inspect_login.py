"""Inspect halaman login - ambil screenshot + dump form elements"""
import asyncio
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

from playwright.async_api import async_playwright

async def inspect():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        page = await browser.new_page(viewport={"width": 1280, "height": 800})
        
        print("Membuka https://cat.bkn.go.id/simulasi/ ...")
        await page.goto("https://cat.bkn.go.id/simulasi/", timeout=30000)
        await asyncio.sleep(3)
        
        # Screenshot
        await page.screenshot(path="screenshots/inspect_login.png", full_page=True)
        print(f"Screenshot disimpan: screenshots/inspect_login.png")
        print(f"URL saat ini: {page.url}")
        
        # Dump semua input fields
        inputs = await page.query_selector_all("input")
        print(f"\n=== Input fields ditemukan: {len(inputs)} ===")
        for inp in inputs:
            name = await inp.get_attribute("name")
            itype = await inp.get_attribute("type")
            placeholder = await inp.get_attribute("placeholder")
            cls = await inp.get_attribute("class")
            print(f"  type={itype} name={name} placeholder={placeholder} class={cls}")
        
        # Dump semua button
        buttons = await page.query_selector_all("button, input[type='submit']")
        print(f"\n=== Buttons ditemukan: {len(buttons)} ===")
        for btn in buttons:
            text = (await btn.inner_text()).strip()
            btype = await btn.get_attribute("type")
            print(f"  type={btype} text={text[:50]}")
        
        # Cek CAPTCHA
        captcha = await page.query_selector("iframe[src*='recaptcha'], .g-recaptcha, [class*='captcha']")
        print(f"\nCAPTCHA terdeteksi: {'YA' if captcha else 'TIDAK'}")
        
        print("\nTunggu 10 detik sebelum close...")
        await asyncio.sleep(10)
        await browser.close()

asyncio.run(inspect())
