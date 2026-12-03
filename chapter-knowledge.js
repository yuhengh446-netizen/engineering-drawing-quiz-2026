// 按章节维护学习资料；resources 可填写 {title: '课件名称', url: 'https://…'}。
const CHAPTER_KNOWLEDGE = {
    1: {
        focus: '先读懂图纸语言，再养成规范绘图习惯。',
        points: ['认识图幅、比例、字体和常用图线，理解各自的用途。', '区分实际尺寸与图上长度，按标注尺寸理解零件大小。'],
        standards: ['可见轮廓用粗实线，不可见轮廓用虚线，轴线和对称中心线用细点画线。', '尺寸数字表示实际大小；同一图样中的图线、字体和箭头应协调一致。'],
        advice: '练习时先检查线型，再检查数字与符号，最后检查图面是否清晰。',
        example: ['读出比例 1∶2 和尺寸数字 40。', '判断实际长度为 40 mm，图上对应长度为 20 mm。', '检查尺寸数字仍标 40，不能把缩小后的图上长度当成实际尺寸。'],
        resources: []
    },
    2: {
        focus: '用“长对正、高平齐、宽相等”建立三视图对应关系。',
        points: ['掌握正投影的基本特性，理解主视图、俯视图和左视图的观察方向。', '由各视图的对应轮廓推断物体的长、宽、高和空间位置。'],
        standards: ['主视图与俯视图长对正，主视图与左视图高平齐，俯视图与左视图宽相等。', '按第一角画法的基本配置，俯视图在主视图下方，左视图在主视图右方。'],
        advice: '不要只凭某一个视图猜形状；对照另外两个视图逐一确认孔、台阶与凹槽。',
        example: ['从主视图读取长和高，从俯视图读取宽。', '用投影辅助线确定左视图的高度与宽度。', '核对每一处台阶的对应位置和可见性。'],
        resources: []
    },
    3: {
        focus: '把复杂空间关系拆成点、线、面与基本体的投影。',
        points: ['识别直线和平面对投影面的特殊位置，区分实形性、积聚性与类似性。', '掌握棱柱、棱锥、圆柱、圆锥和球的外形与投影特征。'],
        standards: ['同一点的各投影必须满足对应关系；求新投影时保留必要的辅助线。', '判断遮挡后再确定线型，轮廓线、轴线与不可见线应清楚区分。'],
        advice: '先判断几何元素的位置性质，再选择能反映实长或实形的投影。',
        example: ['确定一条直线是否平行于正面投影面。', '若平行，则其正面投影反映实长。', '利用其余投影核对位置，避免把所有投影长度都当作实长。'],
        resources: []
    },
    4: {
        focus: '先找特殊点，再求一般点，最后判断连接和可见性。',
        points: ['理解截交线是平面与立体表面的交线，相贯线是两立体表面的交线。', '会利用积聚性、辅助平面和投影对应关系求交线上的点。'],
        standards: ['交线必须同时位于相交的两个表面上，不能脱离表面轮廓。', '按空间位置顺序连接交点；曲线应光滑，并正确区分可见与不可见部分。'],
        advice: '优先确定最高、最低、最左、最右点以及可见性的分界点，再补充中间点。',
        example: ['确定斜切圆柱时截平面与圆柱轮廓的特殊交点。', '在圆柱表面选取辅助素线，求出若干一般交点。', '按顺序光滑连接，并在各视图中核对可见性。'],
        resources: []
    },
    5: {
        focus: '先做形体分析，再完整、清晰地表达形状与尺寸。',
        points: ['用叠加和切割分析组合体，识别基本体之间的连接关系。', '区分定形尺寸、定位尺寸和总体尺寸，选择合理的尺寸基准。'],
        standards: ['尺寸应正确、完整、清晰且便于加工检验；同一尺寸一般只标注一次。', '尺寸尽量标在形状特征清楚的视图上，避免形成不必要的封闭尺寸链。'],
        advice: '将各基本体的大小、相对位置与整体范围分别检查，减少漏标或重复标注。',
        example: ['把带孔支座分解为底板、立板和圆孔。', '分别确定底板与立板的定形尺寸，给出圆孔直径。', '用选定基准定位立板和孔中心，最后检查总体尺寸。'],
        resources: []
    },
    6: {
        focus: '选择合适的表达方法，让零件内外结构都能看清。',
        points: ['理解基本视图、局部视图、斜视图及剖视、断面的用途。', '结合形状、尺寸和技术要求识读零件图。'],
        standards: ['剖视图要按规定标注剖切位置、投射方向和名称，满足省略条件时方可省略。', '同一零件的剖面线方向与间隔应一致，图样中通常采用与主要轮廓或对称线成 45° 的细实线。'],
        advice: '先判断最需要表达的结构，再决定使用全剖、半剖、局部剖或断面。',
        example: ['观察带有内部孔腔且具有对称性的零件。', '选择适当的半剖视图，同时表达外形与内部结构。', '核对剖切后应画的轮廓、剖面线及必要标注。'],
        resources: []
    },
    7: {
        focus: '通过零件之间的连接、配合和运动关系理解装配图。',
        points: ['结合标题栏、明细栏和零件序号，确定组成与用途。', '识别装配关系、工作原理以及配合、安装和总体尺寸。'],
        standards: ['相邻零件的剖面线通常采用不同方向或间隔，同一零件应保持一致。', '接触面或配合表面的投影通常画一条线，非接触面应分别表达。'],
        advice: '从主体零件出发，沿连接或传动路线识读；不要直接把装配图当作零件加工图。',
        example: ['从明细栏找到主体零件和紧固件。', '沿轴、套、支承等部件梳理连接与配合关系。', '结合相关尺寸说明部件怎样安装、定位和工作。'],
        resources: []
    },
    8: {
        focus: '先布局与投影，再补结构，最后检查并上传清晰图像。',
        points: ['用形体分析法补画组合体视图，保持三视图投影对应。', '逐项表达孔、槽、台阶、相切和相交处的结构。'],
        standards: ['先画中心线和必要辅助线，再确定轮廓；完成后统一检查图线。', '上传对应小题的 PNG/JPG 图片，方向正确、边框完整，文件不超过 6 MB。'],
        advice: '完成后依次检查外形、内部结构、可见性和线型；上传前再次核对题号。',
        example: ['从已知视图提取长、宽、高及主要结构的位置。', '先补整体轮廓，再补孔、槽和台阶等局部结构。', '核对投影与线型，上传清晰作业图，再依据批改反馈订正。'],
        resources: []
    },
    9: {
        focus: '抓住例题的解题依据，把步骤迁移到新的空间问题。',
        points: ['综合运用点线面投影规律、直线与平面关系及换面法。', '理解辅助线和辅助投影面的选择依据，识别每一步保持不变的量。'],
        standards: ['换面时新投影与保留投影的连线应垂直于新投影轴。', '新投影到新轴的距离，等于被替换投影到原轴的距离。'],
        advice: '做完例题后说明“已知什么、要求什么、为何这样作图”，再尝试不看解析重做。',
        example: ['要求一般位置直线的实长，先选择一个合适的新投影面。', '使新投影面与直线平行，并按换面规律求端点的新投影。', '连接端点得到实长，回查对应关系和距离是否保持正确。'],
        resources: []
    },
    10: {
        focus: '逐项验证每个选项的投影与结构，留意单选和多选要求。',
        points: ['由立体图或已知视图判断缺失视图与三视图组合。', '综合检查投影对应、结构位置和虚实线表达。'],
        standards: ['每个候选视图都应满足长对正、高平齐、宽相等。', '虚线表示不可见轮廓，不应把可见结构与隐藏结构混为一谈。'],
        advice: '先排除外形或投影不符的选项，再检查孔槽与线型；多选题须分别判断所有选项。',
        example: ['确认题目要求选择正确视图还是错误视图。', '对每个选项依次核对外轮廓、孔槽位置和可见性。', '根据单选或多选要求提交，并用解析复盘误判原因。'],
        resources: []
    }
};

