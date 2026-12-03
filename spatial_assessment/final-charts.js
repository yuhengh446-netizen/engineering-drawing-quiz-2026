import './grades.js';

const {profiles} = globalThis.SpatialGrades;
const width = 560;
const height = 275;
const left = 60;
const right = 538;
const top = 22;
const bottom = 220;
const format = new Intl.NumberFormat('zh-CN', {maximumFractionDigits: 2});

function svgElement(name, attributes = {}, label) {
    const element = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    if (label !== undefined) element.textContent = label;
    return element;
}

function line(x1, y1, x2, y2, className) {
    return svgElement('line', {x1, y1, x2, y2, class: className});
}

function dot(x, y, className, radius, label) {
    const point = svgElement('circle', {cx: x, cy: y, r: radius, class: className});
    if (label) point.append(svgElement('title', {}, label));
    return point;
}

function label(x, y, text, anchor = 'middle') {
    return svgElement('text', {x, y, 'text-anchor': anchor}, text);
}

function plot(maxScore, description) {
    const chart = svgElement('svg', {viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': description, class: 'final-chart-svg'});
    const y = score => bottom - score / maxScore * (bottom - top);
    for (let tick = 0; tick <= 4; tick++) {
        const score = tick / 4 * maxScore;
        chart.append(line(left, y(score), right, y(score), 'final-chart-grid'),
            label(left - 9, y(score) + 4, format.format(score), 'end'));
    }
    chart.append(line(left, top, left, bottom, 'final-chart-axis'),
        line(left, bottom, right, bottom, 'final-chart-axis'),
        label(left, 14, '期末卷面分', 'start'));
    return {chart, y};
}

export function renderFinalCharts(scatter, box, rows, groups, maxScore) {
    const points = plot(maxScore, `MCT 正确率与期末卷面分散点图，共 ${rows.length} 个配对`);
    const x = percent => left + percent / 100 * (right - left);
    for (let percent = 0; percent <= 100; percent += 25) {
        points.chart.append(line(x(percent), bottom, x(percent), bottom + 5, 'final-chart-axis'),
            label(x(percent), bottom + 21, percent + '%'));
    }
    points.chart.append(label((left + right) / 2, height - 10, 'MCT 正确率'));
    for (const row of rows) {
        points.chart.append(dot(x(row.mct.accuracy), points.y(row.score), 'final-chart-point', 4,
            `MCT 正确率 ${format.format(row.mct.accuracy)}%，期末卷面分 ${format.format(row.score)}`));
    }

    const boxes = plot(maxScore, '按 MCT 档次对比期末卷面分的箱线图');
    const column = (right - left) / groups.length;
    const boxWidth = Math.min(58, column * 0.57);
    groups.forEach((group, index) => {
        const {band, n, q1, median, q3, lowerWhisker, upperWhisker, outliers} = group;
        const center = left + (index + 0.5) * column;
        const y = boxes.y;
        const mark = svgElement('g', {class: 'final-chart-box'});
        const bandLabel = profiles[band] ? band + ' 档 · ' + profiles[band] : band;
        mark.append(svgElement('title', {}, `${bandLabel} · ${n} 人 · 中位数 ${format.format(median)}`),
            line(center, y(lowerWhisker), center, y(upperWhisker), 'final-chart-whisker'),
            line(center - 8, y(lowerWhisker), center + 8, y(lowerWhisker), 'final-chart-whisker'),
            line(center - 8, y(upperWhisker), center + 8, y(upperWhisker), 'final-chart-whisker'),
            svgElement('rect', {
                x: center - boxWidth / 2, y: y(q3), width: boxWidth, height: Math.max(1, y(q1) - y(q3))
            }),
            line(center - boxWidth / 2, y(median), center + boxWidth / 2, y(median), 'final-chart-median'));
        for (const score of outliers) mark.append(dot(center, y(score), 'final-chart-outlier', 3, format.format(score)));
        boxes.chart.append(mark, label(center, bottom + 16, profiles[band] ? band + ' 档' : band),
            label(center, bottom + 32, profiles[band] || ''), label(center, height - 7, n + ' 人'));
    });
    scatter.replaceChildren(points.chart);
    box.replaceChildren(boxes.chart);
}
