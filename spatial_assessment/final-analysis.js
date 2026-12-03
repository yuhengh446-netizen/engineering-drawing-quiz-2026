const bands = ['S', 'A', 'B', 'C'];

const text = value => String(value ?? '').trim();
const identity = value => text(value).normalize('NFKC').replace(/\s+/g, '').toLowerCase();
const studentIdOf = row => [row.studentId, row.student_id, row.student_no].map(text).find(Boolean) || '';

function nameAndClass(name, className) {
    const names = [identity(name), identity(className)];
    return names.every(Boolean) ? JSON.stringify(names) : '';
}

function examVersionOf(row) {
    const version = text(row.examVersion ?? row.exam_version ?? row.version ?? row.summary?.exam_version);
    const unknown = /^(?:[-—]+|unknown(?:[-_ ]version)?|unconfirmed|n\/a|null|undefined|版本未确认|未确认|版本未知|未知版本|未知)$/i;
    return unknown.test(version) ? '' : version;
}

function scoreOf(row) {
    const correct = Number(row.correct);
    const total = Number(row.total);
    if (!text(row.correct) || !Number.isSafeInteger(correct) || !Number.isSafeInteger(total) ||
        total < 1 || correct < 0 || correct > total) return null;
    return {correct, total, accuracy: correct * 100 / total};
}

function shanghaiMidnight(value) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return NaN;
    const midnight = Date.parse(value + 'T00:00:00Z');
    return Number.isFinite(midnight) && new Date(midnight).toISOString().slice(0, 10) === value
        ? midnight - 8 * 60 * 60 * 1000 : NaN;
}

