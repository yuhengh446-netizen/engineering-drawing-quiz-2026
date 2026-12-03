// Reuse the existing grading flow for assignments and targeted practice.
let learningContext = null;
let assignmentCatalog = null;
let selectedAssignmentQuestions = new Set();
let selectedAssignmentStudents = new Set();
let revisionEligibilityRequest = 0;
let assignmentListRequest = 0;
let assignmentDetailRequest = 0;
let discussionListRequest = 0;
let discussionDetailRequest = 0;
let reviewAssignments = [];
let reviewQueue = [];
let reviewCurrent = null;
let reviewAnnotation = {strokes: []};
let reviewAnnotationMode = null;

function currentQuestions() { return learningContext?.questions || qsByChap[curChap] || []; }
function learningTime(value) { return value ? new Date(value).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false}) : '—'; }
function taskStatus(value) { return {pending: '未开始', in_progress: '进行中', pending_review: '待审核', revision: '待订正', completed: '已完成'}[value] || '已发布'; }
function typeName(value) { return {single: '单选题', multiple: '多选题', judge: '判断题', fill: '填空题', drawing: '绘图题'}[value] || '题目'; }
function assignmentQuestionStatus(question) {
    if (!question?.submitted) return '未提交';
    if (question.review_status === 'pending' || (question.question_type === 'drawing' && !question.review_status)) return '待审核';
    if (question.review_status === 'revision') return '待订正';
    if (question.passed) return '已通过';
    return '待订正';
}
function learningError(panel, error, retry) {
    panel.innerHTML = `<div class="empty-box"><p>${esc(error.message || '加载失败，请重试')}</p><button class="btn btn-light">重新加载</button></div>`;
    panel.querySelector('button').onclick = retry;
}
async function learningApi(path, body) {
    const endpoint = path.startsWith('../') ? `${API_BASE}/${path.slice(3)}` : `${API_BASE}/learning/${path}`;
    const {r, d} = await req(endpoint, body === undefined ? {} : {method: 'POST', body: JSON.stringify(body)});
    if (r.status === 401) { showLogin(); throw new Error('登录已过期，请重新登录'); }
    if (!r.ok || !d.success) throw new Error(d.message || '请求失败，请重试');
    return d;
}
function resetLearning() {
    revisionEligibilityRequest++; assignmentListRequest++; assignmentDetailRequest++;
    discussionListRequest++; discussionDetailRequest++;
    learningContext = null; assignmentCatalog = null;
    $('assignmentForm').reset();
    ['assignmentForm','assignmentDetail','discussionDetail','questionAskPanel'].forEach(id => $(id).hidden = true);
    ['assignmentList','discussionList','discussionDetail','assignmentDetail','questionAskPanel'].forEach(id => $(id).innerHTML = '');
    const label = user.role === 'student' ? '我的作业' : '作业管理';
    $('assignmentNav').textContent = label;
    $('assignmentPageLabel').textContent = label;
}
function bindLearning() {
    $('refreshAssignmentsBtn').onclick = loadAssignments;
    $('newAssignmentBtn').onclick = openAssignmentForm;
    $('cancelAssignmentBtn').onclick = () => $('assignmentForm').hidden = true;
    $('assignmentForm').onsubmit = publishAssignment;
    $('assignmentChapter').onchange = renderAssignmentQuestions;
    $('assignmentQuestionPicker').onchange = event => {
        const id = Number(event.target.value);
        event.target.checked ? selectedAssignmentQuestions.add(id) : selectedAssignmentQuestions.delete(id);
        updateAssignmentCount();
    };
    $('assignmentStudentPicker').onchange = event => {
        const id = Number(event.target.value);
        event.target.checked ? selectedAssignmentStudents.add(id) : selectedAssignmentStudents.delete(id);
        updateAssignmentCount();
    };
    $('assignmentSelectStudents').onclick = () => {
        const all = selectedAssignmentStudents.size === assignmentCatalog.students.length;
        selectedAssignmentStudents = new Set(all ? [] : assignmentCatalog.students.map(s => s.id));
        renderAssignmentStudents();
    };
    $('refreshDiscussionsBtn').onclick = loadDiscussions;
    $('refreshReviewWorkspaceBtn').onclick = loadReviewAssignments;
    $('exportAssignmentGradesBtn').onclick = () => {
        const id = Number($('reviewAssignmentSelect').value);
        if (!id) return note('请先选择作业', 'warning');
        window.location.href = `${API_BASE}/teacher/assignments/${id}/grades.csv`;
    };
    $('reviewAssignmentSelect').onchange = () => loadReviewQuestions();
    $('reviewQuestionSelect').onchange = () => loadReviewQueue();
    $('reviewQueueStatus').onchange = () => loadReviewQueue();
    $('reviewQueueList').onclick = event => {
        const item = event.target.closest('[data-review-index]');
        if (item) renderReviewWorkspace(reviewQueue[Number(item.dataset.reviewIndex)]);
    };
    $('askQuestionBtn').onclick = openQuestionAsk;
    $('reviseAnswerBtn').onclick = () => {
        if (submitting) return;
        renderQuestion(true);
        note('可以开始订正，请修改后再次提交。');
        dom.opts.scrollIntoView({behavior: 'smooth', block: 'center'});
    };
    $('reviewWorkspacePanel').onclick = handleReviewWorkspaceClick;
    $('refreshTodoBtn').onclick = loadStudentTodo;
}

