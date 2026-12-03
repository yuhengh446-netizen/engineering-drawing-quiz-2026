const {chromium} = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');

(async () => {
    const accounts = JSON.parse(fs.readFileSync(0, 'utf8'));
    const browser = await chromium.launch({headless: true, channel: 'msedge'});
    try {
        for (const account of accounts) {
            const context = await browser.newContext();
            const page = await context.newPage();
            const errors = [];
            page.on('pageerror', e => errors.push(e.message));
            await page.goto('http://127.0.0.1:5000');
            await page.locator('#loginUsername').fill(account.username);
            await page.locator('#loginPassword').fill(account.password);
            await page.locator('#loginSubmitBtn').click();
            await page.locator(account.role === 'admin' ? '#adminPage.active' : '#teacherPage.active').waitFor();
            await page.getByRole('button', {name:'闯关练习', exact:true}).click();
            assert.equal(await page.locator('.chapter-btn:disabled').count(), 0);
            assert.match(await page.locator('#chapterAccessHint').innerText(), /全部章节开放/);
            await page.locator('[data-chapter="9"]').click();
            await page.locator('#chapterTitle').filter({hasText:'第9章'}).waitFor();
            await page.locator('#nextBtn').click();
            assert.match(await page.locator('#progress').innerText(), /第2\/39题/);
            await page.locator('[data-chapter="2"]').click();
            await page.locator('#chapterTitle').filter({hasText:'第2章'}).waitFor();
            await page.locator('.option').first().click();
            const resultPromise = page.waitForResponse(r => r.url().endsWith('/api/submit') && r.request().method() === 'POST');
            await page.locator('#submitBtn').click();
            const result = await (await resultPromise).json();
            assert.equal(result.success, true);
            assert(result.chapter_statuses.every(chapter => chapter.is_unlocked));
            await page.waitForFunction(() => document.getElementById('submitBtn').textContent === '已提交');
            assert.equal(await page.locator('.chapter-btn:disabled').count(), 0);
            await page.locator('[data-chapter="7"]').click();
            await page.locator('#chapterTitle').filter({hasText:'第7章'}).waitFor();
            for (let n=0; n<6; n++) await page.locator('#nextBtn').click();
            await page.locator('#chapterTitle').filter({hasText:'第8章'}).waitFor();
            await page.reload();
            await page.locator(account.role === 'admin' ? '#adminPage.active' : '#teacherPage.active').waitFor();
            assert.equal(await page.locator('.chapter-btn:disabled').count(), 0);
            assert.deepEqual(errors, []);
            console.log(account.role + ': direct access, skip, submit, cross-chapter, reload passed');
            await context.close();
        }
    } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