function renderChapterKnowledge() {
    const panel = $('chapterKnowledge');
    if (!panel) return;
    const chapter = chapterInfo(curChap);
    const accessible = chapter && (['admin', 'teacher'].includes(user?.role) || chapter.is_unlocked);
    panel.hidden = !user || questionLoading || Boolean(learningContext) || chapterStarted || !accessible || !currentQuestions().length;
    if (panel.hidden || panel.dataset.chapter === String(curChap)) return;

    const data = CHAPTER_KNOWLEDGE[curChap];
    panel.dataset.chapter = String(curChap);
    if (!data) {
        panel.innerHTML = '<div class="chapter-knowledge-pending">本章知识卡准备中，可先完成练习并查看题目解析。</div>';
        return;
    }
    const list = items => `<ul>${items.map(item => `<li>${esc(item)}</li>`).join('')}</ul>`;
    const resources = data.resources.flatMap(resource => {
        try {
            const url = new URL(resource.url, window.location.origin);
            if (!['http:', 'https:'].includes(url.protocol)) return [];
            return [`<a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">${esc(resource.title || '学习课件')} ↗</a>`];
        } catch { return []; }
    });
    panel.innerHTML = `<details class="chapter-knowledge-details" open>
        <summary><span class="chapter-knowledge-symbol" aria-hidden="true">知</span><span><strong>第${esc(curChap)}章 · 知识卡</strong><small>${esc(data.focus)}</small></span><span class="chapter-knowledge-toggle" aria-hidden="true"></span></summary>
        <div class="chapter-knowledge-content">
            <div class="chapter-knowledge-grid">
                <article><h4>学习重点</h4>${list(data.points)}</article>
                <article><h4>规范提醒</h4>${list(data.standards)}</article>
            </div>
            <div class="chapter-knowledge-example"><h4>典型思路</h4><ol>${data.example.map(step => `<li>${esc(step)}</li>`).join('')}</ol></div>
            <p class="chapter-knowledge-advice"><strong>学习建议</strong>${esc(data.advice)}</p>
            <div class="chapter-knowledge-resources"><strong>配套课件</strong>${resources.length ? resources.join('') : '<span>课件待补充</span>'}</div>
        </div>
    </details>`;
}