function submissionTime(value) {
    const dateTime = /^(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[T\s,]+(\d{2}:\d{2})(:\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/i;
    const fields = dateTime.exec(value);
    if (!fields) return NaN;
    const [, year, month, day, minutes = '00:00', seconds = '', zone = '+08:00'] = fields;
    const date = [year, month.padStart(2, '0'), day.padStart(2, '0')].join('-');
    return Number.isFinite(shanghaiMidnight(date)) ? Date.parse(date + 'T' + minutes + seconds + zone) : NaN;
}

function attemptsWithin(mctRows, start, end) {
    const candidates = new Map();
    const conflicting = new Set();
    for (const [index, row] of mctRows.entries()) {
        const score = scoreOf(row);
        const createdAt = text(row.created_at ?? row.createdAt ?? row.submitted_at ?? row.submittedAt ?? row.time);
        const submitted = submissionTime(createdAt);
        if (!score || !Number.isFinite(submitted) || submitted < start || submitted >= end) continue;

        const session = text(row.session_id ?? row.sessionId);
        const id = row.id ?? (session || null);
        const key = session ? 'session:' + session : text(id) ? 'record:' + id : 'record-index:' + index;
        const studentId = studentIdOf(row);
        const previous = candidates.get(key);
        const stableId = identity(studentId);
        if (previous?.stableId && stableId && previous.stableId !== stableId) conflicting.add(key);
        // A session with an explicit identity must not be offered as a historical alternative.
        if (previous && (previous.stableId && !stableId ||
            Boolean(previous.stableId) === Boolean(stableId) && previous.submitted <= submitted)) continue;

        candidates.set(key, {submitted, stableId, row: {
            ...row, ...score, id, key, studentId, name: text(row.name), class_name: text(row.class_name ?? row.className),
            examVersion: examVersionOf(row), band: text(row.band), percentile: row.percentile ?? null, created_at: createdAt
        }});
    }
    for (const key of conflicting) candidates.delete(key);
    return [...candidates.values()].sort((first, next) => first.submitted - next.submitted);
}

export function reviewFinalGrades(finalRows, mctRows, {start, end} = {}) {
    const beginning = shanghaiMidnight(start);
    const deadline = shanghaiMidnight(end);
    const attempts = beginning < deadline ? attemptsWithin(mctRows, beginning, deadline) : [];
    const firstById = new Map();
    const historicalByName = new Map();
    for (const {row, stableId} of attempts) {
        if (stableId) {
            if (!firstById.has(stableId)) firstById.set(stableId, row);
            continue;
        }
        const historicalKey = nameAndClass(row.name, row.class_name);
        if (!historicalKey) continue;
        if (!historicalByName.has(historicalKey)) historicalByName.set(historicalKey, []);
        historicalByName.get(historicalKey).push(row);
    }

    const rosterIds = new Map();
    for (const row of finalRows) {
        const id = identity(studentIdOf(row));
        if (id) rosterIds.set(id, (rosterIds.get(id) || 0) + 1);
    }
    return finalRows.map((row, index) => {
        const id = identity(studentIdOf(row));
        const first = firstById.get(id);
        const key = id && rosterIds.get(id) === 1 ? 'student:' + id : 'roster-index:' + index;
        if (first && rosterIds.get(id) === 1) return {...row, key, status: 'matched', candidates: [first], mct: first};

        const historicalKey = nameAndClass(row.name, row.className ?? row.class_name);
        const candidates = first ? [first] : [...(historicalByName.get(historicalKey) || [])];
        // Same name and class can identify review candidates but cannot prove a student's identity.
        return {...row, key, status: candidates.length ? 'review' : 'missing', candidates, mct: null};
    });
}

export function resolveFinalMatches(reviews, selections = {}) {
    const used = new Map();
    const requested = new Map();
    for (const row of reviews) {
        if (row.status === 'matched' && row.mct) {
            used.set(row.mct.key, (used.get(row.mct.key) || 0) + 1);
            continue;
        }
        if (row.status !== 'review') continue;
        const selectedKey = selections instanceof Map ? selections.get(row.key) : selections[row.key];
        const selection = row.candidates.find(candidate => candidate.key === selectedKey);
        if (!selection) continue;
        requested.set(row.key, selection);
        used.set(selection.key, (used.get(selection.key) || 0) + 1);
    }
    return reviews.map(row => {
        const mct = requested.get(row.key);
        return mct && used.get(mct.key) === 1 ? {...row, status: 'matched', mct} : row;
    });
}

function averageRanks(values) {
    const ordered = values.map((value, index) => ({value, index})).sort((a, b) => a.value - b.value);
    const ranks = new Array(values.length);
    for (let first = 0; first < ordered.length;) {
        let end = first + 1;
        while (end < ordered.length && ordered[end].value === ordered[first].value) end++;
        const rank = (first + 1 + end) / 2;
        for (let i = first; i < end; i++) ranks[ordered[i].index] = rank;
        first = end;
    }
    return ranks;
}

function spearman(pairs) {
    const mctRanks = averageRanks(pairs.map(row => row.correct));
    const finalRanks = averageRanks(pairs.map(row => row.score));
    const mean = (pairs.length + 1) / 2;
    let covariance = 0;
    let mctVariance = 0;
    let finalVariance = 0;
    for (const [index, rank] of mctRanks.entries()) {
        const mctDelta = rank - mean;
        const finalDelta = finalRanks[index] - mean;
        covariance += mctDelta * finalDelta;
        mctVariance += mctDelta ** 2;
        finalVariance += finalDelta ** 2;
    }
    if (!mctVariance || !finalVariance) return null;
    return Math.max(-1, Math.min(1, covariance / Math.sqrt(mctVariance * finalVariance)));
}

function quantile(sorted, probability) {
    const position = (sorted.length - 1) * probability;
    const left = Math.floor(position);
    const right = Math.ceil(position);
    return sorted[left] + (sorted[right] - sorted[left]) * (position - left);
}

function boxplot(band, scores) {
    const sorted = scores.slice().sort((a, b) => a - b);
    const q1 = quantile(sorted, 0.25);
    const q3 = quantile(sorted, 0.75);
    const fence = 1.5 * (q3 - q1);
    const inliers = sorted.filter(score => score >= q1 - fence && score <= q3 + fence);
    return {
        band, n: sorted.length, min: sorted[0], q1, median: quantile(sorted, 0.5), q3, max: sorted.at(-1),
        lowerWhisker: inliers[0], upperWhisker: inliers.at(-1),
        outliers: sorted.filter(score => score < q1 - fence || score > q3 + fence)
    };
}

export function summarizeFinalGrades(pairedRows) {
    const pairs = [];
    const papers = new Set();
    for (const row of pairedRows) {
        if (!row.mct || !Number.isFinite(row.score) || row.score < 0) continue;
        const paper = examVersionOf(row.mct);
        const mct = scoreOf(row.mct);
        if (!paper || !mct) continue;
        papers.add(JSON.stringify([paper, mct.total]));
        pairs.push({correct: mct.correct, score: row.score, band: row.mct.band});
    }
    if (papers.size > 1) return {
        n: 0, spearmanRho: null, groups: [], reason: 'mixed-papers', version: '', total: null, excluded: pairedRows.length
    };

    const n = pairs.length;
    const [version, total] = papers.size ? JSON.parse(papers.values().next().value) : ['', null];
    const spearmanRho = n >= 2 ? spearman(pairs) : null;
    const reason = n < 2 ? 'insufficient-data' : spearmanRho === null ? 'constant-score' : null;
    const groups = [];
    for (const band of bands) {
        const scores = pairs.filter(row => row.band === band).map(row => row.score);
        if (scores.length) groups.push(boxplot(band, scores));
    }
    return {n, spearmanRho, groups, reason, version, total, excluded: pairedRows.length - n};
}