async function loadStudentTodo() {
    if (user?.role !== 'student') return;
    const card = $('studentTodoCard'), list = $('studentTodoList');
    card.hidden = false; list.innerHTML = '<div class="empty-box">正在加载待办…</div>';
    try {
        const d = await learningApi('todo');
        if (d.items.some(item => item.kind === 'assignment_complete')) showAssignmentBadge();
        list.innerHTML = d.items.map(item => `<button type="button" class="todo-item" data-todo-link="${esc(item.link || '')}" data-notification-id="${item.notification_id || ''}"><strong>${esc(item.title)}</strong><span>${esc(item.body)}</span></button>`).join('') || '<div class="empty-box">目前没有待办，继续保持。</div>';
        list.querySelectorAll('[data-todo-link]').forEach(button => button.onclick = async () => {
            if (button.dataset.notificationId) await learningApi(`notifications/${button.dataset.notificationId}/read`, {});
            const [page, id] = (button.dataset.todoLink || '').split(':');
            if (page === 'assignmentsPage' && id) openAssignment(Number(id)); else if (page) setPage(page);
        });
    } catch (error) { list.innerHTML = `<div class="empty-box">${esc(error.message)}</div>`; }
}

async function loadReviewAssignments(studentId = selectedStudentId) {
    const select = $('reviewAssignmentSelect');
    select.innerHTML = '<option value="">正在加载作业…</option>';
    try {
        const suffix = studentId ? `?student_id=${encodeURIComponent(studentId)}` : '';
        const d = await learningApi(`assignments${suffix}`);
        reviewAssignments = d.assignments || [];
        select.innerHTML = '<option value="">选择作业</option>' + reviewAssignments.map(a => `<option value="${a.id}">${esc(a.title)} · ${learningTime(a.due_at)}</option>`).join('');
        $('reviewQuestionSelect').innerHTML = '<option value="">全部题目</option>';
        $('reviewQuestionSelect').disabled = true;
        $('reviewQueueList').innerHTML = '<div class="empty-box">请选择作业</div>';
        $('reviewWorkspacePanel').innerHTML = '<div class="empty-box">选择左侧学生开始批改</div>';
    } catch (error) { select.innerHTML = `<option>${esc(error.message)}</option>`; }
}
async function loadReviewQuestions() {
    const id = Number($('reviewAssignmentSelect').value);
    if (!id) { $('reviewQuestionSelect').disabled = true; $('reviewQueueList').innerHTML = '<div class="empty-box">请选择作业</div>'; return; }
    try {
        const d = await learningApi(`assignments/${id}`);
        const questions = d.assignment.questions || [];
        $('reviewQuestionSelect').innerHTML = '<option value="">全部题目</option>' + questions.map(q => `<option value="${q.id}">${esc(q.question_code || q.text)}</option>`).join('');
        $('reviewQuestionSelect').disabled = false;
        await loadReviewQueue();
    } catch (error) { $('reviewQueueList').innerHTML = `<div class="empty-box">${esc(error.message)}</div>`; }
}
async function loadReviewQueue() {
    const assignmentId = Number($('reviewAssignmentSelect').value);
    if (!assignmentId) return;
    const questionId = Number($('reviewQuestionSelect').value) || '';
    const status = $('reviewQueueStatus').value;
    const list = $('reviewQueueList');
    list.innerHTML = '<div class="empty-box">正在加载批改队列…</div>';
    try {
        const studentParam = selectedStudentId ? `&student_id=${encodeURIComponent(selectedStudentId)}` : '';
        const d = await learningApi(`../teacher/review-queue?assignment_id=${assignmentId}&question_id=${questionId}&status=${encodeURIComponent(status)}${studentParam}`);
        reviewQueue = d.reviews || [];
        list.innerHTML = reviewQueue.map((r,i) => `<button type="button" class="review-queue-item ${reviewCurrent?.answer_id === r.answer_id ? 'active' : ''}" data-review-index="${i}"><strong>${esc(r.student_name)}</strong><span>${esc(r.question.question_code || r.question.text)}</span><small class="learning-badge ${r.review_status === 'accepted' ? 'success' : r.review_status === 'revision' ? 'warning' : ''}">${reviewStatusLabel(r.review_status)}${r.score != null ? ` · ${r.score}分` : ''}</small></button>`).join('') || '<div class="empty-box">没有符合条件的提交</div>';
        if (reviewCurrent) {
            const next = reviewQueue.find(r => r.answer_id === reviewCurrent.answer_id);
            next ? renderReviewWorkspace(next) : ($('reviewWorkspacePanel').innerHTML = '<div class="empty-box">选择左侧学生开始批改</div>');
        }
    } catch (error) { list.innerHTML = `<div class="empty-box">${esc(error.message)}</div>`; }
}
function reviewStatusLabel(status) { return {pending:'待审核',accepted:'已通过',revision:'待订正',failed:'批改失败',unsubmitted:'未提交'}[status] || status; }
function reviewImage(path, alt, label, annotate = false) { return path ? `<figure class="review-image ${annotate ? 'annotatable' : ''}"><figcaption>${label}</figcaption><div class="review-image-stage"><a href="${esc(path)}" target="_blank" rel="noopener"><img src="${esc(path)}" alt="${esc(alt)}"></a>${annotate ? '<canvas id="reviewAnnotationCanvas" aria-label="作业图批注层"></canvas>' : ''}</div></figure>` : `<figure class="review-image missing"><figcaption>${label}</figcaption><div>暂无图片</div></figure>`; }
function renderReviewWorkspace(review) {
    reviewCurrent = review;
    reviewAnnotation = review.annotation || {strokes: []};
    const canReview = review.answer_id && review.review_status !== 'unsubmitted';
    const annotationText = reviewAnnotation.strokes?.length ? `已有 ${reviewAnnotation.strokes.length} 条批注` : '暂无批注';
    $('reviewWorkspacePanel').innerHTML = `<div class="review-workspace-head"><div><h3>${esc(review.student_name)} · ${esc(review.question.question_code || review.question.text)}</h3><p class="page-hint">提交 ${learningTime(review.submitted_at)} · 当前状态：${reviewStatusLabel(review.review_status)}</p></div><div class="panel-actions"><button class="btn btn-light" data-review-nav="prev">上一份</button><button class="btn btn-light" data-review-nav="next">下一份</button></div></div>
        <div class="review-triple">${reviewImage(review.original_path,'学生作业原图','学生原图', true)}${reviewImage(review.question.image_path,'题目示意图','题目示意图')}${reviewImage(review.result_path,'自动批改结果','自动批改图')}</div>
        ${canReview ? `<div class="review-annotation-tools"><strong>图上批注</strong><span>${annotationText}</span><button class="btn btn-small btn-light" data-review-annotate="pen">画线</button><button class="btn btn-small btn-light" data-review-annotate="ellipse">圈选</button><button class="btn btn-small btn-light" data-review-annotate="clear">清除批注</button><span class="page-hint">批注坐标会保存在作业图片上，便于学生订正。</span></div><div class="review-comment-grid"><div><label>老师评分<input id="teacherReviewScore" class="auth-input" type="number" min="0" max="100" value="${review.score ?? review.algorithm_score ?? ''}"></label><label>常用评语<select id="teacherReviewPreset" class="auth-input"><option value="">选择常用评语</option><option>投影关系正确，请继续保持。</option><option>漏画了不可见轮廓线，请对照批改图订正。</option><option>虚线与实线使用错误，请重新检查线型。</option><option>视图位置或对应关系不正确，请重新订正。</option><option>尺寸标注位置不规范，请按课堂要求修改。</option></select></label><label>老师评语<textarea id="teacherReviewFeedback" class="auth-input" rows="5" maxlength="3000">${esc(review.feedback || '')}</textarea></label></div><div class="review-reference-panel"><h4>批改操作</h4><p>自动评分：${review.algorithm_score ?? '—'} 分</p><p>当前评语：${review.feedback ? esc(review.feedback) : '暂无'}</p><p class="page-hint">确认通过会结束本题订正；退回订正必须填写具体原因。</p><button class="btn btn-primary" data-review-action="accepted">确认通过</button><button class="btn btn-light" data-review-action="revision">退回订正</button>${review.review_status !== 'pending' ? '<button class="btn btn-small btn-light" data-review-action="undo">撤销最近审核</button>' : ''}</div></div>` : `<div class="empty-box">${review.review_status === 'unsubmitted' ? '学生尚未提交本题。' : '该记录无法继续审核。'}</div>`}`;
    const preset = $('teacherReviewPreset'); if (preset) preset.onchange = () => { if (preset.value) $('teacherReviewFeedback').value = preset.value; };
    setupReviewCanvas(review);
}
function setupReviewCanvas(review) {
    const canvas = $('reviewAnnotationCanvas');
    if (!canvas) return;
    const image = canvas.parentElement.querySelector('img');
    const resize = () => { canvas.width = image.clientWidth; canvas.height = image.clientHeight; drawReviewCanvas(canvas); };
    if (image.complete) resize(); else image.onload = resize;
    let active = null;
    canvas.onpointerdown = event => {
        if (!reviewAnnotationMode) return;
        const rect = canvas.getBoundingClientRect();
        const point = [Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)), Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))];
        active = {kind: reviewAnnotationMode, points:[point]}; reviewAnnotation.strokes = [...(reviewAnnotation.strokes || []), active]; canvas.setPointerCapture(event.pointerId);
    };
    canvas.onpointermove = event => {
        if (!active) return;
        const rect = canvas.getBoundingClientRect();
        const point = [Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)), Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))];
        if (active.kind === 'ellipse') active.points = [active.points[0], point]; else active.points.push(point);
        drawReviewCanvas(canvas);
    };
    canvas.onpointerup = () => { active = null; drawReviewCanvas(canvas); };
    window.addEventListener('resize', resize, {once:true});
}
function drawReviewCanvas(canvas) {
    const ctx = canvas.getContext('2d'); ctx.clearRect(0,0,canvas.width,canvas.height); ctx.strokeStyle='#dc2626'; ctx.lineWidth=3;
    for (const stroke of reviewAnnotation.strokes || []) {
        if (!stroke.points?.length) continue;
        const p = stroke.points.map(([x,y]) => [x*canvas.width,y*canvas.height]); ctx.beginPath();
        if (stroke.kind === 'ellipse' && p.length >= 2) { const x=Math.min(p[0][0],p[1][0]), y=Math.min(p[0][1],p[1][1]), w=Math.abs(p[1][0]-p[0][0]), h=Math.abs(p[1][1]-p[0][1]); ctx.ellipse(x+w/2,y+h/2,w/2,h/2,0,0,Math.PI*2); }
        else { ctx.moveTo(p[0][0],p[0][1]); p.slice(1).forEach(q => ctx.lineTo(q[0],q[1])); }
        ctx.stroke();
    }
}
function handleReviewWorkspaceClick(event) {
    const action = event.target.closest('[data-review-action]');
    if (action) return submitTeacherReview(action.dataset.reviewAction);
    const nav = event.target.closest('[data-review-nav]');
    if (nav && reviewQueue.length) {
        const index = reviewQueue.findIndex(r => r.answer_id === reviewCurrent?.answer_id);
        const next = nav.dataset.reviewNav === 'next' ? index + 1 : index - 1;
        if (reviewQueue[next]) renderReviewWorkspace(reviewQueue[next]);
        return;
    }
    const annotate = event.target.closest('[data-review-annotate]');
    if (annotate) {
        if (annotate.dataset.reviewAnnotate === 'clear') reviewAnnotation = {strokes: []};
        else reviewAnnotationMode = annotate.dataset.reviewAnnotate;
        const canvas = $('reviewAnnotationCanvas'); if (canvas) drawReviewCanvas(canvas);
        note(annotate.dataset.reviewAnnotate === 'clear' ? '已清除批注' : `批注模式：${reviewAnnotationMode === 'ellipse' ? '圈选' : '画线'}，请在学生原图上拖动。`);
    }
}
async function submitTeacherReview(status) {
    if (!reviewCurrent?.answer_id) return;
    if (status === 'undo') return undoTeacherReview();
    const score = Number($('teacherReviewScore')?.value);
    const feedback = $('teacherReviewFeedback')?.value.trim() || '';
    if (!Number.isInteger(score) || score < 0 || score > 100) return note('老师评分应为0到100之间的整数','warning');
    if (status === 'revision' && !feedback) return note('退回订正时请填写具体评语','warning');
    const action = document.querySelector(`[data-review-action="${status}"]`); if (action) action.disabled = true;
    try {
        const d = await learningApi(`../teacher/answers/${reviewCurrent.answer_id}/review`, {status, score, feedback, annotation: reviewAnnotation, expected_event_id: reviewCurrent.review_event_id || 0});
        note(status === 'accepted' ? '已确认通过，下一份作业已准备好。' : '已退回订正，学生会看到老师评语。','success');
        if (status === 'accepted' && d.assignment_completed) showAssignmentBadge();
        reviewCurrent = null; await loadReviewQueue();
    } catch (error) { note(error.message,'error'); }
    finally { if (action) action.disabled = false; }
}
function showAssignmentBadge() {
    const badge = document.createElement('div');
    badge.className = 'assignment-complete-badge';
    badge.innerHTML = '<div class="badge-burst">✦</div><strong>作业完成！</strong><span>全部提交并通过，获得完成徽章</span>';
    document.body.appendChild(badge);
    requestAnimationFrame(() => badge.classList.add('show'));
    setTimeout(() => { badge.classList.remove('show'); setTimeout(() => badge.remove(), 350); }, 3200);
}
async function undoTeacherReview() {
    if (!reviewCurrent?.answer_id || !reviewCurrent.review_event_id) return;
    try {
        await learningApi(`../teacher/answers/${reviewCurrent.answer_id}/review-events/${reviewCurrent.review_event_id}/undo`, {});
        note('最近一次审核已撤销。','success'); reviewCurrent = null; await loadReviewQueue();
    } catch (error) { note(error.message,'error'); }
}
async function loadAssignments() {
    const request = ++assignmentListRequest, account = user, panel = $('assignmentList');
    panel.innerHTML = '<div class="empty-box">正在加载作业…</div>';
    $('assignmentDetail').hidden = true; assignmentDetailRequest++;
    try {
        const d = await learningApi('assignments');
        if (request !== assignmentListRequest || user !== account) return;
        const student = user.role === 'student';
        const tasks = d.assignments.sort((a,b) => student ? Number(a.status === 'completed') - Number(b.status === 'completed') || new Date(a.due_at) - new Date(b.due_at) : b.id-a.id);
        panel.innerHTML = tasks.map(a => `<article class="learning-card">
            <div class="learning-card-head"><span class="learning-badge ${a.status === 'completed' ? 'success' : ''}">${taskStatus(a.status)}</span>${a.overdue && a.status !== 'completed' ? '<span class="learning-badge warning">已截止，可补交/订正</span>' : ''}</div>
            <h3>${esc(a.title)}</h3><p class="page-hint">${esc(a.teacher_name)}老师 · 截止 ${learningTime(a.due_at)}</p>
            <p class="learning-copy">${esc(a.instructions || '按题目要求完成作答，并根据反馈订正。')}</p>
            ${student ? `<p>已提交 ${a.submitted}/${a.total} 题 · 已通过 ${a.passed}/${a.total} 题</p><progress max="${a.total}" value="${a.passed}" aria-label="已通过题目比例"></progress>` : `<p>${a.total} 道题 · ${a.student_count} 位学生</p>`}
            <button class="btn btn-primary" data-task="${a.id}">${student ? '查看作业 / 进入作答' : '查看完成情况'}</button></article>`).join('') || `<div class="empty-box">${student ? '暂时没有老师布置的作业，可以先进入闯关练习。' : '尚未布置作业，点击“布置作业”开始。'}</div>`;
        panel.querySelectorAll('[data-task]').forEach(button => button.onclick = () => openAssignment(Number(button.dataset.task)));
    } catch (error) { if (request === assignmentListRequest && user === account) learningError(panel, error, loadAssignments); }
}
async function openAssignment(id) {
    if (!$('assignmentsPage').classList.contains('active')) setPage('assignmentsPage');
    const request = ++assignmentDetailRequest, account = user, panel = $('assignmentDetail');
    panel.hidden = false; panel.innerHTML = '<p>正在加载作业详情…</p>';
    try {
        const {assignment: a} = await learningApi(`assignments/${id}`);
        if (request !== assignmentDetailRequest || user !== account) return;
        const student = user.role === 'student';
        panel.innerHTML = `<div class="panel-head"><h3>${esc(a.title)}</h3><button class="btn btn-light" data-close>收起详情</button></div>
            <p class="page-hint">截止 ${learningTime(a.due_at)}（北京时间）</p><p class="learning-copy">${esc(a.instructions)}</p>
            ${student ? `<p>${taskStatus(a.status)} · 已提交 ${a.submitted}/${a.total} · 已通过 ${a.passed}/${a.total}${a.late ? ' · 含截止后提交/订正' : ''}</p>
            <p class="page-hint">作业均分 ${a.score ?? '—'} / 100：客观题正确100、错误0，绘图题使用自动评分；未提交题按0计。</p>
            <div class="task-question-list">${a.questions.map((q,i) => `<div class="task-question-row"><div><span class="learning-badge">${assignmentQuestionStatus(q)}</span><strong>${i+1}. ${esc(q.text)}</strong><small>${typeName(q.question_type)}${q.score != null ? ` · ${q.score} 分` : ''}</small></div><div class="task-question-actions">${q.submitted ? `<button class="btn btn-light" data-feedback-question="${q.id}">查看反馈</button>` : ''}<button class="btn btn-light" data-question-index="${i}">${q.submitted ? '继续作答 / 订正' : '开始作答'}</button></div></div>`).join('')}</div>`
            : `<p class="page-hint">已完成表示所有题目均已通过。点击学生对应题目可查看最近一次作答反馈。</p><div class="task-question-list">${a.students.map(s => `<details class="student-assignment"><summary>${esc(s.username)} · ${taskStatus(s.status)} · 已提交 ${s.submitted}/${s.total} · 已通过 ${s.passed}/${s.total}${s.late ? ' · 含逾期提交' : ''}</summary><div class="task-question-list">${s.questions.map(q => `<button class="btn btn-light" data-feedback-student="${s.id}" data-feedback-question="${q.id}">${esc(q.question_code || q.text)} · ${q.score ?? '未提交'}</button>`).join('')}</div></details>`).join('')}</div>`}<div id="assignmentFeedbackPreview" class="assignment-feedback" hidden aria-live="polite"></div>`;
        if (student && a.status === 'completed') showAssignmentBadge();
        panel.querySelector('[data-close]').onclick = () => panel.hidden = true;
        panel.querySelectorAll('[data-question-index]').forEach(button => button.onclick = () => startLearning({kind: 'assignment', title: a.title, assignmentId: a.id, teacherId: a.teacher_id, questions: a.questions}, Number(button.dataset.questionIndex)));
        let feedbackRequest = 0;
        panel.querySelectorAll('[data-feedback-question]').forEach(button => button.onclick = async () => {
            const call = ++feedbackRequest, box = $('assignmentFeedbackPreview');
            const question = a.questions.find(q => Number(q.id) === Number(button.dataset.feedbackQuestion));
            const recipient = student ? '' : a.students.find(s => Number(s.id) === Number(button.dataset.feedbackStudent))?.username;
            const heading = `<h4>${esc([recipient, question?.question_code || question?.text, '作答反馈'].filter(Boolean).join(' · '))}</h4>`;
            box.hidden = false; box.innerHTML = `${heading}<p>正在加载反馈…</p>`;
            try {
                const studentQuery = student ? '' : `&student_id=${button.dataset.feedbackStudent}`;
                const d = await learningApi(`history/${button.dataset.feedbackQuestion}?assignment_id=${id}${studentQuery}`);
                if (box.isConnected && call === feedbackRequest && request === assignmentDetailRequest && user === account) {
                    box.innerHTML = heading + answerFeedbackMarkup(d); box.scrollIntoView({behavior: 'smooth'});
                }
            } catch (error) {
                if (box.isConnected && call === feedbackRequest && request === assignmentDetailRequest && user === account) box.textContent = error.message;
            }
        });
        panel.scrollIntoView({behavior: 'smooth', block: 'start'});
    } catch (error) { if (request === assignmentDetailRequest && user === account) learningError(panel, error, () => openAssignment(id)); }
}
async function openAssignmentForm() {
    const account = user, button = $('newAssignmentBtn'); button.disabled = true;
    try {
        const catalog = await learningApi('catalog');
        if (account !== user) return;
        assignmentCatalog = catalog;
        selectedAssignmentQuestions = new Set(); selectedAssignmentStudents = new Set();
        $('assignmentForm').reset(); $('assignmentFormMessage').textContent = '';
        const chapterIds = [...new Set(assignmentCatalog.questions.map(q => q.chapter_id))];
        $('assignmentChapter').innerHTML = '<option value="">全部章节</option>' + chapterIds.map(id => `<option value="${id}">第${id}章 ${esc(chapterInfo(id)?.title || '')}</option>`).join('');
        renderAssignmentQuestions(); renderAssignmentStudents();
        $('assignmentForm').hidden = false; $('assignmentForm').scrollIntoView({behavior: 'smooth'});
    } catch (error) { note(error.message, 'error'); }
    finally { button.disabled = false; }
}
function renderAssignmentQuestions() {
    const chapter = Number($('assignmentChapter').value);
    $('assignmentQuestionPicker').innerHTML = assignmentCatalog.questions.filter(q => !chapter || q.chapter_id === chapter).map(q => `<label class="learning-choice"><input type="checkbox" value="${q.id}" ${selectedAssignmentQuestions.has(q.id) ? 'checked' : ''}><span><small>第${q.chapter_id}章 · ${typeName(q.question_type)}</small>${esc(q.text)}</span></label>`).join('');
    updateAssignmentCount();
}
function renderAssignmentStudents() {
    $('assignmentStudentPicker').innerHTML = assignmentCatalog.students.map(s => `<label class="learning-choice"><input type="checkbox" value="${s.id}" ${selectedAssignmentStudents.has(s.id) ? 'checked' : ''}><span>${esc(s.username)}</span></label>`).join('') || '<p class="empty-box">暂无学生账号，请先让学生注册。</p>';
    $('assignmentSelectStudents').textContent = selectedAssignmentStudents.size === assignmentCatalog.students.length ? '取消全选' : '全选学生';
    updateAssignmentCount();
}
function updateAssignmentCount() { $('assignmentSelectionCount').textContent = `已选 ${selectedAssignmentQuestions.size} 道题、${selectedAssignmentStudents.size} 位学生`; }
async function publishAssignment(event) {
    event.preventDefault(); const button = $('publishAssignmentBtn'), account = user;
    if (button.disabled) return;
    if (!selectedAssignmentQuestions.size || !selectedAssignmentStudents.size) { $('assignmentFormMessage').textContent = '请至少选择一道题和一位学生。'; return; }
    button.disabled = true;
    try {
        const due = new Date($('assignmentDue').value + ':00+08:00');
        await learningApi('assignments', {title: $('assignmentTitle').value.trim(), instructions: $('assignmentInstructions').value.trim(), due_at: due.toISOString(), question_ids: [...selectedAssignmentQuestions], student_ids: [...selectedAssignmentStudents]});
        if (account !== user) return;
        $('assignmentForm').hidden = true; note('作业已发布，所选学生可以在“我的作业”中查看。', 'success'); await loadAssignments();
    } catch (error) { $('assignmentFormMessage').textContent = error.message; }
    finally { button.disabled = false; }
}

