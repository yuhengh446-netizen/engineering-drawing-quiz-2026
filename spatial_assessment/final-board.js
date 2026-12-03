import './board-data.js';
import {reviewFinalGrades, resolveFinalMatches, summarizeFinalGrades} from './final-analysis.js';
import {downloadFinalTemplate, readFinalGrades} from './final-import.js';
import {renderFinalCharts} from './final-charts.js';

const {csvBlob, download, stamp} = globalThis.SpatialBoardData;
const noBand = '暂不分档';
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', dateStyle: 'short', timeStyle: 'short'
});
const scoreFormat = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 2});
const columns = ['姓名', '学号', '班级', 'MCT 试卷版本', 'MCT 正确率', '百分等级', 'MCT 档次', 'MCT 画像', '平均每题反应时（秒）', '期末卷面分', 'MCT 提交时间', '配对状态'];

function submissionTime(mct) {
    return mct.time || (Number.isFinite(Date.parse(mct.created_at)) ? dateFormat.format(new Date(mct.created_at)) : '');
}

function paperKey(mct) {
    return mct?.examVersion && mct.total ? JSON.stringify([mct.examVersion, mct.total]) : '';
}

function paperName(mct) {
    return mct.examVersion ? `${mct.examVersion} · ${mct.total} 题` : '版本未确认';
}

function matchLabel(row) {
    if (row.status === 'matched') return '已配对';
    if (row.status === 'review') return '待核对';
    return '无匹配 MCT';
}

function rowCells(row, forDisplay = false) {
    const {mct} = row;
    return [row.name, row.studentId, row.className, mct ? paperName(mct) : '',
        mct ? scoreFormat.format(mct.accuracy) + '%' : '', mct?.percentile ?? '', mct ? mct.band || noBand : '',
        mct?.profile || '', forDisplay && mct?.meanItemSeconds != null ? mct.meanItemSeconds.toFixed(2) : mct?.meanItemSeconds ?? '',
        row.score ?? '缺考', mct ? submissionTime(mct) : '', matchLabel(row)];
}

function tableRow(values) {
    const row = document.createElement('tr');
    for (const value of values) {
        const td = document.createElement('td');
        if (value instanceof HTMLElement) td.append(value);
        else td.textContent = value === '' || value == null ? '—' : value;
        row.append(td);
    }
    return row;
}

function setOptions(control, items) {
    control.replaceChildren(control.options[0], ...items.map(([value, label]) => new Option(label, value)));
    control.selectedIndex = 0;
}

