const assert = require('node:assert/strict');
const {test} = require('node:test');

const headers = '学号,姓名,教学班,期末卷面分';
const fromCsv = (value) => new File([value], '期末成绩.csv');

test('CSV import keeps text IDs, decodes quoted fields, and distinguishes zero from missing scores', async () => {
    const {readFinalGrades} = await import('./spatial_assessment/final-import.js');
    const file = fromCsv(
        '\uFEFF' + headers + '\r\n'
        + '00123,"合成""姓名","教学,一班",86.5\r\n'
        + '9000000000000001,合成乙,教学一班,缺考\r\n'
        + '00125,合成丙,教学一班,0\r\n'
        + '00126,合成丁,教学一班,\r\n'
    );
    const result = await readFinalGrades(file, 100);
    assert.deepEqual(result, {errors: [], rows: [
        {studentId: '00123', name: '合成"姓名', className: '教学,一班', score: 86.5},
        {studentId: '9000000000000001', name: '合成乙', className: '教学一班', score: null},
        {studentId: '00125', name: '合成丙', className: '教学一班', score: 0},
        {studentId: '00126', name: '合成丁', className: '教学一班', score: null},
    ]});
});

test('CSV import uses reordered headers and reports invalid cells by physical line', async () => {
    const {readFinalGrades} = await import('./spatial_assessment/final-import.js');
    const file = fromCsv(
        '期末卷面分,姓名,班级,学号\n'
        + '21,"合成\n姓名",教学一班,00100\n'
        + '101,超分,教学一班,00101\n'
        + '1e1,非法分,教学一班,00102\n'
        + '65,,教学一班,00103\n'
    );
    const {rows, errors} = await readFinalGrades(file, 100);
    assert.deepEqual(rows, [{studentId: '00100', name: '合成\n姓名', className: '教学一班', score: 21}]);
    assert.equal(errors.length, 3);
    for (const [index, line] of [4, 5, 6].entries()) assert.match(errors[index], new RegExp(`第 ${line} 行`));
});

test('CSV import rejects missing or duplicate headers and malformed quoting', async () => {
    const {readFinalGrades} = await import('./spatial_assessment/final-import.js');
    for (const [source, expected] of [
        ['学号,姓名,教学班,课程总评\n01,合成,教学一班,86', /期末卷面分/],
        [headers + ',班级\n01,合成,教学一班,86,二班', /教学班.*重复/],
        [headers + '\n01,"未闭合,教学一班,86', /第 2 行/]
    ]) {
        const {rows, errors} = await readFinalGrades(fromCsv(source), 100);
        assert.deepEqual(rows, []);
        assert.match(errors.join('\n'), expected);
    }
});

test('the Excel-compatible CSV template contains UTF-8 BOM and four blank column headers', async () => {
    const {downloadFinalTemplate} = await import('./spatial_assessment/final-import.js');
    const original = globalThis.SpatialBoardData;
    try {
        let downloaded;
        globalThis.SpatialBoardData = {...original, download: (name, blob) => { downloaded = {name, blob}; }};
        downloadFinalTemplate();
        assert.match(downloaded.name, /\.csv$/);
        const bytes = new Uint8Array(await downloaded.blob.arrayBuffer());
        assert.deepEqual([...bytes.slice(0, 3)], [239, 187, 191]);
        assert.equal(new TextDecoder().decode(bytes), headers);
        assert.deepEqual(await readTemplate(bytes), {rows: [], errors: []});
    } finally {
        globalThis.SpatialBoardData = original;
    }

    async function readTemplate(bytes) {
        const {readFinalGrades} = await import('./spatial_assessment/final-import.js');
        return readFinalGrades(fromCsv(bytes), 100);
    }
});
