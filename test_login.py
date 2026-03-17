"""Test login only - tanpa kerjakan soal"""
import asyncio
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

from agent.browser import BrowserManager
from agent.cat_agent import CATAgent
from storage.database import Database


async def test_login():
    db = Database()
    db.create_tables()

    async with BrowserManager(headless=False) as browser:
        agent = CATAgent(browser=browser, db=db)
        result = await agent.login()
        if result:
            print("\n✅ LOGIN BERHASIL")
            page = await browser.get_page()
            print(f"URL sekarang: {page.url}")
            await browser.screenshot("login_success")
        else:
            print("\n❌ LOGIN GAGAL - cek screenshots/login_failed.png")
        
        # Pause 5 detik biar bisa lihat hasilnya
        await asyncio.sleep(5)

    db.close()


asyncio.run(test_login())