function startLearning(context, index = 0) {
    if (submitting) { note('正在提交，请稍候', 'warning'); return; }
    if (!context.questions.length) { note('暂无可练习题目', 'warning'); return; }
    saveQuestionState(); renderedQuestionKey = null; questionLoadRequest++; questionLoading = false;
    learningContext = context; curIdx = index; curChap = context.questions[index].chapter_id;
    setPage('studyPage'); renderQuestion(); dom.qText.scrollIntoView({behavior: 'smooth', block: 'start'});
}
function nextLearningQuestion() {
    if (curIdx < learningContext.questions.length-1) { curIdx++; renderQuestion(); return; }
    if (learningContext.kind === 'assignment') openAssignment(learningContext.assignmentId);
    else setPage('assignmentsPage');
    note('已浏览到最后一题，可查看完成情况或继续订正。');
}
function renderLearningQuestion() {
    const context = learningContext, panel = $('learningContextBar'); panel.hidden = !context;
    if (typeof updateChapterStartMode === 'function') updateChapterStartMode();
    if (context) {
        curChap = curQ.chapter_id; dom.chapTitle.textContent = context.title;
        panel.innerHTML = `<span>${context.kind === 'assignment' ? '作业' : '练习'} · ${esc(context.title)}</span><button class="btn btn-light btn-small">返回作业</button>`;
        panel.querySelector('button').onclick = () => context.kind === 'assignment'
            ? openAssignment(context.assignmentId) : setPage('assignmentsPage');
    }
    $('questionAskPanel').hidden = true; $('questionAskPanel').innerHTML = ''; $('reviseAnswerBtn').hidden = true;
    if (user?.role === 'student') syncRevisionAvailability();
}

