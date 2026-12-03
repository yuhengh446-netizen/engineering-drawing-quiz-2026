const assert = require('node:assert/strict');
const test = require('node:test');

const loadAnalysis = () => import('./spatial_assessment/final-analysis.js');
const term = { start: '2026-09-01', end: '2027-01-10' };
const student = (studentId, details = {}) => ({
    studentId, name: '测试一', className: '工图 01', score: 82, ...details
});
const attempt = (id, details = {}) => ({
    id, session_id: `session-${id}`, student_id: '', name: '测试一', className: '工图 01',
    version: 'mct-2.0', total: 25, correct: 19, band: 'A', percentile: 68,
    created_at: '2026-10-01T00:00:00Z', ...details
});

test('uses the first valid stable student-ID attempt during the term before exam day in Shanghai', async () => {
    const { reviewFinalGrades } = await loadAnalysis();
    const reviews = reviewFinalGrades([student('001'), student('002')], [
        attempt(9, { student_id: '001', created_at: '2026-10-15T00:00:00Z' }),
        attempt(2, { student_id: '001', created_at: '2026-08-31T16:00:00Z', name: '旧姓名', className: '旧班级' }),
        attempt(1, { student_id: '001', created_at: '2026-08-31T15:59:59Z' }),
        attempt(0, { student_id: '001', created_at: '2026-08-31T16:00:00Z', correct: 26 }),
        attempt(3, { student_id: '002', created_at: '2027-01-09T16:00:00Z' })
    ], term);
    assert.equal(reviews[0].status, 'matched');
    assert.equal(reviews[0].mct.id, 2);
    assert.equal(reviews[0].mct.studentId, '001');
    assert.equal(reviews[0].mct.class_name, '旧班级');
    assert.equal(reviews[0].mct.examVersion, 'mct-2.0');
    assert.equal(reviews[0].mct.accuracy, 76);
    assert.deepEqual(reviews[0].candidates.map(row => row.id), [2]);
    assert.equal(reviews[1].status, 'missing');
    assert.equal(reviews[1].mct, null);
});

test('requires manual review of normalized historical identity and omits records with conflicting student IDs', async () => {
    const { reviewFinalGrades, resolveFinalMatches } = await loadAnalysis();
    const reviews = reviewFinalGrades([student('001'), student('002')], [
        attempt(5, { name: ' 测试 一 ', className: '工图０１', created_at: '2026/10/01 15:30' }),
        attempt(4, { student_id: '099' }),
        attempt(8, { className: '工图02' }),
        attempt(6, { created_at: '2026-10-02T00:00:00Z' })
    ], term);
    assert.deepEqual(reviews.map(row => row.status), ['review', 'review']);
    assert.notEqual(reviews[0].key, reviews[1].key);
    assert.deepEqual(reviews[0].candidates.map(row => row.id), [5, 6]);
    assert.deepEqual(reviews[1].candidates.map(row => row.id), [5, 6]);
    assert.ok(reviews.every(row => row.mct === null));

    const firstKey = reviews[0].candidates[0].key;
    const conflict = resolveFinalMatches(reviews, new Map(reviews.map(row => [row.key, firstKey])));
    assert.deepEqual(conflict.map(row => row.status), ['review', 'review']);
    assert.ok(conflict.every(row => row.mct === null));

    const approved = resolveFinalMatches(reviews, { [reviews[0].key]: firstKey });
    assert.deepEqual(approved.map(row => row.status), ['matched', 'review']);
    assert.equal(approved[0].mct.id, 5);
});

test('does not reuse an MCT session with a different attempt ID or guess for duplicate roster IDs', async () => {
    const { reviewFinalGrades, resolveFinalMatches } = await loadAnalysis();
    const rows = [student('001'), student('002')];
    const mctRows = [
        attempt(4, { student_id: '001', session_id: 'shared' }),
        attempt(5, { session_id: 'shared', created_at: '2026-10-02T10:20:30Z' })
    ];
    const reviews = reviewFinalGrades(rows, mctRows, term);
    assert.equal(reviews[0].mct.id, 4);
    assert.equal(reviews[1].status, 'missing');
    const duplicateRoster = reviewFinalGrades([rows[0], rows[0]], mctRows, term);
    assert.deepEqual(duplicateRoster.map(row => row.status), ['review', 'review']);
    assert.notEqual(duplicateRoster[0].key, duplicateRoster[1].key);
    const conflict = resolveFinalMatches(duplicateRoster, Object.fromEntries(
        duplicateRoster.map(row => [row.key, row.candidates[0].key])
    ));
    assert.deepEqual(conflict.map(row => row.status), ['review', 'review']);
});

test('computes tie-aware Spearman and per-band final-score boxplot statistics, skipping absent students', async () => {
    const { summarizeFinalGrades } = await loadAnalysis();
    const paired = [10, 10, 15, 20, 20].map((correct, i) => ({
        status: 'matched',
        score: [50, 60, 60, 90, null][i],
        mct: { examVersion: 'mct-2.0', total: 25, correct, accuracy: correct * 4, band: ['B', 'B', 'A', '', 'A'][i] }
    }));
    const summary = summarizeFinalGrades(paired);
    assert.equal(summary.n, 4);
    assert.equal(summary.excluded, 1);
    assert.equal(summary.reason, null);
    assert.ok(Math.abs(summary.spearmanRho - 5 / 6) < 1e-12);
    assert.equal(summary.version, 'mct-2.0');
    assert.equal(summary.total, 25);
    assert.deepEqual(summary.groups.find(group => group.band === 'B'), {
        band: 'B', n: 2, min: 50, q1: 52.5, median: 55, q3: 57.5, max: 60,
        lowerWhisker: 50, upperWhisker: 60, outliers: []
    });
    assert.equal(summary.groups.find(group => group.band === 'A').n, 1);
    assert.equal(summary.groups.length, 2);
});

test('suppresses combined statistics across versions or sizes and handles constant scores', async () => {
    const { summarizeFinalGrades } = await loadAnalysis();
    const base = { status: 'matched', score: 80, mct: { examVersion: 'mct-2.0', total: 25, correct: 10, band: 'B' } };
    const mix = details => [base, { ...base, mct: { ...base.mct, ...details } }];
    for (const details of [{ examVersion: 'mct-3.0' }, { total: 20 }]) {
        const summary = summarizeFinalGrades(mix(details));
        assert.equal(summary.reason, 'mixed-papers');
        assert.equal(summary.n, 0);
        assert.equal(summary.spearmanRho, null);
        assert.deepEqual(summary.groups, []);
    }
    assert.equal(summarizeFinalGrades(mix({ correct: 11 })).reason, 'constant-score');
    assert.equal(summarizeFinalGrades([base]).reason, 'insufficient-data');
    assert.equal(summarizeFinalGrades(mix({ examVersion: '未知版本' })).n, 1);
});
