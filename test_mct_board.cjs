const assert = require('node:assert/strict');
const {test} = require('node:test');

test('MCT dashboard retains fields required to pair scores with a final roster', async () => {
    const {buildMctBoard} = await import('./spatial_assessment/mct-board.js');
    const timestamp = '2026-10-01T10:00:00Z';
    const {rows: [row]} = buildMctBoard([{
        part: 'mct', id: 'mct-1', session_id: 'session-1', student_id: '001A',
        created_at: timestamp, total: 25, correct: 22, summary: {exam_version: 'fixture'}
    }]);
    assert.deepEqual([row.id, row.studentId, row.created_at, row.total], ['mct-1', '001A', timestamp, 25]);
});

test('MCT grades use latest MCT rows and complete version/question-count groups', async () => {
    const {buildMctBoard, filterMctRows} = await import('./spatial_assessment/mct-board.js');
    const row = (id, correct, total = 25, version = 'mct-2.0') => ({
        id, session_id: String(id), part: 'mct', name: '学生' + id,
        class_name: id === 3 ? '环境01' : '机械01', correct, total,
        summary: {exam_version: version}, created_at: '2026-11-01T10:00:00Z'
    });
    const records = Array.from({length: 20}, (_, i) => row(i + 1, 2 * Math.floor(i / 2)));
    records.push({...row(90, 25), session_id: '3', created_at: '2026-10-01T10:00:00Z'});
    records.push({...row(91, 25), part: 'spatial', session_id: '3', created_at: '2026-12-01T10:00:00Z'});
    records.push(row(92, 20, 24), row(93, 20, 25, 'legacy'), row(94, 20, 25, ''));
    for (let i = 100; i < 120; i++) records.push(row(i, 8, 25, 'all-tied'));
    const {rows, groups} = buildMctBoard(records);
    assert.equal(rows.length, 43);
    assert.deepEqual(groups.map(group => group.n).sort((a, b) => a - b), [1, 1, 20, 20]);
    const tied = rows.filter(r => r.session_id === '3' || r.session_id === '4');
    assert.deepEqual(tied.map(r => [r.band, r.percentile]), [['C', 15], ['C', 15]]);
    assert.equal(rows.find(r => r.session_id === '6').band, 'B');
    assert.equal(rows.find(r => r.session_id === '16').band, 'S');
    assert.ok(rows.filter(r => Number(r.session_id) >= 92).every(r => r.band === ''));
    assert.deepEqual(filterMctRows(rows, {college: '环境科学与工程学院', band: 'C'}).map(r => r.percentile), [15]);
    assert.equal(filterMctRows(rows, {version: 'legacy', band: 'ungraded'}).length, 1);
    assert.equal(filterMctRows(rows, {query: '机械01', version: 'mct-2.0', band: 'S'}).length, 6);
});

test('MCT profiles follow the full-group percentile independently of mean response time', async () => {
    const {buildMctBoard, filterMctRows} = await import('./spatial_assessment/mct-board.js');
    const records = Array.from({length: 20}, (_, i) => ({
        session_id: String(i), part: 'mct', total: 25, correct: Math.floor(i / 2),
        summary: {exam_version: 'fixture'}, class_name: i % 2 ? '机械01' : '机械02',
        mean_item_seconds: i === 19 ? 40 : null,
        trials: i === 18 ? Array.from({length: 25}, () => ({rt_ms: 1500})) : []
    }));
    const {rows} = buildMctBoard(records);
    assert.deepEqual([...new Set(rows.map(row => row.profile))], ['空间薄弱型', '临界直觉型', '良好胜任型', '卓越精研型']);
    assert.equal(rows[0].meanItemSeconds, null);
    assert.equal(rows[18].meanItemSeconds, 1.5);
    assert.equal(rows[19].meanItemSeconds, 40);
    assert.equal(rows[18].percentile, rows[19].percentile);
    assert.deepEqual([rows[18].profile, rows[19].profile], ['卓越精研型', '卓越精研型']);
    assert.ok(filterMctRows(rows, {query: '机械01', band: 'A'}).every(row => row.profile === '良好胜任型'));
    const {rows: [ungraded]} = buildMctBoard(records.slice(-1));
    assert.deepEqual([ungraded.band, ungraded.profile, ungraded.meanItemSeconds], ['', '', 40]);
});

test('MCT includes percentiles of exactly 25, 50 and 75 in the upper band', async () => {
    const {buildMctBoard} = await import('./spatial_assessment/mct-board.js');
    const records = Array.from({length: 20}, (_, index) => ({
        part: 'mct', session_id: String(index), total: 25,
        correct: [5, 10, 15].includes(index) ? index - 1 : index,
        summary: {exam_version: 'fixture-version'}
    }));
    const {rows} = buildMctBoard(records);
    for (const [index, expected] of [[4, ['B', 25]], [9, ['A', 50]], [14, ['S', 75]]]) {
        assert.deepEqual(rows.slice(index, index + 2).map(row => [row.band, row.percentile]), [expected, expected]);
    }
});

test('the shared results reader filters MCT before paging through the cloud rows', async () => {
    await import('./spatial_assessment/board-data.js');
    const {fetchResults} = globalThis.SpatialBoardData;
    const calls = [];
    const database = {
        from(table) {
            assert.equal(table, 'results');
            return {
                select(columns) { assert.equal(columns, 'id,part'); return this; },
                eq(column, value) { assert.deepEqual([column, value], ['part', 'mct']); return this; },
                order(column, options) { assert.equal(options.ascending, false); calls.push(column); return this; },
                async range(from, to) {
                    calls.push([from, to]);
                    return {data: Array.from({length: from ? 1 : 1000}, (_, index) => ({id: 1001 - from - index}))};
                }
            };
        }
    };
    const records = await fetchResults({database}, {part: 'mct', columns: 'id,part'});
    assert.equal(records.length, 1001);
    assert.deepEqual(records.slice(-2), [{id: 2}, {id: 1}]);
    assert.deepEqual(calls, ['created_at', 'id', [0, 999], 'created_at', 'id', [1000, 1999]]);
});
