(function (root) {
  'use strict';

  const minimum = 20;
  const parts = ['spatial', 'mct'];
  const bands = ['S', 'A', 'B', 'C'];
  const profiles = Object.freeze({
    S: '卓越精研型', A: '良好胜任型', B: '临界直觉型', C: '空间薄弱型'
  });

  function positiveNumber(value) {
    if (typeof value === 'string') {
      const decimal = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;
      if (!decimal.test(value.trim())) return null;
      value = Number(value);
    }
    return Number.isFinite(value) && value > 0 ? value : null;
  }

  function meanItemSeconds(row) {
    if (!row) return null;
    const aggregate = positiveNumber(row.mean_item_seconds);
    if (aggregate !== null) return aggregate;
    const trials = row.trials;
    if (!Array.isArray(trials) || trials.length !== positiveNumber(row.total)) return null;
    const seen = {no: new Set(), item_id: new Set()};
    let seconds = 0;
    for (const trial of trials) {
      const milliseconds = positiveNumber(trial?.rt_ms);
      if (milliseconds === null) return null;
      for (const key of Object.keys(seen)) {
        const id = String(trial[key] ?? '').trim();
        if (!id) continue;
        if (seen[key].has(id)) return null;
        seen[key].add(id);
      }
      seconds += milliseconds / 1000;
    }
    return seconds / trials.length;
  }

  function assign(sessions) {
    const cohorts = new Map();
    for (const session of sessions) {
      session.grades = {};
      for (const part of parts) {
        const row = session.parts[part];
        if (!row) continue;
        const version = String(row.summary?.exam_version || '').trim();
        const total = Number(row.total);
        const correct = Number(row.correct);
        if (!version || row.correct == null || String(row.correct).trim() === '' ||
            !Number.isSafeInteger(correct) || !Number.isSafeInteger(total) ||
            total < 1 || correct < 0 || correct > total) continue;
        const key = JSON.stringify([part, version, total]);
        if (!cohorts.has(key)) cohorts.set(key, {part, version, total, entries: []});
        cohorts.get(key).entries.push({session, correct});
      }
    }
    const report = [];
    for (const {part, version, total, entries} of cohorts.values()) {
      entries.sort((a, b) => a.correct - b.correct);
      const n = entries.length;
      const counts = {S: 0, A: 0, B: 0, C: 0};
      const reason = n < minimum ? '样本不足' : entries[0].correct === entries[n - 1].correct ? '全组同分' : '';
      if (!reason) {
        for (let first = 0; first < n;) {
          let end = first + 1;
          while (end < n && entries[end].correct === entries[first].correct) end++;
          const percentile = 50 * (first + end) / n;
          const band = percentile >= 75 ? 'S' : percentile >= 50 ? 'A' : percentile >= 25 ? 'B' : 'C';
          counts[band] += end - first;
          for (let i = first; i < end; i++) {
            entries[i].session.grades[part] = {band, percentile, version, n};
          }
          first = end;
        }
      }
      report.push({part, version, total, n, counts, reason});
    }
    return report.sort((a, b) => a.part.localeCompare(b.part) || a.version.localeCompare(b.version) || a.total - b.total);
  }

  root.SpatialGrades = {assign, minimum, bands, profiles, meanItemSeconds};
}(globalThis));
