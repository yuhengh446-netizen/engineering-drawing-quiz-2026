// Runs in a separate headless browser with a disposable administrator supplied on stdin.
const {chromium} = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

async function main() {
    const credentials = JSON.parse(fs.readFileSync(0, 'utf8'));
    const browser = await chromium.launch({headless: true, channel: 'msedge'});
    try {
        const page = await browser.newPage({viewport: {width: 1440, height: 1000}});
        const errors = [];
        page.on('pageerror', error => errors.push(error.message));
        await page.goto('http://127.0.0.1:5000');
        await page.locator('#loginUsername').fill(credentials.username);
        await page.locator('#loginPassword').fill(credentials.password);
        await page.locator('#loginSubmitBtn').click();
        await page.locator('#adminPage.active').waitFor();
        await page.getByRole('button', {name: '闯关练习', exact: true}).click();
        await page.locator('[data-chapter="8"]').click();
        await page.locator('#questionText').filter({hasText: '3-6-1'}).waitFor();
        assert.equal(await page.locator('#drawingQuestionSelect option').count(), 50);
        await page.locator('#drawingQuestionSelect').selectOption({label:'3-16-1'});
        assert.match(await page.locator('#questionText').innerText(), /3-16-1/);
        assert.match(await page.locator('#drawingCurrentCode').innerText(), /3-16-1/);
        await page.locator('#drawingQuestionSelect').selectOption({label:'4-20-2'});
        assert.match(await page.locator('.drawing-test-hint').innerText(), /4-20.*第 2 小题/);
        await page.locator('#drawingQuestionSelect').selectOption({label:'3-16-1'});
        assert.match(await page.locator('.drawing-test-hint').innerText(), /管理员连续测试/);
        assert.equal(await page.locator('canvas').count(), 0);
        const samples = path.join(__dirname, '..', '学生作业', '（提取图片）扫描全能王 2025-12-22 15.11');
        const submit = async expected => {
            const responsePromise = page.waitForResponse(r => r.url().endsWith('/api/submit') && r.request().method() === 'POST');
            await page.locator('#submitBtn').click();
            const response = await responsePromise;
            const data = await response.json();
            assert.equal(data.drawing_score, expected);
            assert.equal(data.question_code, '3-16-1');
            assert.equal(response.request().postDataJSON().question_code, '3-16-1');
            assert.equal(data.points_earned, 0);
            await page.waitForFunction(() => !document.getElementById('submitBtn').disabled);
            assert.equal(await page.locator('#drawingFileInput').isEnabled(), true);
            assert.equal(await page.locator('#submitBtn').innerText(), '再次批改当前图片');
            return data;
        };
        await page.locator('#drawingFileInput').setInputFiles(path.join(samples, '第2页-4.PNG'));
        await page.waitForFunction(() => !document.getElementById('submitBtn').disabled);
        const first = await submit(95);
        const second = await submit(95);
        assert.notEqual(first.answer_id, second.answer_id);
        await page.locator('#drawingFileInput').setInputFiles(path.join(samples, '第2页-5.PNG'));
        await page.waitForFunction(() => !document.getElementById('submitBtn').disabled);
        await submit(75);
        assert.equal(await page.locator('[data-chapter="8"]').isEnabled(), true);
        await page.waitForFunction(() => document.querySelectorAll('.drawing-attempt').length === 3);
        await page.screenshot({path: path.join(__dirname, 'admin-repeat-ui.png'), fullPage: true});
        await page.reload();
        await page.locator('#adminPage.active').waitFor();
        await page.getByRole('button', {name: '闯关练习', exact: true}).click();
        await page.locator('[data-chapter="8"]').click();
        await page.locator('#questionText').filter({hasText: '3-6-1'}).waitFor();
        await page.locator('#drawingQuestionSelect').selectOption({label:'3-16-1'});
        await page.waitForFunction(() => document.querySelectorAll('.drawing-attempt').length === 3);
        assert.deepEqual(errors, []);
        console.log(JSON.stringify({passed:true, scores:[95,95,75], historySurvivesReload:true, pageErrors:errors}));
    } finally {
        await browser.close();
    }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
