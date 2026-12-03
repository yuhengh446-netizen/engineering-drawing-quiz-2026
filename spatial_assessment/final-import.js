import './board-data.js';

const headers = [
    ['学号'],
    ['姓名'],
    ['教学班', '班级'],
    ['期末卷面分', '卷面分']
];
const invalidCell = Symbol('invalid spreadsheet cell');
const fileLimit = 20 * 1024 * 1024;
const xmlLimit = 16 * 1024 * 1024;
const badWorkbook = '无法读取此 Excel 工作簿，请核对文件格式或另存为 CSV UTF-8。';

export function downloadFinalTemplate() {
    const {download, csvBlob} = globalThis.SpatialBoardData;
    download('期末成绩导入模板.csv', csvBlob([headers.map(([name]) => name)]));
}

function decodeCsv(bytes) {
    const hasUtf16LeBom = bytes[0] === 0xff && bytes[1] === 0xfe;
    const hasUtf16BeBom = bytes[0] === 0xfe && bytes[1] === 0xff;
    const encoding = hasUtf16LeBom ? 'utf-16le' : hasUtf16BeBom ? 'utf-16be' : 'utf-8';
    try {
        return new TextDecoder(encoding, {fatal: true}).decode(bytes);
    } catch {
        if (encoding === 'utf-8') {
            try {
                return new TextDecoder('gb18030', {fatal: true}).decode(bytes);
            } catch {
                // Fall through to the import message.
            }
        }
        throw new Error('CSV 编码无法识别，请在 Excel 中另存为 CSV UTF-8 后重试。');
    }
}

function readCsv(bytes) {
    const text = decodeCsv(bytes);
    const records = [];
    let cells = [];
    let value = '';
    let quoted = false;
    let closed = false;
    let line = 1;
    let rowLine = 1;
    const pushCell = () => {
        cells.push(value);
        value = '';
        closed = false;
    };
    const pushRow = () => {
        pushCell();
        records.push({line: rowLine, cells});
        cells = [];
    };

    for (let index = 0; index < text.length; index++) {
        const char = text[index];
        if (char === '\r' || char === '\n') {
            const newline = char === '\r' && text[index + 1] === '\n' ? '\r\n' : char;
            index += newline.length - 1;
            line++;
            if (quoted) value += newline;
            else {
                pushRow();
                rowLine = line;
            }
        } else if (quoted) {
            if (char === '"' && text[index + 1] === '"') {
                value += '"';
                index++;
            } else if (char === '"') {
                quoted = false;
                closed = true;
            } else {
                value += char;
            }
        } else if (char === ',') {
            pushCell();
        } else if (char === '"' && !value && !closed) {
            quoted = true;
        } else if (char === '"' || closed) {
            throw new Error('第 ' + rowLine + ' 行的 CSV 引号格式有误。');
        } else {
            value += char;
        }
    }
    if (quoted) throw new Error('第 ' + rowLine + ' 行的 CSV 引号未闭合。');
    if (cells.length || value || closed) pushRow();
    return records;
}

