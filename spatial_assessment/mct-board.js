import './grades.js';
import './board-data.js';
import {createFinalBoard} from './final-board.js';

const {assign, bands, meanItemSeconds, profiles} = globalThis.SpatialGrades;
const {collegeOf, download, csvBlob, stamp, exportXlsx} = globalThis.SpatialBoardData;
const missingVersion = '版本未确认';
const ungraded = '暂不分档';
const columns = ['姓名', '学院', '班级', '试卷版本', '答对题数', '正确率', '百分等级', '档次', 'MCT 画像', '平均每题反应时（秒）', '提交时间'];
const mctApi = './spatial-assessment/mct/';
const accessMessages = new Map([
    ['invalid_passcode', '口令不正确，请核对后重试。'],
    ['passcode_unconfigured', '成绩访问口令尚未配置，请联系管理员。'],
    ['source_unconfigured', 'WorkBuddy 成绩数据源尚未配置，请联系管理员。'],
    ['source_forbidden', 'WorkBuddy 当前未授权读取成绩，请联系管理员。'],
    ['source_unavailable', '暂时无法读取 WorkBuddy 成绩，请稍后重试。']
]);
let workbookLoad;
const timeFormat = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
});
const shareFormat = new Intl.NumberFormat('zh-CN', {style: 'percent', maximumFractionDigits: 1});

function loadWorkbook() {
    if (globalThis.XLSX) return Promise.resolve();
    if (!workbookLoad) {
        const script = document.createElement('script');
        script.src = 'https://cdn.jsdelivr.net/npm/xlsx@0.18.5/dist/xlsx.full.min.js';
        script.integrity = 'sha384-vtjasyidUo0kW94K5MXDXntzOJpQgBKXmE7e2Ga4LG0skTTLeBi97eFAXsqewJjw';
        script.crossOrigin = 'anonymous';
        workbookLoad = new Promise((resolve, reject) => {
            const failed = () => reject(new Error('组件加载失败'));
            script.onload = () => globalThis.XLSX ? resolve() : failed();
            script.onerror = failed;
            document.head.append(script);
        }).catch(error => {
            workbookLoad = undefined;
            script.remove();
            throw error;
        });
    }
    return workbookLoad;
}

function confirmedVersion(value) {
    const version = typeof value === 'string' ? value.trim() : '';
    return /^(?:[-—]+|unknown|unknown[-_ ]version|unconfirmed|n\/a|null|undefined|(?:版本)?(?:未知|未确认))$/i.test(version)
        ? '' : version;
}

export function buildMctBoard(records) {
    const latest = new Map();
    // Cloud rows are ordered by submission time and ID. Keep that order for equal timestamps.
    for (const row of records) {
        const id = String(row?.session_id ?? '').trim();
        if (row?.part !== 'mct' || !id) continue;
        const previous = latest.get(id);
        if (previous && (Date.parse(previous.created_at) || 0) >= (Date.parse(row.created_at) || 0)) continue;
        latest.set(id, row);
    }
    const sessions = [...latest.values()].map(row => ({
        parts: {mct: {...row, summary: {...row.summary, exam_version: confirmedVersion(row.summary?.exam_version)}}}
    }));
    const groups = assign(sessions);
    const rows = sessions.map(({parts: {mct: row}, grades: {mct: grade}}) => {
        const correct = Number(row.correct);
        const total = Number(row.total);
        const hasScore = String(row.correct ?? '').trim() !== '' && Number.isSafeInteger(correct) &&
            Number.isSafeInteger(total) && total > 0 && correct >= 0 && correct <= total;
        return {
            id: row.id,
            session_id: row.session_id,
            studentId: String(row.studentId ?? row.student_id ?? row.student_no ?? '').trim(),
            name: String(row.name ?? '').trim(),
            className: String(row.class_name ?? '').trim(),
            college: collegeOf(row.class_name),
            version: row.summary.exam_version,
            correct: hasScore ? correct : null,
            total: hasScore ? total : null,
            rate: hasScore ? (100 * correct / total).toFixed(2) + '%' : '',
            band: grade?.band ?? '',
            percentile: grade?.percentile ?? null,
            profile: profiles[grade?.band] ?? '',
            meanItemSeconds: meanItemSeconds(row),
            created_at: row.created_at ?? '',
            time: Number.isFinite(Date.parse(row.created_at)) ? timeFormat.format(new Date(row.created_at)) : '',
        };
    });
    return {rows, groups};
}

