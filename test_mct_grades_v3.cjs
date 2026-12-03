const assert = require('node:assert/strict');
const {test} = require('node:test');
require('./spatial_assessment/grades.js');
const grades = globalThis.SpatialGrades;

test('MCT bands use the four profiles from the revised report', () => {
    assert.deepEqual(grades.profiles, {
        S: '卓越精研型', A: '良好胜任型', B: '临界直觉型', C: '空间薄弱型'
    });
});

test('mean item time uses responses to all items and is expressed in seconds', () => {
    const trials = [{no: 1, item_id: 'A', correct: true, rt_ms: '1000'},
                    {no: 2, item_id: 'B', correct: false, rt_ms: 2500}];
    assert.equal(grades.meanItemSeconds({total: 2, trials, duration_sec: 600}), 1.75);
    assert.equal(grades.meanItemSeconds({mean_item_seconds: 2.375}), 2.375);
});

test('missing, invalid or duplicated item times leave the time unavailable', () => {
    assert.equal(grades.meanItemSeconds(undefined), null);
    assert.equal(grades.meanItemSeconds(null), null);
    for (const rt_ms of [null, '', 0, -20, true, '0x30', 'Infinity', Infinity]) {
        assert.equal(grades.meanItemSeconds({total: 1, trials: [{rt_ms}]}), null);
    }
    assert.equal(grades.meanItemSeconds({total: 2, duration_sec: 42}), null);
    assert.equal(grades.meanItemSeconds({total: 2, trials: [{rt_ms: 42}]}), null);
    for (const key of ['no', 'item_id']) {
        const trials = [{[key]: '1', rt_ms: 10}, {[key]: 1, rt_ms: 20}];
        assert.equal(grades.meanItemSeconds({total: 2, trials}), null);
    }
});
