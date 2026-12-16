import asyncio
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = await b.new_page()
        await pg.goto("file:///home/claude/apa/paper.html"); await pg.wait_for_timeout(1500)
        await pg.pdf(path="/home/claude/apa/out.pdf", format="A4", display_header_footer=True, print_background=True,
            header_template='<div style="width:100%;font-family:\'Liberation Serif\',serif;font-size:11pt;color:#4A152E;text-align:right;padding:0 2.54cm;margin-top:1.1cm"><span class="pageNumber"></span></div>',
            footer_template='<div></div>', margin={"top":"2.54cm","bottom":"2.54cm","left":"2.54cm","right":"2.54cm"}, prefer_css_page_size=False)
        await b.close()
asyncio.run(main())