const normalize = value => value.toLowerCase().replace(/\s+/g, '');

export function filterMctRows(rows, {query = '', college = '', version = '', band = ''} = {}) {
    const keyword = normalize(query);
    return rows.filter(row =>
        (!keyword || normalize(row.name).includes(keyword) || normalize(row.className).includes(keyword)) &&
        (!college || row.college === college) &&
        (!version || (row.version || missingVersion) === version) &&
        (!band || (row.band || 'ungraded') === band));
}

function cells(row) {
    return [
        row.name, row.college, row.className, row.version || missingVersion, row.correct, row.rate,
        row.percentile, row.band || ungraded, row.profile, row.meanItemSeconds, row.time
    ];
}

function submitAccess(action, body, signal) {
    return fetch(mctApi + action, {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
        signal, cache: 'no-store'
    });
}

async function responseMessage(response, fallback) {
    const data = await response.json().catch(() => null);
    if (accessMessages.has(data?.code)) return accessMessages.get(data.code);
    if (response.status === 429) return '尝试次数过多，请稍后重试。';
    return typeof data?.message === 'string' && data.message ? data.message : fallback;
}

export function createMctBoard(root) {
    const find = id => root.querySelector('#' + id);
    const controls = {
        search: find('mctSearch'), college: find('mctCollege'), version: find('mctVersion'), band: find('mctBand'),
        csv: find('mctCsv'), excel: find('mctExcel'), login: find('mctLogin'),
        passcode: find('mctPasscode'), lock: find('mctLock')
    };
    for (const option of controls.band.options) {
        if (!profiles[option.value]) continue;
        const label = option.value + ' 档 · ' + profiles[option.value];
        option.textContent = label;
        find('mctCount' + option.value).previousElementSibling.textContent = label;
    }
    const sections = {
        login: find('mctAuth'), ready: find('mctData'), retry: find('mctRetry')
    };
    const pie = find('mctPie');
    const legend = find('mctLegend');
    const chartContent = find('mctChartContent');
    const chartEmpty = find('mctChartEmpty');
    let lifetime = new AbortController();
    let loading = false;
    let exporting = false;
    let allRows = [];
    let visibleRows = [];
    const finalBoard = createFinalBoard(root, () => allRows);

    function setState(state, message = '') {
        for (const [name, element] of Object.entries(sections)) element.hidden = name !== state;
        controls.lock.hidden = state !== 'ready';
        setStatus(message);
    }

    function setStatus(message) {
        const status = find('mctStatus');
        status.hidden = !message;
        status.textContent = message;
    }

    function setAuthMessage(message) {
        find('mctAuthMessage').textContent = message;
    }

    function clearRows() {
        finalBoard.reset();
        allRows = [];
        visibleRows = [];
        find('mctRows').replaceChildren();
        find('mctGroups').replaceChildren();
        find('mctGroupCount').textContent = '';
        find('mctVisibleCount').textContent = '';
        find('mctExportStatus').textContent = '';
        find('mctTotal').textContent = '—';
        for (const band of bands) find('mctCount' + band).textContent = '—';
        pie.style.removeProperty('--mct-pie-fill');
        legend.replaceChildren();
        chartContent.hidden = true;
        chartEmpty.hidden = true;
        for (const control of [controls.college, controls.version]) control.replaceChildren(control.options[0]);
        for (const control of [controls.search, controls.band]) control.value = '';
        controls.csv.disabled = true;
        controls.excel.disabled = true;
    }

    function reset() {
        lifetime.abort();
        lifetime = new AbortController();
        loading = false;
        exporting = false;
        controls.login.disabled = false;
        controls.lock.disabled = false;
        controls.passcode.value = '';
        setAuthMessage('');
        clearRows();
        setState('loading', '正在检查成绩访问权限…');
    }

    function setOptions(control, values) {
        const options = [...new Set(values)].sort((a, b) => a.localeCompare(b, 'zh-CN'));
        control.replaceChildren(control.options[0], ...options.map(value => new Option(value, value)));
    }

    function renderRows() {
        visibleRows = filterMctRows(allRows, {
            query: controls.search.value, college: controls.college.value,
            version: controls.version.value, band: controls.band.value
        });
        const body = document.createDocumentFragment();
        for (const row of visibleRows) {
            const tr = document.createElement('tr');
            for (const [index, value] of cells(row).entries()) {
                const td = tr.insertCell();
                if (index === 7) {
                    const badge = document.createElement('span');
                    badge.className = 'learning-badge';
                    if (row.band === 'S' || row.band === 'A') badge.classList.add('success');
                    if (!row.band) badge.classList.add('warning');
                    badge.textContent = value;
                    td.append(badge);
                } else if (index === 9 && value != null) {
                    td.textContent = value.toFixed(2);
                } else if (index === 6 && value !== null) {
                    const rounded = Number(value.toFixed(2));
                    // Keep a displayed rank on the correct side of its band boundary.
                    td.textContent = rounded > value && [25, 50, 75, 100].includes(rounded) ? value : rounded;
                } else {
                    td.textContent = value === null || value === '' ? '—' : value;
                }
            }
            body.append(tr);
        }
        find('mctRows').replaceChildren(body);
        const empty = !visibleRows.length;
        find('mctTable').hidden = empty;
        find('mctEmpty').hidden = !empty;
        find('mctEmpty').textContent = allRows.length ? '没有符合当前筛选条件的 MCT 作答。' : '暂无 MCT 作答记录。';
        find('mctVisibleCount').textContent = '显示 ' + visibleRows.length + ' 场';
        controls.csv.disabled = empty;
        controls.excel.disabled = empty || exporting;
    }

    function renderDistribution(counts, total) {
        chartContent.hidden = total === 0;
        chartEmpty.hidden = total !== 0;
        if (!total) return;

        let cumulative = 0;
        const slices = [];
        const items = document.createDocumentFragment();
        for (const [band, count] of Object.entries(counts)) {
            if (count) {
                const start = cumulative / total * 100;
                cumulative += count;
                const end = cumulative / total * 100;
                slices.push(`var(--mct-band-${band}) ${start}% ${end}%`);
            }

            const item = document.createElement('li');
            item.dataset.band = band;
            const label = document.createElement('span');
            label.textContent = band === 'ungraded' ? ungraded : band + ' 档 · ' + profiles[band];
            const value = document.createElement('span');
            value.textContent = `${count} 场 · ${shareFormat.format(count / total)}`;
            item.append(label, value);
            items.append(item);
        }
        pie.style.setProperty('--mct-pie-fill', `conic-gradient(${slices.join(', ')})`);
        legend.replaceChildren(items);
    }

    function showResults(result) {
        allRows = result.rows;
        const counts = {S: 0, A: 0, B: 0, C: 0, ungraded: 0};
        for (const row of allRows) counts[row.band || 'ungraded']++;
        find('mctTotal').textContent = allRows.length;
        for (const band of bands) find('mctCount' + band).textContent = counts[band];
        renderDistribution(counts, allRows.length);
        setOptions(controls.college, allRows.map(row => row.college));
        setOptions(controls.version, allRows.map(row => row.version || missingVersion));
        find('mctGroupCount').textContent = '已确认版本且分数有效的参考组共 ' + result.groups.length + ' 个。';
        for (const group of result.groups) {
            const item = document.createElement('li');
            item.textContent = group.version + ' · ' + group.total + ' 题 · ' + group.n + ' 场' +
                (group.reason ? ' · ' + group.reason + '，' + ungraded : '');
            find('mctGroups').append(item);
        }
        renderRows();
        setState('ready');
    }

    async function open() {
        if (loading) return;
        const {signal} = lifetime;
        loading = true;
        clearRows();
        setState('loading', '正在检查权限并读取 MCT 成绩…');
        try {
            const response = await fetch(mctApi + 'results', {signal, cache: 'no-store'});
            signal.throwIfAborted();
            if ([401, 403].includes(response.status)) {
                setState('workshopDenied', '学习工坊登录已过期或当前账号没有访问权限。请使用老师或管理员账号重新登录。');
                return;
            }
            if (response.status === 423) {
                setState('login', '请输入管理员提供的成绩访问口令。');
                return;
            }
            if (!response.ok) {
                const message = await responseMessage(response, '读取成绩失败，请稍后重试。');
                signal.throwIfAborted();
                setState('retry', message);
                return;
            }
            const {rows} = await response.json();
            signal.throwIfAborted();
            if (!Array.isArray(rows)) throw new Error('成绩数据格式错误');
            showResults(buildMctBoard(rows));
        } catch {
            if (!signal.aborted) setState('retry', '读取成绩失败，请检查网络后重试。');
        } finally {
            if (!signal.aborted) loading = false;
        }
    }

    sections.login.addEventListener('submit', async event => {
        event.preventDefault();
        const passcode = controls.passcode.value;
        if (!passcode || controls.login.disabled) return;
        const {signal} = lifetime;
        controls.login.disabled = true;
        controls.passcode.value = '';
        setAuthMessage('正在验证口令…');
        try {
            const response = await submitAccess('unlock', {passcode}, signal);
            signal.throwIfAborted();
            if (response.status === 401) {
                await open();
                return;
            }
            if (!response.ok) {
                const message = await responseMessage(response, '口令验证失败，请稍后重试。');
                signal.throwIfAborted();
                setAuthMessage(message);
                controls.passcode.focus();
                return;
            }
            setAuthMessage('');
            await open();
        } catch {
            if (!signal.aborted) setAuthMessage('口令验证请求失败，请检查网络后重试。');
        } finally {
            if (!signal.aborted) controls.login.disabled = false;
        }
    });

    controls.lock.addEventListener('click', async () => {
        const {signal} = lifetime;
        controls.lock.disabled = true;
        setStatus('正在锁定成绩看板…');
        try {
            const response = await submitAccess('lock', {}, signal);
            signal.throwIfAborted();
            if (response.ok || [401, 403].includes(response.status)) {
                reset();
                await open();
                return;
            }
            const message = await responseMessage(response, '锁定成绩看板失败，请稍后重试。');
            signal.throwIfAborted();
            setStatus(message);
        } catch {
            if (!signal.aborted) setStatus('锁定成绩看板失败，请检查网络后重试。');
        } finally {
            if (!signal.aborted) controls.lock.disabled = false;
        }
    });
    sections.retry.addEventListener('click', open);
    controls.search.addEventListener('input', renderRows);
    for (const control of [controls.college, controls.version, controls.band]) control.addEventListener('change', renderRows);

    const exportRows = () => [columns, ...visibleRows.map(cells)];
    const filename = () => 'MCT-学生分档名单-' + stamp();
    controls.csv.addEventListener('click', () => {
        if (visibleRows.length) download(filename() + '.csv', csvBlob(exportRows()));
    });
    controls.excel.addEventListener('click', async () => {
        if (!visibleRows.length || exporting) return;
        const {signal} = lifetime;
        exporting = true;
        controls.excel.disabled = true;
        const message = find('mctExportStatus');
        message.textContent = '正在准备 Excel…';
        try {
            await loadWorkbook();
            if (signal.aborted || !visibleRows.length) return;
            exportXlsx(exportRows(), 'MCT 学生分档名单', filename());
            message.textContent = '';
        } catch {
            if (!signal.aborted) message.textContent = 'Excel 导出失败，请重试或选择 CSV。';
        } finally {
            if (!signal.aborted) {
                exporting = false;
                controls.excel.disabled = !visibleRows.length;
                if (message.textContent === '正在准备 Excel…') message.textContent = '';
            }
        }
    });
    return {open, reset};
}