function answerFeedbackMarkup(data) {
    const answer = data.attempts?.[0];
    if (!answer) return '<p class="empty-box">本题尚未提交。</p>';
    const status = answer.review_status === 'pending' ? '待审核' : answer.review_status === 'accepted' ? '已通过' : answer.review_status === 'revision' ? '待订正' : answer.passed ? '已通过' : answer.score == null ? '批改失败' : '待订正';
    const images = [
        [answer.original_path, '本次原图'],
        [answer.result_path, '批改结果'],
        [answer.annotated_path, '老师批注图']
    ].filter(([path]) => path);
    return `<p class="page-hint">提交 ${learningTime(answer.created_at)} · ${esc(status)}${answer.score == null ? '' : ` · 当前得分 ${esc(answer.score)} 分`}</p>
        <p>本次答案：${esc(disp(answer.answer, data.question_type))}</p>
        ${answer.reference_answer ? `<p>参考结果：${esc(disp(answer.reference_answer, data.question_type))}</p>` : ''}
        <p class="learning-copy">反馈：${esc(answer.feedback || '暂无反馈')}</p>
        ${images.length ? `<div class="assignment-feedback-images">${images.map(([path, label]) => `<a href="${esc(path)}" target="_blank" rel="noopener"><span>${label}（点击放大）</span><img src="${esc(path)}" loading="lazy" alt="${label}"></a>`).join('')}</div>` : ''}`;
}
async function syncRevisionAvailability() {
    if (isChapterChallenge()) return;
    const request = ++revisionEligibilityRequest, question = curQ, context = learningContext, account = user;
    try {
        const d = await learningApi(`history/${question.id}?${context?.assignmentId ? `assignment_id=${context.assignmentId}` : 'scope=practice'}`);
        if (request !== revisionEligibilityRequest || question !== curQ || context !== learningContext || user !== account) return;
        if (d.attempts.length) $('reviseAnswerBtn').hidden = false;
    } catch {} // 订正资格检查失败时，当前题仍可正常提交。
}
async function openQuestionAsk() {
    const question = curQ, context = learningContext, account = user;
    if (!question || user.role !== 'student') return;
    const panel = $('questionAskPanel'); panel.hidden = false; panel.innerHTML = '<p>正在准备提问…</p>';
    try {
        const d = await learningApi('teachers'); if (question !== curQ || user !== account) return;
        const teachers = d.teachers.filter(t => !context?.teacherId || t.id === context.teacherId);
        panel.innerHTML = `<h4>关于本题的疑问</h4><p class="page-hint">${esc(question.text)}</p><form><label>接收老师<select class="auth-input" name="teacher" required>${teachers.map(t => `<option value="${t.id}">${esc(t.username)}</option>`).join('')}</select></label><label>你的疑问<textarea class="auth-input" name="body" rows="4" maxlength="2000" required placeholder="说明你在哪个步骤遇到了问题…"></textarea></label><p class="page-hint">提问仅对你、接收老师和管理员可见。回复后可在“题目答疑”查看。</p><p class="review-error" data-message role="status"></p><button class="btn btn-primary" type="submit" ${teachers.length ? '' : 'disabled'}>提交疑问</button> <button class="btn btn-light" type="button" data-cancel>取消</button></form>`;
        panel.querySelector('[data-cancel]').onclick = () => panel.hidden = true;
        panel.querySelector('form').onsubmit = async event => {
            event.preventDefault(); const form = event.currentTarget, button = form.querySelector('[type=submit]');
            if (button.disabled) return; button.disabled = true;
            try {
                await learningApi('threads',{question_id:question.id,teacher_id:Number(form.elements.teacher.value),body:form.elements.body.value.trim(),assignment_id:context?.assignmentId || null});
                if (question === curQ && user === account) { panel.hidden = true; note('疑问已提交，可在“题目答疑”中查看回复。','success'); }
            } catch (error) { form.querySelector('[data-message]').textContent = error.message; }
            finally { button.disabled = false; }
        };
        panel.scrollIntoView({behavior:'smooth',block:'center'});
    } catch (error) { if (question === curQ && user === account) learningError(panel,error,openQuestionAsk); }
}
async function loadDiscussions() {
    const request = ++discussionListRequest, account = user, panel = $('discussionList');
    panel.innerHTML = '<p class="empty-box">正在加载答疑…</p>'; $('discussionDetail').hidden = true; discussionDetailRequest++;
    try {
        const d = await learningApi('threads'); if (request !== discussionListRequest || user !== account) return;
        panel.innerHTML = d.threads.map(t => `<article class="learning-card"><span class="learning-badge ${t.status === 'replied' ? 'success' : 'warning'}">${t.status === 'replied' ? '老师已回复' : '等待老师回复'}</span><h3>${esc(t.question_text)}</h3><p class="page-hint">${esc(t.student_name)} → ${esc(t.teacher_name)}老师 · ${learningTime(t.updated_at)}</p><p class="learning-copy">${esc(t.last_message)}</p><button class="btn btn-primary" data-thread="${t.id}">查看对话${user.role === 'student' ? ' / 追问' : ' / 回复'}</button></article>`).join('') || `<div class="empty-box">${user.role === 'student' ? '暂无提问。遇到问题时，可在闯关大冒险页面点击“向老师提问”。' : '暂无发给你的提问。学生提交疑问后会显示在这里。'}</div>`;
        panel.querySelectorAll('[data-thread]').forEach(button => button.onclick = () => openDiscussion(Number(button.dataset.thread)));
    } catch (error) { if (request === discussionListRequest && user === account) learningError(panel,error,loadDiscussions); }
}
async function openDiscussion(id) {
    const request = ++discussionDetailRequest, account = user, panel = $('discussionDetail');
    panel.hidden = false; panel.innerHTML = '<p>正在加载对话…</p>';
    try {
        const d = await learningApi(`threads/${id}`); if (request !== discussionDetailRequest || user !== account) return;
        panel.innerHTML = `<h3>${esc(d.question.text)}</h3>${d.question.image_path ? `<img class="discussion-question-image" src="${esc(d.question.image_path)}" alt="提问题图">` : ''}<div class="conversation">${d.messages.map(m => `<article class="message ${m.author_id === user.id ? 'own' : ''}"><strong>${esc(m.username)} · ${roleLabel(m.role)}</strong><small>${learningTime(m.created_at)}</small><p class="learning-copy">${esc(m.body)}</p></article>`).join('')}</div><form><label>${user.role === 'student' ? '继续追问' : '回复学生'}<textarea class="auth-input" name="body" required maxlength="2000" rows="3" placeholder="围绕这道题继续交流…"></textarea></label><p data-message class="review-error" role="status"></p><button class="btn btn-primary" type="submit">${user.role === 'student' ? '发送追问' : '发送回复'}</button></form>`;
        panel.querySelector('form').onsubmit = async event => {
            event.preventDefault(); const form = event.currentTarget, button = form.querySelector('button');
            if (button.disabled) return; button.disabled = true;
            try {
                await learningApi(`threads/${id}`, {body:form.elements.body.value.trim()});
                if (user === account && request === discussionDetailRequest) { await loadDiscussions(); await openDiscussion(id); }
            } catch (error) { form.querySelector('[data-message]').textContent = error.message; }
            finally { button.disabled = false; }
        };
        panel.scrollIntoView({behavior:'smooth',block:'start'});
    } catch (error) { if (request === discussionDetailRequest && user === account) learningError(panel,error,() => openDiscussion(id)); }
}