// XLSX is a ZIP of XML parts. Read only the workbook, its first visible sheet,
// and the shared strings, using central-directory lengths for data descriptors.
function openWorkbook(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const word = offset => view.getUint16(offset, true);
    const long = offset => view.getUint32(offset, true);
    const decoder = new TextDecoder('utf-8', {fatal: true});
    let end = bytes.length - 22;
    const start = Math.max(0, end - 0xffff);
    while (end >= start && (long(end) !== 0x06054b50 || end + 22 + word(end + 20) !== bytes.length)) end--;
    if (end < start || word(end + 4) !== 0 || word(end + 6) !== 0 || word(end + 8) !== word(end + 10)) {
        throw new Error(badWorkbook);
    }
    const entries = new Map();
    const directory = long(end + 16);
    const directoryEnd = directory + long(end + 12);
    let offset = directory;
    if (directoryEnd > end) throw new Error(badWorkbook);
    for (let count = 0; count < word(end + 10); count++) {
        if (offset + 46 > directoryEnd || long(offset) !== 0x02014b50) throw new Error(badWorkbook);
        const nameEnd = offset + 46 + word(offset + 28);
        const next = nameEnd + word(offset + 30) + word(offset + 32);
        if (next > directoryEnd || word(offset + 34) !== 0) throw new Error(badWorkbook);
        const name = decoder.decode(bytes.subarray(offset + 46, nameEnd));
        if (entries.has(name)) throw new Error(badWorkbook);
        entries.set(name, {
            encrypted: Boolean(word(offset + 8) & 1),
            method: word(offset + 10),
            compressedSize: long(offset + 20),
            size: long(offset + 24),
            offset: long(offset + 42),
        });
        offset = next;
    }

    return async function readXml(name) {
        const entry = entries.get(name);
        if (!entry || entry.encrypted || entry.offset + 30 > directory || long(entry.offset) !== 0x04034b50) {
            throw new Error(badWorkbook);
        }
        if (entry.size > xmlLimit) throw new Error('Excel 工作表内容过大，请删去无关数据后重试。');
        const first = entry.offset + 30 + word(entry.offset + 26) + word(entry.offset + 28);
        const last = first + entry.compressedSize;
        if (last > directory) throw new Error(badWorkbook);
        const compressed = bytes.subarray(first, last);
        const contents = await unzipPart(compressed, entry);
        const text = decoder.decode(contents);
        if (/<!DOCTYPE/i.test(text)) throw new Error(badWorkbook);
        const xml = new DOMParser().parseFromString(text, 'application/xml');
        if (xml.getElementsByTagNameNS('*', 'parsererror').length) throw new Error(badWorkbook);
        return xml;
    };
}

async function unzipPart(bytes, {method, size}) {
    if (method === 0 && bytes.length === size) return bytes;
    if (method !== 8) throw new Error(badWorkbook);
    let inflater;
    try {
        inflater = new DecompressionStream('deflate-raw');
    } catch {
        throw new Error('当前浏览器无法读取 Excel，请另存为 CSV UTF-8 或使用新版浏览器。');
    }
    const output = new Uint8Array(size);
    const reader = new Blob([bytes]).stream().pipeThrough(inflater).getReader();
    let offset = 0;
    while (true) {
        const {value, done} = await reader.read();
        if (done) break;
        if (offset + value.length > size) {
            await reader.cancel();
            throw new Error(badWorkbook);
        }
        output.set(value, offset);
        offset += value.length;
    }
    if (offset !== size) throw new Error(badWorkbook);
    return output;
}

const elementChildren = (node, name) => Array.from(node?.children ?? []).filter(child => child.localName === name);
const richText = node => Array.from(node?.children ?? []).map(child => {
    if (child.localName === 't') return child.textContent;
    if (child.localName === 'r') return elementChildren(child, 't')[0]?.textContent ?? '';
    return '';
}).join('');

function relationPath(relation) {
    if (!relation || relation.getAttribute('TargetMode')?.toLowerCase() === 'external') throw new Error(badWorkbook);
    const base = 'https://xlsx.invalid';
    const target = relation.getAttribute('Target');
    const url = new URL(target || '', base + '/xl/workbook.xml');
    if (!target || url.origin !== base || url.search || url.hash) throw new Error(badWorkbook);
    return decodeURIComponent(url.pathname.slice(1));
}

function readCell(cell, shared) {
    const [value] = elementChildren(cell, 'v');
    const contents = value?.textContent ?? '';
    const kind = cell.getAttribute('t') || 'n';
    if (elementChildren(cell, 'f').length) return invalidCell;
    if (kind === 'inlineStr') return richText(elementChildren(cell, 'is')[0]);
    if (kind === 's') return /^\d+$/.test(contents) ? shared[Number(contents)] ?? invalidCell : invalidCell;
    if (kind === 'str') return contents;
    if (kind === 'n' && !/^\d{16,}$|[eE]/.test(contents)) return contents;
    return invalidCell;
}