export function createFinalBoard(root, getMctRows) {
    const find = id => root.querySelector('#' + id);
    const [overviewTab, finalTab] = ['mctOverviewTab', 'mctFinalTab'].map(find);
    const [overviewPane, finalPane] = ['mctOverviewPane', 'mctFinalPane'].map(find);
    const form = find('finalImport');
    const fileInput = find('finalFile');
    const previewButton = find('finalPreview');
    const status = find('finalImportStatus');
    const empty = find('finalEmpty');
    const previewPane = find('finalPreviewPane');
    const commitButton = find('finalCommit');
    const analysisPane = find('finalAnalysisPane');
    const reviewBody = find('finalReviewRows');
    const classFilter = find('finalClass');
    const versionFilter = find('finalVersion');
    const exportButton = find('finalExport');
    const resultsBody = find('finalRows');
    const scatter = find('finalScatter');
    const box = find('finalBox');
    const charts = [scatter, box];
    let generation = 0;
    let pending;
    let committed;
    let visible = [];
    const selections = new Map();

    function selectTab(showFinal) {
        for (const [tab, pane, selected] of [[overviewTab, overviewPane, !showFinal], [finalTab, finalPane, showFinal]]) {
            tab.setAttribute('aria-selected', String(selected));
            tab.tabIndex = selected ? 0 : -1;
            pane.hidden = !selected;
        }
    }

    overviewTab.addEventListener('click', () => selectTab(false));
    finalTab.addEventListener('click', () => selectTab(true));
    for (const tab of [overviewTab, finalTab]) {
        tab.addEventListener('keydown', event => {
            const targets = {ArrowLeft: tab === overviewTab ? finalTab : overviewTab,
                ArrowRight: tab === overviewTab ? finalTab : overviewTab, Home: overviewTab, End: finalTab};
            const target = targets[event.key];
            if (!target) return;
            event.preventDefault();
            selectTab(target === finalTab);
            target.focus();
        });
    }

    function setStatus(message, kind = '') {
        status.textContent = message;
        status.dataset.kind = kind;
        status.hidden = !message;
    }

    function clearPreview() {
        generation++;
        pending = undefined;
        selections.clear();
        reviewBody.replaceChildren();
        find('finalPreviewSummary').textContent = '';
        previewPane.hidden = true;
        commitButton.disabled = true;
        empty.hidden = Boolean(committed);
        previewButton.disabled = false;
    }

    function reset() {
        committed = undefined;
        visible = [];
        form.reset();
        clearPreview();
        setStatus('');
        analysisPane.hidden = true;
        for (const target of [resultsBody, ...charts]) target.replaceChildren();
        find('finalOverview').textContent = '';
        find('finalSample').textContent = '';
        setOptions(classFilter, []);
        setOptions(versionFilter, []);
        exportButton.disabled = true;
        selectTab(false);
    }

    function renderPreview() {
        const fragment = document.createDocumentFragment();
        let automatic = 0;
        let needsReview = 0;
        let absent = 0;
        for (const row of pending.reviews) {
            let control = '—';
            if (row.status === 'matched') automatic++;
            if (row.score == null) absent++;
            if (row.status === 'review') {
                needsReview++;
                control = document.createElement('select');
                control.setAttribute('aria-label', `核对 ${row.name}（${row.studentId}）的 MCT 作答`);
                control.add(new Option('暂不配对', ''));
                for (const candidate of row.candidates) {
                    control.add(new Option(`${submissionTime(candidate)} · ${paperName(candidate)} · ${candidate.correct}/${candidate.total}`, candidate.key));
                }
                control.addEventListener('change', () => selections.set(row.key, control.value));
            }
            fragment.append(tableRow([`${row.name}（${row.studentId}，${row.className}）`, row.score ?? '缺考',
                row.mct ? `${submissionTime(row.mct)} · ${paperName(row.mct)}` : row.candidates.length + ' 条',
                row.status === 'matched' ? '学号已配对' : matchLabel(row), control]));
        }
        reviewBody.replaceChildren(fragment);
        find('finalPreviewSummary').textContent = `共 ${pending.reviews.length} 人 · 学号已配对 ${automatic} 人 · 待核对 ${needsReview} 人 · 无匹配 ${pending.reviews.length - automatic - needsReview} 人 · 缺考 ${absent} 人`;
        previewPane.hidden = false;
        commitButton.disabled = false;
        empty.hidden = true;
    }

    function renderAnalysis() {
        const {term, course, maxScore, rows} = committed;
        visible = rows.filter(row => (!classFilter.value || row.className === classFilter.value) &&
            (!versionFilter.value || paperKey(row.mct) === versionFilter.value));
        const matched = visible.filter(row => row.status === 'matched');
        const scored = matched.filter(row => row.score != null && paperKey(row.mct));
        find('finalOverview').textContent = `${term} · ${course} · 卷面满分 ${maxScore} · 当前名单 ${visible.length} 人 · 已配对 ${matched.length} 人`;
        const fragment = document.createDocumentFragment();
        for (const row of visible) fragment.append(tableRow(rowCells(row, true)));
        if (!visible.length) {
            const emptyRow = tableRow(['当前筛选下没有记录。']);
            emptyRow.cells[0].colSpan = columns.length;
            fragment.append(emptyRow);
        }
        resultsBody.replaceChildren(fragment);
        exportButton.disabled = !visible.length;

        const summary = summarizeFinalGrades(scored);
        const sample = find('finalSample');
        if (summary.reason === 'mixed-papers' || !summary.n) {
            for (const chart of charts) chart.replaceChildren();
            sample.textContent = summary.reason === 'mixed-papers' ?
                '当前有多种试卷版本或题数，请选择一个试卷分组查看图表。' :
                '当前筛选下暂无已配对、期末分有效且试卷版本明确的记录。';
            return;
        }
        const correlation = summary.spearmanRho == null ?
            '配对少于 3 人或某项成绩全部相同，暂无法计算 Spearman ρ。' :
            `Spearman ρ = ${summary.spearmanRho.toFixed(3)}`;
        sample.textContent = `${paperName(scored[0].mct)} · 图表样本 ${summary.n} 人 · ${correlation}`;
        renderFinalCharts(scatter, box, scored, summary.groups, maxScore);
    }

    find('finalTemplate').addEventListener('click', downloadFinalTemplate);
    form.addEventListener('input', () => {
        clearPreview();
        setStatus('');
    });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        clearPreview();
        const token = generation;
        const term = find('finalTerm').value.trim();
        const course = find('finalCourse').value.trim();
        const start = find('finalStart').value;
        const end = find('finalEnd').value;
        const maxScore = Number(find('finalMax').value);
        const file = fileInput.files[0];
        if (!term || !course || !file || !Number.isFinite(maxScore) || maxScore <= 0) {
            setStatus('请填写学期、课程和卷面满分，再选择成绩文件。', 'error');
            return;
        }
        if (!start || !end || start >= end) {
            setStatus('期末考试日期须晚于 MCT 采集起始日期。', 'error');
            return;
        }
        previewButton.disabled = true;
        setStatus('正在本机读取并核对成绩…');
        try {
            const {rows, errors} = await readFinalGrades(file, maxScore);
            if (token !== generation) return;
            if (errors.length || !rows.length) {
                const messages = errors.slice(0, 8);
                if (errors.length > 8) messages.push(`另有 ${errors.length - 8} 项错误。`);
                setStatus(messages.join('\n') || '成绩表中没有可导入的学生，请填写模板后重试。', 'error');
                return;
            }
            pending = {term, course, maxScore, reviews: reviewFinalGrades(rows, getMctRows(), {start, end})};
            renderPreview();
            setStatus('');
        } catch {
            if (token === generation) setStatus('读取失败。请确认文件格式，或使用下载的 CSV 模板重试。', 'error');
        } finally {
            if (token === generation) previewButton.disabled = false;
        }
    });

    commitButton.addEventListener('click', () => {
        if (!pending) return;
        const {term, course, maxScore, reviews} = pending;
        const rows = resolveFinalMatches(reviews, selections);
        if (rows.some(row => selections.get(row.key) && row.status === 'review')) {
            setStatus('同一条 MCT 作答只能配对一次，请调整重复的候选后再确认。', 'error');
            return;
        }
        committed = {term, course, maxScore, rows};
        clearPreview();
        fileInput.value = '';
        setStatus('已导入本次分析。');
        const classes = [...new Set(rows.map(row => row.className))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
        const papers = new Map();
        for (const {mct} of rows) {
            if (paperKey(mct)) papers.set(paperKey(mct), paperName(mct));
        }
        setOptions(classFilter, classes.map(value => [value, value]));
        setOptions(versionFilter, [...papers].sort((a, b) => a[1].localeCompare(b[1], 'zh-CN')));
        analysisPane.hidden = false;
        renderAnalysis();
    });

    for (const control of [classFilter, versionFilter]) control.addEventListener('change', renderAnalysis);
    exportButton.addEventListener('click', () => {
        if (!visible.length) return;
        const {term, course} = committed;
        download('MCT-期末成绩关联-' + stamp() + '.csv',
            csvBlob([['学期', '课程', ...columns], ...visible.map(row => [term, course, ...rowCells(row)])]));
    });

    return {reset};
}