async function readXlsx(bytes) {
    try {
        const readXml = openWorkbook(bytes);
        const [workbook, relations] = await Promise.all([
            readXml('xl/workbook.xml'),
            readXml('xl/_rels/workbook.xml.rels'),
        ]);
        const sheets = Array.from(workbook.getElementsByTagNameNS('*', 'sheet'));
        const sheet = sheets.find(entry => !['hidden', 'veryHidden'].includes(entry.getAttribute('state')));
        const relationId = Array.from(sheet?.attributes ?? []).find(attribute => attribute.localName === 'id')?.value;
        const links = Array.from(relations.getElementsByTagNameNS('*', 'Relationship'));
        const worksheetLink = links.find(link => link.getAttribute('Id') === relationId &&
            link.getAttribute('Type')?.endsWith('/worksheet'));
        const stringsLink = links.find(link => link.getAttribute('Type')?.endsWith('/sharedStrings'));
        const [worksheet, strings] = await Promise.all([
            readXml(relationPath(worksheetLink)),
            stringsLink ? readXml(relationPath(stringsLink)) : null,
        ]);
        const shared = elementChildren(strings?.documentElement, 'si').map(richText);
        const sheetData = elementChildren(worksheet.documentElement, 'sheetData')[0];
        if (!sheetData) throw new Error(badWorkbook);
        return elementChildren(sheetData, 'row').map((row, index) => {
            const cells = [];
            let column = 0;
            for (const cell of elementChildren(row, 'c')) {
                const reference = cell.getAttribute('r');
                if (reference) {
                    const match = /^([A-Z]{1,3})[1-9]\d*$/.exec(reference);
                    if (!match) throw new Error(badWorkbook);
                    column = 0;
                    for (const letter of match[1]) column = column * 26 + letter.charCodeAt(0) - 64;
                    column--;
                }
                if (column >= 16384) throw new Error(badWorkbook);
                cells[column++] = readCell(cell, shared);
            }
            return {line: Number(row.getAttribute('r')) || index + 1, cells};
        });
    } catch (error) {
        if (error.message?.startsWith('Excel 工作表内容过大') || error.message?.startsWith('当前浏览器')) throw error;
        throw new Error(badWorkbook);
    }
}

function validateRows(records, maxScore) {
    const rows = [];
    const errors = [];
    const populated = records.filter(({cells}) => cells.some(cell => cell === invalidCell || cell?.trim()));
    const header = populated.shift()?.cells || [];
    const columns = headers.map(names => {
        const matches = [];
        for (let index = 0; index < header.length; index++) {
            const cell = header[index];
            if (typeof cell === 'string' && names.includes(cell.trim())) matches.push(index);
        }
        if (!matches.length) errors.push('表头缺少“' + names[0] + '”列。');
        if (matches.length > 1) errors.push('表头中的“' + names[0] + '”列重复。');
        return matches[0];
    });
    if (errors.length) return {rows, errors};

    for (const {line, cells} of populated) {
        const row = columns.map(index => cells[index] ?? '');
        const location = '第 ' + line + ' 行';
        if (row.includes(invalidCell)) {
            errors.push(location + '含有公式、错误或无法识别的单元格，请粘贴为值，并将学号设为文本。');
            continue;
        }
        const [studentId, name, className, scoreText] = row.map(value => value.trim());
        if (!studentId && !name && !className && !scoreText) continue;
        if (!studentId || !name || !className) {
            errors.push(location + '缺少学号、姓名或教学班。');
            continue;
        }
        let score = null;
        if (scoreText && scoreText !== '缺考') {
            score = Number(scoreText);
            if (!/^(?:\d+(?:\.\d+)?|\.\d+)$/.test(scoreText) || !Number.isFinite(score) || score > maxScore) {
                errors.push(location + '的期末卷面分需在 0 至 ' + maxScore + ' 之间，缺考可留空。');
                continue;
            }
        }
        rows.push({studentId, name, className, score});
    }
    return {rows, errors};
}

export async function readFinalGrades(file, maxScore) {
    const fail = message => ({rows: [], errors: [message]});
    const upperBound = Number(maxScore);
    if (!Number.isFinite(upperBound) || upperBound <= 0) return fail('请填写大于 0 的期末满分。');
    const extension = /\.(csv|xlsx)$/i.exec(file?.name ?? '')?.[1].toLowerCase();
    if (!extension) return fail('请选择 .xlsx 或 .csv 成绩文件。');
    if (file.size > fileLimit) return fail('成绩文件超过 20 MB，请减少工作表内容后重试。');
    try {
        const bytes = new Uint8Array(await file.arrayBuffer());
        const records = extension === 'xlsx' ? await readXlsx(bytes) : readCsv(bytes);
        return validateRows(records, upperBound);
    } catch (error) {
        return fail(error.message || '暂时无法读取成绩文件，请核对文件格式后重试。');
    }
}
