const API_BASE = '/api';
const pageMeta = {
    assignmentsPage: {title: '我的作业', hint: '查看任务、截止时间与完成情况，按反馈订正。'},
    discussionPage: {title: '题目答疑', hint: '围绕具体题目提问、回复与追问。'},
    studyPage: {title: '闯关练习', hint: '按章节学习，完成后自动解锁下一章。'},
    wrongPage: {title: '错题集', hint: '收集当前仍未订正的错题。'},
    rankingPage: {title: '积分榜', hint: '查看全站学生积分排名。'},
    profilePage: {title: '个人中心', hint: '查看学习统计并修改密码。'},
    teacherPage: {title: '学生管理', hint: '多维筛选学生并执行管理操作。'},
    mctPage: {title: 'MCT 成绩看板', hint: '查看 MCT 作答、学生分档和当前筛选名单。'},
    studentDetailPage: {title: '学生详情', hint: '查看该学生的作业、批改状态和审核记录。'},
    adminPage: {title: '题库管理', hint: '维护题干、答案与解析，新增题目或批量导入题库。'}
};

let user = null;
let mctBoard;
let workshopSession = 0;
let score = 0;
let curChap = null;
let curIdx = 0;
let curQ = null;
let submitted = false;
let submitting = false;
let wrongQuestions = [];
let wrongPage = 1;
let wrongPageSize = 6;
let wrongRequest = 0;
let draft = null;
let chapters = [];
let qsByChap = {};
let students = [];
let adminQuestions = [];
let adminQuestionPage = 1;
let adminQuestionPageSize = 12;
let timer = null;
let rankingBoard = 'score';
const questionStates = new Map();
let renderedQuestionKey = null;
let questionLoadRequest = 0;
let questionLoading = false;
let selectedStudentId = null;
// 闯关章节先展示学习资料，点击“开始作答”后才显示题目区。
let chapterStarted = false;

const $ = id => document.getElementById(id);
const dom = {
    loginC: $('loginContainer'), regC: $('registerContainer'), main: $('mainContent'), notice: $('noticeBar'),
    loginU: $('loginUsername'), loginP: $('loginPassword'), loginBtn: $('loginSubmitBtn'), toReg: $('gotoRegisterBtn'),
    regU: $('regUsername'), regP: $('regPassword'), regRole: $('regRole'), regBtn: $('registerSubmitBtn'), toLogin: $('backToLoginBtn'),
    nav: document.querySelectorAll('.nav-btn'), pages: document.querySelectorAll('.page'),
    teacherOnly: document.querySelectorAll('.teacher-only'), studentOnly: document.querySelectorAll('.student-only'),
    adminOnly: document.querySelectorAll('.admin-only'),
    pageTitle: $('pageTitle'), pageHint: $('pageHint'), userInfo: $('userInfo'), score: $('score'), logout: $('logoutBtn'),
    chapList: $('chapterList'), chapTitle: $('chapterTitle'), progress: $('progress'), qText: $('questionText'),
    qImgBox: $('questionImageBox'), qImg: $('questionImage'), opts: $('options'), fb: $('feedback'),
    analysis: $('answerAnalysis'), submit: $('submitBtn'), prev: $('prevBtn'), next: $('nextBtn'),
    wrongBtn: $('refreshWrongBtn'), wrongList: $('wrongBookList'), rankBtn: $('refreshRankingBtn'), rankList: $('rankingList'),
    profileUser: $('profileUsername'), profileRole: $('profileRole'), profileScore: $('profileScore'),
    profileTotal: $('profileTotal'), profileAcc: $('profileAccuracy'), profileWrong: $('profileWrongCount'),
    oldPwd: $('oldPassword'), newPwd: $('newPassword'), confirmPwd: $('confirmPassword'), changePwd: $('changePasswordBtn'),
    teacherBody: $('teacherStudentTableBody'), refreshStu: $('refreshStudentsBtn'), keyword: $('studentKeyword'),
    minScore: $('minScore'), maxScore: $('maxScore'), minAcc: $('minAccuracy'), minAns: $('minAnswers'),
    minComp: $('minCompletedChapters'), filterBtn: $('filterStudentsBtn'), clearBtn: $('clearFilterBtn'),
    adminList: $('adminQuestionList'), adminTotal: $('adminQuestionTotal'), adminRefresh: $('refreshAdminQuestionsBtn'),
    spatialAssessmentBoardLink: $('spatialAssessmentBoardLink'),
    adminChapter: $('adminChapterFilter'), adminKeyword: $('adminQuestionKeyword'),
    adminPagination: $('adminPagination'), adminPrev: $('adminPrevPageBtn'), adminNext: $('adminNextPageBtn'),
    adminPages: $('adminPageNumbers'), adminPageInfo: $('adminPageInfo'), adminPageSize: $('adminPageSize'),
    reviewList: $('drawingReviewList'), reviewRefresh: $('refreshDrawingReviewsBtn'), reviewExport: $('exportDrawingReviewsBtn'),
    reviewUser: $('drawingReviewUsername'), reviewStatus: $('drawingReviewStatus')
    ,engineStatus: $('drawingEngineStatus'), detailTitle: $('studentDetailTitle'), detailHint: $('studentDetailHint'),
    detailSummary: $('studentDetailSummary'), detailAssignments: $('studentDetailAssignments'), praiseList: $('praiseList'), praiseStudentSelect: $('praiseStudentSelect'),
    profileUsualScore: $('profileUsualScore'), profilePraiseCount: $('profilePraiseCount'),
    gameLevelName: $('gameLevelName'), gameXpText: $('gameXpText'), gameXpBar: $('gameXpBar'),
    gameContinueBtn: $('gameContinueBtn'), gameRefreshBtn: $('gameRefreshBtn'), gameStreak: $('gameStreak'),
    gameMissions: $('gameMissions'), gameBadgeCount: $('gameBadgeCount'), gameBadges: $('gameBadges'),
    gameChapterMap: $('gameChapterMap'), teacherStudentCount: $('teacherStudentCount'), teacherAvgAccuracy: $('teacherAvgAccuracy'),
    teacherChapterProgress: $('teacherChapterProgress'), teacherAttentionCount: $('teacherAttentionCount'),
    adminQuestionCount: $('adminQuestionCount'), adminChapterCount: $('adminChapterCount'), adminDrawingCount: $('adminDrawingCount'),
    adminKnowledgeCount: $('adminKnowledgeCount')
};

function esc(value) {
    return String(value ?? '').replace(/[&<>'"]/g, char => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;'
    })[char]);
}

function note(message, type = 'info', ms = 2600) {
    dom.notice.style.display = 'block';
    dom.notice.className = `notice-bar ${type}`;
    dom.notice.textContent = message;
    if (timer) clearTimeout(timer);
    if (ms > 0) timer = setTimeout(() => dom.notice.style.display = 'none', ms);
}

async function req(url, options = {}) {
    const response = await fetch(url, {
        credentials: 'include',
        headers: {'Content-Type': 'application/json', ...(options.headers || {})},
        ...options
    });
    let data = {};
    try { data = await response.json(); } catch {}
    return {r: response, d: data};
}

function showLogin() {
    workshopSession++;
    resetSpatialAssessmentBoardLink();
    mctBoard?.reset();
    resetChallenge();
    questionStates.clear(); renderedQuestionKey = null; questionLoadRequest++; questionLoading = false;
    dom.loginC.style.display = 'flex';
    dom.regC.style.display = 'none';
    dom.main.style.display = 'none';
}

function showReg() {
    dom.loginC.style.display = 'none';
    dom.regC.style.display = 'flex';
    dom.main.style.display = 'none';
}

function showMain() {
    dom.loginC.style.display = 'none';
    dom.regC.style.display = 'none';
    dom.main.style.display = 'grid';
}

function roleLabel(role) {
    return {student: '学生', teacher: '老师', admin: '管理员'}[role] || role;
}

function setScore(value) {
    score = value || 0;
    dom.score.textContent = String(score);
}

function bind() {
    bindLearning();
    bindChallenge();
    dom.loginBtn.onclick = login;
    dom.toReg.onclick = showReg;
    dom.regBtn.onclick = register;
    dom.toLogin.onclick = showLogin;
    dom.logout.onclick = logout;
    dom.loginP.onkeydown = event => { if (event.key === 'Enter') login(); };
    dom.regP.onkeydown = event => { if (event.key === 'Enter') register(); };
    dom.nav.forEach(button => button.onclick = () => setPage(button.dataset.page));
    dom.chapList.onclick = event => {
        const button = event.target.closest('.chapter-btn');
        if (button) pickChapter(Number(button.dataset.chapter));
    };
    dom.submit.onclick = submitAnswer;
    dom.prev.onclick = previousQ;
    dom.next.onclick = nextQ;
    if ($('chapterStartBtn')) $('chapterStartBtn').onclick = startChapterAnswering;
    $('drawingQuestionSelect').onchange = event => {
        if (submitting) return;
        const index = currentQuestions().findIndex(item => String(item.id) === event.target.value);
        if (index >= 0 && canVisitChallengeQuestion(index)) { curIdx = index; renderQuestion(); }
    };
    dom.wrongBtn.onclick = () => loadWrong();
    $('wrongPrevPageBtn').onclick = () => changeWrongPage(wrongPage - 1);
    $('wrongNextPageBtn').onclick = () => changeWrongPage(wrongPage + 1);
    $('wrongPageNumbers').onclick = event => {
        const button = event.target.closest('[data-wrong-page]');
        if (button) changeWrongPage(Number(button.dataset.wrongPage));
    };
    $('wrongPageSize').onchange = () => {
        wrongPageSize = Number($('wrongPageSize').value) || 6;
        wrongPage = 1;
        renderWrong();
    };
    dom.wrongList.onclick = jumpWrong;
    dom.rankBtn.onclick = loadRank;
    $('rankingBoardTabs').onclick = event => { const button = event.target.closest('[data-board]'); if (!button) return; rankingBoard = button.dataset.board; document.querySelectorAll('[data-board]').forEach(item => item.className = `btn btn-small ${item === button ? 'btn-primary' : 'btn-light'}`); loadRank(); };
    dom.changePwd.onclick = changePwd;
    dom.refreshStu.onclick = () => loadStudents(true);
    dom.filterBtn.onclick = () => loadStudents(true);
    dom.clearBtn.onclick = () => {
        ['keyword', 'minScore', 'maxScore', 'minAcc', 'minAns', 'minComp'].forEach(key => dom[key].value = '');
        loadStudents(true);
    };
    dom.teacherBody.onclick = teacherAction;
    $('backToStudentsBtn').onclick = () => setPage('teacherPage');
    if (dom.praiseStudentSelect) dom.praiseStudentSelect.onchange = event => {
        const id = Number(event.target.value);
        selectedStudentId = id > 0 ? id : null;
    };
    $('praisePreset').onchange = event => { if (event.target.value) $('praiseTitle').value = event.target.value; };
    $('sendPraiseBtn').onclick = sendPraise;
    dom.adminRefresh.onclick = loadAdminQuestions;
    dom.adminChapter.onchange = () => { adminQuestionPage = 1; renderAdminQuestions(); };
    dom.adminKeyword.oninput = () => { adminQuestionPage = 1; renderAdminQuestions(); };
    dom.adminPrev.onclick = () => changeAdminQuestionPage(adminQuestionPage - 1);
    dom.adminNext.onclick = () => changeAdminQuestionPage(adminQuestionPage + 1);
    dom.adminPages.onclick = event => {
        const button = event.target.closest('[data-admin-page]');
        if (button) changeAdminQuestionPage(Number(button.dataset.adminPage));
    };
    dom.adminPageSize.onchange = () => {
        adminQuestionPageSize = Number(dom.adminPageSize.value) || 12;
        adminQuestionPage = 1;
        renderAdminQuestions();
    };
    if (dom.reviewRefresh) dom.reviewRefresh.onclick = loadDrawingReviews;
    if (dom.reviewExport) dom.reviewExport.onclick = () => { window.location.href = `${API_BASE}/teacher/drawing-reviews.csv`; };
    if (dom.reviewUser) dom.reviewUser.oninput = loadDrawingReviews;
    if (dom.reviewStatus) dom.reviewStatus.onchange = loadDrawingReviews;
    if (dom.gameContinueBtn) dom.gameContinueBtn.onclick = continueGame;
    if (dom.gameRefreshBtn) dom.gameRefreshBtn.onclick = () => loadGameDashboard(true);
    if (dom.gameChapterMap) dom.gameChapterMap.onclick = event => {
        const node = event.target.closest('[data-game-chapter]');
        if (node && !node.disabled) { setPage('studyPage'); pickChapter(Number(node.dataset.gameChapter)); }
    };
    if ($('teacherFocusBtn')) $('teacherFocusBtn').onclick = focusTeacherStudents;
    if ($('teacherPraiseBtn')) $('teacherPraiseBtn').onclick = focusTeacherPraise;
    if ($('adminChapterBtn')) $('adminChapterBtn').onclick = () => { dom.adminChapter?.focus(); dom.adminList?.scrollIntoView({behavior: 'smooth', block: 'start'}); };
    if ($('adminRefreshDeckBtn')) $('adminRefreshDeckBtn').onclick = loadAdminQuestions;
}

async function boot() {
    bind();
    const {r, d} = await req(`${API_BASE}/current_user`);
    if (r.status === 401 || !d.success) {
        showLogin();
        return;
    }
    await afterLogin(d.user);
}

async function login() {
    const username = dom.loginU.value.trim();
    const password = dom.loginP.value;
    if (!username || !password) {
        note('请输入用户名和密码', 'warning');
        return;
    }
    const {d} = await req(`${API_BASE}/login`, {
        method: 'POST', body: JSON.stringify({username, password})
    });
    if (!d.success) {
        note(d.message || '登录失败', 'error');
        return;
    }
    await afterLogin(d.user);
    note('登录成功', 'success');
}

async function register() {
    const username = dom.regU.value.trim();
    const password = dom.regP.value;
    const role = dom.regRole.value;
    if (!username || !password) {
        note('请输入用户名和密码', 'warning');
        return;
    }
    if (password.length < 6) {
        note('密码至少需要 6 位', 'warning');
        return;
    }
    const {d} = await req(`${API_BASE}/register`, {
        method: 'POST', body: JSON.stringify({username, password, role})
    });
    if (!d.success) {
        note(d.message || '注册失败', 'error');
        return;
    }
    dom.regU.value = '';
    dom.regP.value = '';
    dom.regRole.value = 'student';
    showLogin();
    note('注册成功，请登录', 'success');
}

async function logout() {
    if (submitting) { note('正在提交，请稍候', 'warning'); return; }
    await req(`${API_BASE}/logout`, {method: 'POST'});
    user = null;
    selectedStudentId = null;
    wrongRequest++;
    wrongQuestions = [];
    wrongPage = 1;
    showLogin();
}

async function afterLogin(currentUser) {
    workshopSession++;
    resetSpatialAssessmentBoardLink();
    mctBoard?.reset();
    user = currentUser;
    resetChallenge();
    selectedStudentId = null;
    questionStates.clear(); renderedQuestionKey = null;
    resetLearning();
    qsByChap = {};
    wrongPage = 1;
    wrongQuestions = [];
    dom.loginU.value = '';
    dom.loginP.value = '';
    setScore(currentUser.score || 0);
    dom.userInfo.textContent = `${currentUser.username} · ${roleLabel(currentUser.role)}`;
    dom.profileUser.textContent = currentUser.username;
    dom.profileRole.textContent = roleLabel(currentUser.role);
    const canManageStudents = ['teacher', 'admin'].includes(currentUser.role);
    $('chapterAccessHint').textContent = canManageStudents
        ? '全部章节开放，可自由切换，无需完成前置题目。'
        : '完成当前章后自动解锁下一章';
    dom.teacherOnly.forEach(element => element.style.display = canManageStudents ? '' : 'none');
    dom.studentOnly.forEach(element => element.style.display = currentUser.role === 'student' ? '' : 'none');
    dom.adminOnly.forEach(element => element.style.display = currentUser.role === 'admin' ? '' : 'none');

    showMain();
    await loadChapters();
    if (currentUser.role === 'student' && typeof loadStudentTodo === 'function') loadStudentTodo();
    if (currentUser.role === 'student') loadGameDashboard();
    if (chapters.length) {
        const first = chapters.find(chapter => chapter.is_unlocked) || chapters[0];
        await loadQuestions(first.chapter);
    }
    await loadRank();
    await loadProfile();
    if (currentUser.role === 'admin') {
        setPage('adminPage');
        await loadAdminQuestions();
    } else if (currentUser.role === 'teacher') {
        setPage('teacherPage');
        await loadStudents(true);
    } else {
        setPage('assignmentsPage');
        await loadWrong();
    }
}

function setPage(id) {
    if (!user) return;
    if (submitting) { note('正在提交，请稍候', 'warning'); return; }
    if (['teacherPage', 'mctPage'].includes(id) && !['teacher', 'admin'].includes(user.role)) {
        note('仅老师或管理员可访问' + pageMeta[id].title, 'warning');
        return;
    }
    if (id === 'adminPage' && user.role !== 'admin') {
        note('仅管理员可访问题库管理', 'warning');
        return;
    }
    if (id === 'wrongPage' && user.role !== 'student') {
        note('当前账号不显示错题集', 'warning');
        return;
    }
    dom.nav.forEach(button => button.classList.toggle('active', button.dataset.page === id));
    dom.pages.forEach(page => page.classList.toggle('active', page.id === id));
    const meta = pageMeta[id] || pageMeta.studyPage;
    dom.pageTitle.textContent = meta.title;
    dom.pageHint.textContent = id === 'studyPage' && ['teacher', 'admin'].includes(user.role)
        ? '全部章节开放，可自由浏览和测试题目。' : meta.hint;
    if (id === 'wrongPage') loadWrong();
    if (id === 'rankingPage') loadRank();
    if (id === 'profilePage') loadProfile();
    if (id === 'mctPage') openMctBoard();
    if (id === 'teacherPage') loadStudents(true);
    if (id === 'studentDetailPage') loadStudentDetail();
    if (id === 'adminPage') {
        loadSpatialAssessmentBoardLink();
        loadAdminQuestions();
    }
    if (id === 'assignmentsPage') {
        dom.pageTitle.textContent = user.role === 'student' ? '我的作业' : '作业管理';
        loadAssignments();
    }
    if (id === 'discussionPage') loadDiscussions();
    if (id === 'studyPage' && user.role === 'student') loadGameDashboard();
}

function resetSpatialAssessmentBoardLink() {
    dom.spatialAssessmentBoardLink.hidden = true;
    dom.spatialAssessmentBoardLink.removeAttribute('href');
}

async function loadSpatialAssessmentBoardLink() {
    const link = dom.spatialAssessmentBoardLink;
    if (!link.hidden) return;

    const session = workshopSession;
    try {
        const {r, d} = await req('/spatial-assessment/online/config');
        if (session !== workshopSession) return;
        if (r.ok && d.url) {
            link.href = d.url;
            link.hidden = false;
            return;
        }
    } catch {
        // Navigation to the page can retry a failed configuration request.
    }
    if (session === workshopSession && $('adminPage').classList.contains('active')) {
        note('暂时无法加载线上成绩看板入口', 'warning');
    }
}

async function openMctBoard() {
    const session = workshopSession;
    const page = $('mctPage');
    const stillOpen = () => session === workshopSession && page.classList.contains('active');
    try {
        if (!mctBoard) {
            const {createMctBoard} = await import('./spatial-assessment/mct-board.js?v=20261202-final-grades');
            if (!stillOpen()) return;
            mctBoard ??= createMctBoard(page);
        }
        await mctBoard.open();
    } catch {
        if (stillOpen()) $('mctStatus').textContent = '成绩看板加载失败。请刷新学习工坊页面后重试。';
    }
}

async function loadChapters() {
    dom.chapList.innerHTML = '<div class="empty-box">加载章节中...</div>';
    const {r, d} = await req(`${API_BASE}/chapters`);
    if (r.status === 401) {
        showLogin();
        return;
    }
    if (!d.success || !Array.isArray(d.chapters) || !d.chapters.length) {
        chapters = [];
        dom.chapList.innerHTML = '<div class="empty-box">暂无章节</div>';
        return;
    }
    chapters = d.chapters.map(item => ({
        chapter: Number(item.chapter), title: item.title,
        question_count: Number(item.question_count || 0),
        is_unlocked: ['teacher', 'admin'].includes(user?.role) ? 1 : Number(item.is_unlocked || 0), is_completed: Number(item.is_completed || 0)
    })).sort((a, b) => a.chapter - b.chapter);
    if (!chapters.some(chapter => chapter.chapter === curChap)) curChap = chapters[0].chapter;
    renderChapters();
}

function mergeChapterStatus(list) {
    if (!Array.isArray(list)) return;
    const map = new Map(list.map(item => [Number(item.chapter), item]));
    chapters = chapters.map(chapter => {
        const update = map.get(chapter.chapter);
        return update ? {...chapter, is_unlocked: ['admin', 'teacher'].includes(user?.role) ? 1 : Number(update.is_unlocked || 0), is_completed: Number(update.is_completed || 0)} : chapter;
    });
    renderChapters();
    if (user?.role === 'student' && dom.gameChapterMap) renderGameChapterMap();
}

function renderChapters() {
    if (!chapters.length) {
        dom.chapList.innerHTML = '<div class="empty-box">暂无章节</div>';
        return;
    }
    dom.chapList.innerHTML = chapters.map(chapter => {
        const unrestricted = ['teacher', 'admin'].includes(user?.role);
        const active = curChap === chapter.chapter ? 'active' : '';
        const lock = unrestricted ? '可浏览' : (chapter.is_completed ? '✅' : (chapter.is_unlocked ? '🔓' : '🔒'));
        return `<button class="chapter-btn ${active}" data-chapter="${chapter.chapter}" ${unrestricted || chapter.is_unlocked ? '' : 'disabled'}>` +
            `<span>第${chapter.chapter}章 ${esc(chapter.title)}（${chapter.question_count}题）</span><span class="lock">${lock}</span></button>`;
    }).join('');
}

function chapterInfo(chapter) { return chapters.find(item => item.chapter === Number(chapter)); }
function chapterIndex(chapter) { return chapters.findIndex(item => item.chapter === Number(chapter)); }

function pickChapter(chapter) {
    if (submitting) { note('正在提交，请稍候', 'warning'); return; }
    const info = chapterInfo(chapter);
    if (!info) return;
    if (challengePending() && Number(chapter) !== challengePending().chapter) {
        note('请先完成当前的同类补练，再继续章节闯关', 'warning'); openRemediation(); return;
    }
    if (!['teacher', 'admin'].includes(user?.role) && !info.is_unlocked) {
        note('该章节尚未解锁，请先完成前置章节', 'warning');
        return;
    }
    curChap = chapter;
    chapterStarted = false;
    renderChapters();
    loadQuestions(chapter);
}

function startChapterAnswering() {
    if (questionLoading || !currentQuestions().length) return;
    chapterStarted = true;
    updateQuestionNavigation();
    if (challengePending()) openRemediation();
    $('chapterQuestionArea')?.scrollIntoView({behavior: 'smooth', block: 'start'});
}

async function loadQuestions(chapter, preferredQuestion = null) {
    if (submitting) { note("正在提交，请稍候", "warning"); return; }
    saveQuestionState(); renderedQuestionKey = null;
    const requestId = ++questionLoadRequest, account = user;
    chapterStarted = false;
    questionLoading = true; updateQuestionNavigation();
    dom.qText.textContent = '正在加载题目...';
    dom.qImgBox.style.display = 'none';
    dom.analysis.style.display = 'none';
    const {r, d} = await req(`${API_BASE}/questions/${chapter}`);
    if (requestId !== questionLoadRequest || user !== account) return;
    questionLoading = false;
    if (r.status === 401) {
        showLogin();
        return;
    }
    if (r.status === 403) {
        note(d.message || '章节尚未解锁', 'warning');
        return;
    }
    if (!d.success || !Array.isArray(d.questions) || !d.questions.length) {
        dom.qText.textContent = '本章暂无题目';
        dom.opts.innerHTML = '';
        dom.submit.disabled = true;
        dom.next.disabled = true;
        $('chapterStartPanel').hidden = true;
        $('chapterQuestionArea').hidden = false;
        return;
    }
    if (user?.role === 'student' && d.challenge?.pending && d.challenge.pending.chapter !== Number(chapter)) {
        note('还有未完成的同类补练，已返回对应章节', 'warning');
        return loadQuestions(d.challenge.pending.chapter, d.challenge.pending.question_id);
    }
    qsByChap[chapter] = d.questions;
    applyChallenge(d.challenge);
    learningContext = null;
    curChap = Number(chapter);
    curIdx = preferredQuestion === 'last' ? d.questions.length - 1 : preferredQuestion ? Math.max(0, d.questions.findIndex(item => Number(item.id) === Number(preferredQuestion))) : 0;
    if (user?.role === 'student' && challengeState) {
        const target = challengeState.pending?.question_id || challengeState.current_question_id;
        const frontier = target ? d.questions.findIndex(q => q.id === target) : d.questions.length - 1;
        curIdx = preferredQuestion ? Math.min(curIdx, Math.max(0, frontier)) : Math.max(0, frontier);
    }
    dom.chapTitle.textContent = `第${chapter}章 ${d.chapter_title || ''}`.trim();
    renderChapters();
    renderQuestion();
}

function qType(question) { return (question?.question_type || 'single').toLowerCase(); }

function isAdminDrawingTest() { return user?.role === 'admin' && qType(curQ) === 'drawing'; }

function initDraft(type) {
    draft = {type, single: null, multiple: new Set(), fill: '', imageData: null, filename: '', reading: false};
}

function saveQuestionState() {
    if (!renderedQuestionKey || !draft || submitting) return;
    questionStates.set(renderedQuestionKey, {
        draft: {...draft, multiple: new Set(draft.multiple), reading: false}, submitted,
        feedback: dom.fb.textContent, feedbackClass: dom.fb.className, feedbackDisplay: dom.fb.style.display,
        analysis: dom.analysis.innerHTML, analysisDisplay: dom.analysis.style.display,
        options: [...dom.opts.querySelectorAll('.option')].map(button => button.className),
        quality: $('drawingQualityCheck')?.innerHTML || '',
        qualityClass: $('drawingQualityCheck')?.className || ''
    });
}

function restoreQuestionState(state) {
    Object.assign(draft, state.draft, {multiple: new Set(state.draft.multiple)});
    submitted = state.submitted;
    dom.opts.querySelectorAll('.option').forEach((button, index) => {
        button.className = state.options[index] || 'option';
        button.disabled = submitted;
    });
    if ($('fillAnswerInput')) {
        $('fillAnswerInput').value = draft.fill;
        $('fillAnswerInput').disabled = submitted;
    }
    if (draft.type === 'drawing' && draft.imageData) {
        $('drawingPreview').src = draft.imageData; $('drawingPreview').hidden = false;
        $('drawingFileName').textContent = draft.filename;
        $('drawingQualityCheck').innerHTML = state.quality;
        $('drawingQualityCheck').className = state.qualityClass;
        $('drawingQualityCheck').hidden = !state.quality;
        const locked = submitted && !isAdminDrawingTest();
        $('drawingFileInput').disabled = locked; $('drawingRemove').disabled = locked;
    }
    dom.fb.textContent = state.feedback; dom.fb.className = state.feedbackClass;
    dom.fb.style.display = state.feedbackDisplay;
    dom.analysis.innerHTML = state.analysis; dom.analysis.style.display = state.analysisDisplay;
    dom.submit.disabled = (submitted && !isAdminDrawingTest()) || (draft.type === 'drawing' && !draft.imageData);
    dom.submit.textContent = submitted ? (isAdminDrawingTest() ? '再次批改当前图片' : '已提交') : (draft.type === 'drawing' ? '提交批改' : '提交答案');
    if (submitted && user?.role === 'student') $('reviseAnswerBtn').hidden = false;
}

function renderQuestion(reset = false) {
    if (!reset) saveQuestionState();
    const list = currentQuestions();
    if (!list.length) {
        dom.qText.textContent = '本章暂无题目';
        return;
    }
    curQ = list[curIdx];
    renderedQuestionKey = `${user?.id}:${learningContext?.assignmentId || 'practice'}:${curQ.id}`;
    if (reset) questionStates.delete(renderedQuestionKey);
    const savedState = questionStates.get(renderedQuestionKey);
    renderLearningQuestion();
    const type = qType(curQ);
    dom.qText.textContent = curQ.text;
    dom.progress.textContent = type === 'drawing' ? `本章进度 ${curIdx + 1}/${list.length}` : `第${curIdx + 1}/${list.length}题`;
    $('drawingNumberBar').hidden = type !== 'drawing';
    if (type === 'drawing') {
        $('drawingQuestionSelect').innerHTML = list.map(item =>
            `<option value="${item.id}">${esc(item.question_code || '题号未配置')}</option>`).join('');
        $('drawingQuestionSelect').value = String(curQ.id);
        $('drawingQuestionSelect').disabled = false;
        $('drawingCurrentCode').textContent = `当前题号：${curQ.question_code || '未配置'}`;
    }
    if (curQ.image_path) {
        dom.qImg.src = curQ.image_path;
        dom.qImg.alt = '题目示意图';
        dom.qImgBox.style.display = 'block';
    } else {
        dom.qImg.removeAttribute('src');
        dom.qImgBox.style.display = 'none';
    }
    dom.opts.innerHTML = '';
    $('drawingTestHistory').hidden = true;
    $('drawingTestHistory').innerHTML = '';
    initDraft(type);
    if (type === 'drawing') {
        renderDrawingUpload();
    } else if (type === 'fill') {
        dom.opts.innerHTML = '<div class="fill-answer-wrap"><input id="fillAnswerInput" class="auth-input" placeholder="请输入填空答案"></div>';
        $('fillAnswerInput').oninput = event => draft.fill = event.target.value;
    } else if (type === 'judge') {
        addOpt('T', '正确', type);
        addOpt('F', '错误', type);
    } else {
        (curQ.options || []).filter(text => String(text || '').trim()).forEach((text, index) => {
            addOpt(String.fromCharCode(65 + index), text, type);
        });
    }
    submitted = false;
    dom.fb.style.display = 'none';
    dom.fb.className = 'feedback';
    dom.fb.textContent = '';
    dom.analysis.style.display = 'none';
    dom.submit.disabled = false;
    dom.submit.textContent = type === 'drawing' ? '提交批改' : '提交答案';
    if (type === 'drawing') dom.submit.disabled = true;
    if (savedState) restoreQuestionState(savedState);
    updateQuestionNavigation();
    if (isAdminDrawingTest()) loadDrawingTestHistory();
}

function renderDrawingUpload() {
    const mapping = curQ.drawing_mapping;
    const testHint = isAdminDrawingTest()
        ? `<div class="drawing-test-hint"><strong>管理员连续测试</strong><p>可重复批改同一图片，也可更换图片后继续测试。每次结果单独保存，测试不计积分。</p>${
            mapping ? `<p>统一题号：${esc(mapping.question_code)} · 模板 ${esc(mapping.topic_id)} 的第 ${mapping.sub_id} 小题
            <a href="/api/admin/drawing-template/${curQ.id}" target="_blank" rel="noopener">查看整页答案模板</a></p>` : '<p>本题尚未匹配答案模板</p>'}</div>`
        : '';
    dom.opts.innerHTML = `
        <div class="drawing-workspace">
            ${testHint}
            <h4>上传题号 ${esc(curQ.question_code || '未配置')} 的作业</h4>
            <p class="drawing-tip">请选择对应小题的清晰扫描图，保持方向正确并保留完整边框。支持 PNG、JPG，大小不超过 6MB。</p>
            <div class="drawing-upload-row">
                <label for="drawingFileInput">作业图片</label>
                <input id="drawingFileInput" type="file" accept="image/png,image/jpeg,.png,.jpg,.jpeg">
                <button id="drawingRemove" type="button" class="btn btn-small btn-light" disabled>移除图片</button>
            </div>
            <p id="drawingFileName" class="drawing-file-name" aria-live="polite">尚未选择图片</p>
            <div id="drawingQualityCheck" class="drawing-quality-check" hidden></div>
            <img id="drawingPreview" class="drawing-preview" alt="待提交的作业图片" hidden>
            <p class="drawing-tip">本次批改对应题号 ${esc(curQ.question_code || '未配置')}。请先核对作业上的习题和小题编号，再上传对应小题。</p>
        </div>`;
    const input = $('drawingFileInput');
    const currentDraft = draft;
    let selection = 0;
    const clear = () => {
        currentDraft.imageData = null;
        currentDraft.filename = '';
        currentDraft.reading = false;
        $('drawingPreview').hidden = true;
        $('drawingPreview').removeAttribute('src');
        $('drawingFileName').textContent = '尚未选择图片';
        $('drawingQualityCheck').hidden = true;
        $('drawingQualityCheck').innerHTML = '';
        $('drawingRemove').disabled = true;
        dom.submit.disabled = true;
    };
    $('drawingRemove').onclick = () => { selection++; clear(); input.value = ''; };
    input.onchange = async () => {
        const file = input.files?.[0];
        if (!file || submitting || (submitted && !isAdminDrawingTest())) return;
        const selected = ++selection;
        clear();
        if (!/\.(png|jpe?g)$/i.test(file.name) || file.size > 6 * 1024 * 1024 || !file.size) {
            input.value = '';
            note('请选择不超过 6MB 的 PNG 或 JPG 图片', 'warning');
            return;
        }
        currentDraft.reading = true;
        $('drawingFileName').textContent = '正在读取图片…';
        try {
            const data = await new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onload = () => resolve(reader.result);
                reader.onerror = reject;
                reader.readAsDataURL(file);
            });
            const preview = new Image();
            await new Promise((resolve, reject) => { preview.onload = resolve; preview.onerror = reject; preview.src = data; });
            if (draft !== currentDraft || selection !== selected) return;
            if (preview.width < 64 || preview.height < 64 || preview.width > 12000 || preview.height > 12000 || preview.width * preview.height > 40000000) {
                throw new Error('图片尺寸应为 64–12000 像素，总像素不超过 4000 万');
            }
            const quality = await inspectDrawingQuality(preview);
            const qualityBox = $('drawingQualityCheck');
            qualityBox.hidden = false;
            qualityBox.className = `drawing-quality-check ${quality.level}`;
            qualityBox.innerHTML = `<strong>${esc(quality.title)}</strong><span>${esc(quality.detail)}</span>${quality.level === 'warning' ? '<small>建议更换清晰、完整、方向正确的扫描图后再提交。</small>' : ''}`;
            currentDraft.imageData = data;
            currentDraft.filename = file.name;
            if (isAdminDrawingTest()) {
                submitted = false;
                dom.submit.textContent = '提交批改';
                dom.fb.style.display = 'none';
                dom.analysis.style.display = 'none';
            }
            $('drawingPreview').src = data;
            $('drawingPreview').hidden = false;
            $('drawingFileName').textContent = `${file.name} · ${preview.width} × ${preview.height} · ${(file.size / 1024 / 1024).toFixed(2)}MB`;
            $('drawingRemove').disabled = false;
            dom.submit.disabled = false;
        } catch (error) {
            if (draft !== currentDraft || selection !== selected) return;
            clear();
            input.value = '';
            note(error.message || '图片无法读取，请重新选择', 'error');
        } finally {
            if (draft === currentDraft && selection === selected) currentDraft.reading = false;
        }
    };
}

async function inspectDrawingQuality(image) {
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 900 / image.width, 900 / image.height);
    canvas.width = Math.max(1, Math.round(image.width * scale)); canvas.height = Math.max(1, Math.round(image.height * scale));
    const ctx = canvas.getContext('2d', {willReadFrequently:true}); ctx.drawImage(image,0,0,canvas.width,canvas.height);
    const pixels = ctx.getImageData(0,0,canvas.width,canvas.height).data;
    let sum=0, sumSq=0, dark=0, light=0;
    for(let i=0;i<pixels.length;i+=4){ const v=(pixels[i]*.299+pixels[i+1]*.587+pixels[i+2]*.114); sum+=v; sumSq+=v*v; if(v<35)dark++; if(v>245)light++; }
    const n=pixels.length/4, mean=sum/n, deviation=Math.sqrt(Math.max(0,sumSq/n-mean*mean)), darkRatio=dark/n, lightRatio=light/n;
    const ratio=image.width/image.height;
    if (deviation < 10 || (darkRatio > .65 && lightRatio < .12)) return {level:'warning',title:'图片可能过暗或模糊',detail:`亮度变化 ${deviation.toFixed(1)}，黑色区域 ${(darkRatio*100).toFixed(0)}%`};
    if (ratio < .35 || ratio > 3.5) return {level:'warning',title:'图片方向或裁切比例异常',detail:`当前比例 ${ratio.toFixed(2)}，请确认没有横竖方向错误或缺少边框`};
    if (lightRatio < .18) return {level:'warning',title:'图片背景偏暗',detail:'未检测到足够的白色纸面背景，可能影响批改'};
    return {level:'ok',title:'图片质量检查通过',detail:`${image.width} × ${image.height}，亮度和比例正常`};
}

function addOpt(value, label, type) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'option';
    button.dataset.value = value;
    button.textContent = label;
    button.onclick = () => clickOpt(button, type);
    dom.opts.appendChild(button);
}

function clickOpt(button, type) {
    if (submitted) return;
    if (type === 'multiple') {
        if (draft.multiple.has(button.dataset.value)) {
            draft.multiple.delete(button.dataset.value);
            button.classList.remove('selected');
        } else {
            draft.multiple.add(button.dataset.value);
            button.classList.add('selected');
        }
        return;
    }
    document.querySelectorAll('.option').forEach(item => item.classList.remove('selected'));
    button.classList.add('selected');
    draft.single = button.dataset.value;
}

function answerPayload() {
    if (!curQ || !draft) return null;
    if (draft.type === 'drawing') {
        return draft.reading ? null : draft.imageData;
    }
    if (draft.type === 'fill') return (draft.fill || '').trim() || null;
    if (draft.type === 'multiple') return draft.multiple.size ? Array.from(draft.multiple).sort().join('') : null;
    return draft.single;
}

function disp(answer, type) {
    if (answer === null || answer === undefined) return '-';
    if (type === 'drawing') return '绘图作品';
    if (type === 'judge') {
        const normalized = String(answer).toUpperCase();
        if (normalized === 'T') return '正确';
        if (normalized === 'F') return '错误';
    }
    return String(answer);
}

function mark(correct, answer, type) {
    if (['fill', 'drawing'].includes(type)) return;
    const buttons = [...document.querySelectorAll('.option')];
    if (type === 'multiple') {
        const correctSet = new Set(String(correct || '').toUpperCase().split(''));
        const answerSet = new Set(String(answer || '').toUpperCase().split(''));
        buttons.forEach(button => {
            const value = button.dataset.value;
            if (correctSet.has(value)) button.classList.add('correct');
            else if (answerSet.has(value)) button.classList.add('wrong');
            button.classList.remove('selected');
        });
        return;
    }
    buttons.forEach(button => {
        const value = button.dataset.value;
        if (String(correct).toUpperCase() === value.toUpperCase()) button.classList.add('correct');
        else if (String(answer).toUpperCase() === value.toUpperCase()) button.classList.add('wrong');
        button.classList.remove('selected');
    });
}

function showAnalysis(result, answer) {
    const type = result.question_type || qType(curQ);
    dom.analysis.innerHTML = `<h4>知识点：${esc(result.knowledge_point || '基础知识')}</h4>` +
        `<p>你的答案：${esc(disp(answer, type))}</p><p>参考结果：${esc(disp(result.correct_answer, type))}</p>` +
        `<p>说明：${esc(result.explanation || '暂无解析')}</p>`;
    dom.analysis.style.display = 'block';
}

async function submitAnswer() {
    if (isChapterChallenge() && challengePending()) { openRemediation(); return; }
    if (isChapterChallenge() && challengePassed()) return;
    const adminTest = isAdminDrawingTest();
    if (submitting || (submitted && !adminTest)) return;
    const answer = answerPayload();
    if (!answer) {
        note(qType(curQ) === 'drawing' ? '请先上传本题作业图片' : '请先完成作答再提交', 'warning');
        return;
    }
    const currentDraft = draft;
    const currentUser = user;
    const type = qType(curQ);
    const payload = {question_id: curQ.id};
    if (!learningContext && user?.role === 'student') payload.practice_mode = 'chapter';
    if (learningContext?.assignmentId) payload.assignment_id = learningContext.assignmentId;
    if (type === 'drawing') {
        payload.drawing = answer;
        payload.filename = draft.filename;
        payload.question_code = curQ.question_code;
    } else payload.answer = answer;
    submitting = true;
    dom.submit.disabled = true;
    dom.next.disabled = true;
    dom.prev.disabled = true;
    $('drawingQuestionSelect').disabled = true;
    dom.submit.textContent = type === 'drawing' ? '正在批改，请稍候…' : '正在提交…';
    dom.opts.querySelectorAll('button, input').forEach(control => control.disabled = true);
    dom.fb.textContent = type === 'drawing' ? '作业正在批改，通常需要几秒钟，请勿重复提交。' : '正在提交答案…';
    dom.fb.className = 'feedback';
    dom.fb.style.display = 'block';
    try {
        const {r, d} = await req(`${API_BASE}/submit`, {method: 'POST', body: JSON.stringify(payload)});
        if (user !== currentUser || draft !== currentDraft) return;
        if (r.status === 401) { showLogin(); return; }
        if (!d.success) {
            if (d.challenge) { applyChallenge(d.challenge); if (challengePending()) openRemediation(); }
            dom.fb.textContent = d.message || '提交失败，请重试';
            dom.fb.className = 'feedback wrong';
            if (adminTest) {
                dom.analysis.style.display = 'none';
                loadDrawingTestHistory();
            }
            return;
        }
        submitted = true;
        dom.next.disabled = false;
        dom.next.textContent = '下一题';
        setScore(d.new_score);
        mark(d.correct_answer, answer, d.question_type);
        if (type === 'drawing') {
            dom.fb.textContent = `题号 ${d.question_code} · 算法评分 ${d.drawing_score} 分，${d.correct ? '达到通过线' : '需要订正'}` +
                (adminTest ? ` · 耗时 ${d.drawing_elapsed_ms ?? '-'} ms · 可继续测试本题` : `，+${d.points_earned} 积分`);
        } else {
            dom.fb.textContent = d.correct ? `回答正确，+${d.points_earned}积分` : `回答错误，正确答案是 ${disp(d.correct_answer, d.question_type)}`;
        }
        dom.fb.className = `feedback ${d.correct ? 'correct' : 'wrong'}`;
        showAnalysis(d, answer);
        if (type === 'drawing' && d.drawing_result_path) {
            const link = document.createElement('a');
            link.href = d.drawing_result_path;
            link.target = '_blank';
            link.rel = 'noopener';
            link.title = '查看完整批改图';
            const result = document.createElement('img');
            result.src = d.drawing_result_path;
            result.alt = '算法批改结果，点击查看大图';
            result.className = 'drawing-result-image';
            link.appendChild(result);
            dom.analysis.appendChild(link);
        }
        mergeChapterStatus(d.chapter_statuses);
        if (adminTest) loadDrawingTestHistory();
        if (user?.role === 'student') {
            $('reviseAnswerBtn').hidden = false;
        }
        if (d.progress_message && !adminTest) note(d.progress_message, 'success', 3600);
        handleChallengeResult(d);
    } catch {
        if (user === currentUser && draft === currentDraft) {
            dom.fb.textContent = '网络连接失败，请检查网络后重试。';
            dom.fb.className = 'feedback wrong';
        }
    } finally {
        submitting = false;
        if (draft === currentDraft) {
            $('drawingQuestionSelect').disabled = false;
            dom.submit.disabled = (submitted && !adminTest) || (type === 'drawing' && !draft.imageData);
            dom.submit.textContent = submitted ? (adminTest ? '再次批改当前图片' : '已提交') : (type === 'drawing' ? '提交批改' : '提交答案');
            updateQuestionNavigation();
            if (!submitted || adminTest) {
                dom.opts.querySelectorAll('button, input').forEach(control => control.disabled = false);
                if (type === 'drawing') $('drawingRemove').disabled = !draft.imageData;
            }
        }
    }
    if (submitted && user === currentUser && !adminTest) {
        try {
            await loadRank();
            await loadProfile();
            if (user?.role === 'student') await loadWrong();
            if (user?.role === 'student') await loadGameDashboard(true);
        } catch { note('答案已保存，统计更新失败，请刷新页面', 'warning'); }
    }
}

let drawingHistoryRequest = 0;

async function loadDrawingTestHistory(before = null) {
    if (!isAdminDrawingTest()) return;
    const question = curQ;
    const currentUser = user;
    const requestId = ++drawingHistoryRequest;
    const panel = $('drawingTestHistory');
    panel.hidden = false;
    if (!before) panel.innerHTML = '<h4>本题测试记录</h4><p class="drawing-tip">正在加载…</p>';
    const more = panel.querySelector('.drawing-history-more');
    if (more) more.disabled = true;
    try {
        const {d} = await req(`${API_BASE}/admin/drawing-attempts/${question.id}${before ? '?before=' + before : ''}`);
        if (curQ !== question || user !== currentUser || requestId !== drawingHistoryRequest) return;
        if (!d.success) throw new Error(d.message || '测试记录加载失败');
        if (!before) panel.innerHTML = '<h4>本题测试记录</h4><p class="drawing-tip">最近的测试在前。记录保留在闯关大冒险中，可点击图片查看完整结果。</p><div class="drawing-attempts"></div>';
        const list = panel.querySelector('.drawing-attempts');
        const cards = (d.attempts || []).map(item => {
            const status = item.drawing_score != null ? `${item.drawing_score} 分` :
                ({timeout: '批改超时', failed: '批改失败'}[item.drawing_status] || '未生成评分');
            return `<article class="drawing-attempt">
                <div class="drawing-attempt-head"><strong>${esc(item.drawing_original_filename || '作业图片')}</strong><b>${esc(status)}</b></div>
                <p class="drawing-tip">题号 ${esc(item.drawing_question_code || question.question_code)} · 记录 #${item.id} · ${esc(new Date(item.created_at).toLocaleString())} · 耗时 ${item.drawing_elapsed_ms ?? '-'} ms</p>
                ${item.drawing_error ? `<p class="review-error">${esc(item.drawing_error)}</p>` : ''}
                <div class="drawing-attempt-links">
                    ${item.original_path ? `<a href="${esc(item.original_path)}" target="_blank" rel="noopener">查看原图</a>` : ''}
                    ${item.result_path ? `<a href="${esc(item.result_path)}" target="_blank" rel="noopener">查看批改图</a>` : ''}
                </div>
                ${item.result_path ? `<a href="${esc(item.result_path)}" target="_blank" rel="noopener"><img src="${esc(item.result_path)}" loading="lazy" class="drawing-result-image" alt="记录 ${item.id} 的批改结果"></a>` : ''}
            </article>`;
        }).join('');
        if (!before && !cards) list.innerHTML = '<div class="empty-box">本题还没有测试记录，上传图片开始测试。</div>';
        else list.insertAdjacentHTML('beforeend', cards);
        panel.querySelector('.drawing-history-more')?.remove();
        if (d.has_more) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-light drawing-history-more';
            button.textContent = '加载更早的测试';
            button.onclick = () => loadDrawingTestHistory(d.next_before);
            panel.appendChild(button);
        }
    } catch (error) {
        if (curQ !== question || user !== currentUser || requestId !== drawingHistoryRequest) return;
        if (!before) panel.innerHTML = '<h4>本题测试记录</h4><p class="review-error">记录加载失败，请重试。</p>';
        const retry = more || document.createElement('button');
        retry.type = 'button';
        retry.className = 'btn btn-light drawing-history-more';
        retry.disabled = false;
        retry.textContent = '重新加载记录';
        retry.onclick = () => loadDrawingTestHistory(before);
        if (!more) panel.appendChild(retry);
    }
}

function nextQ() {
    if (submitting || questionLoading) return;
    if (challengePending()) { openRemediation(); return; }
    if (isChapterChallenge() && !challengePassed()) { note('请先答对当前关卡，再继续下一题', 'warning'); return; }
    if (learningContext) { nextLearningQuestion(); return; }
    if (curIdx < currentQuestions().length - 1) {
        curIdx++; renderQuestion(); return;
    }
    const nextChapter = chapters[chapterIndex(curChap) + 1];
    if (nextChapter && (['teacher', 'admin'].includes(user?.role) || nextChapter.is_unlocked)) {
        loadQuestions(nextChapter.chapter);
    }
}

function previousQ() {
    if (submitting || questionLoading) return;
    if (challengePending()) { openRemediation(); return; }
    if (curIdx > 0) { curIdx--; renderQuestion(); return; }
    if (learningContext) return;
    const previousChapter = chapters[chapterIndex(curChap) - 1];
    if (previousChapter && (['teacher', 'admin'].includes(user?.role) || previousChapter.is_unlocked)) {
        loadQuestions(previousChapter.chapter, 'last');
    }
}

function updateQuestionNavigation() {
    const list = currentQuestions();
    const chapterGate = !learningContext && !chapterStarted;
    const index = chapterIndex(curChap);
    const canAccess = chapter => chapter && (['teacher', 'admin'].includes(user?.role) || chapter.is_unlocked);
    const hasPrevious = curIdx > 0 || (!learningContext && canAccess(chapters[index - 1]));
    const hasNext = curIdx < list.length - 1 || (!learningContext && canAccess(chapters[index + 1]));
    dom.prev.disabled = chapterGate || submitting || questionLoading || !list.length || !hasPrevious;
    // 作业末题保留返回完成情况的入口。
    dom.next.disabled = chapterGate || submitting || questionLoading || !list.length || (!hasNext && !learningContext);
    if (!questionLoading && !list.length) dom.submit.disabled = true;
    dom.next.textContent = learningContext && curIdx === list.length - 1 ? '查看完成情况' : '下一题';
    renderChapterVideo();
    renderChapterKnowledge();
    updateChapterStartMode();
    updateChallengeControls();
}

function updateChapterStartMode() {
    const hasQuestions = currentQuestions().length > 0;
    const intro = !learningContext && !questionLoading && !chapterStarted && hasQuestions;
    const startPanel = $('chapterStartPanel'), area = $('chapterQuestionArea');
    if (!startPanel || !area) return;
    // 只控制整个题目区，保留题图、订正入口等元素各自的显示条件。
    // 作业和专项练习直接显示题目，不经过章节导入页。
    area.hidden = questionLoading || intro;
    const progress = $('progress');
    if (progress) progress.hidden = questionLoading || intro || !hasQuestions;
    startPanel.hidden = !intro;
    if (intro) {
        startPanel.querySelector('h4').textContent = `第${curChap}章：先了解，再作答`;
        startPanel.querySelector('p').textContent = '点击“开始作答”后，知识卡和教学视频将收起，显示本章题目。';
    }
}

function renderChapterVideo() {
    const panel = $('chapterVideo'), link = $('chapterVideoLink');
    const list = currentQuestions();
    // 教学视频仅在章节导入阶段展示，开始作答后收起。
    panel.hidden = questionLoading || Boolean(learningContext) || chapterStarted || !list.length;
    link.removeAttribute('href');
    link.setAttribute('aria-disabled', 'true');
    link.setAttribute('tabindex', '-1');
    if (panel.hidden) return;

    const chapter = chapterInfo(curChap);
    $('chapterVideoChapter').textContent = `第${curChap}章 ${chapter?.title || ''}`.trim();
    let videoUrl = null;
    try {
        const configuredUrl = new URL(CHAPTER_VIDEO_URLS[curChap]);
        if (['http:', 'https:'].includes(configuredUrl.protocol)) videoUrl = configuredUrl.href;
    } catch {} // 空链接或无效链接保留待添加状态。

    $('chapterVideoStatus').textContent = videoUrl ? '可观看' : '待更新';
    $('chapterVideoDescription').textContent = videoUrl
        ? '结合本章练习回顾知识点，点击下方链接在新窗口观看教学视频。'
        : '本章教学视频准备中，添加后可在这里观看讲解与演示。';
    link.textContent = videoUrl ? '观看教学视频 ↗' : '视频待添加';
    if (videoUrl) {
        link.href = videoUrl;
        link.removeAttribute('aria-disabled');
        link.removeAttribute('tabindex');
    }
}

async function loadWrong() {
    const requestId = ++wrongRequest;
    if (!user || user.role !== 'student') {
        wrongQuestions = [];
        renderWrong();
        return;
    }
    dom.wrongList.innerHTML = '<div class="empty-box">加载中...</div>';
    $('wrongPagination').hidden = true;
    try {
        const {r, d} = await req(`${API_BASE}/wrong_questions`);
        if (requestId !== wrongRequest) return;
        if (r.status === 401) { showLogin(); return; }
        if (!d.success) throw new Error(d.message || '错题加载失败，请点击刷新重试');
        wrongQuestions = d.wrong_questions || [];
        renderWrong();
    } catch (error) {
        if (requestId === wrongRequest) dom.wrongList.innerHTML = `<div class="empty-box">${esc(error.message || '网络连接失败，请点击刷新重试')}</div>`;
    }
}

function renderWrong() {
    const total = wrongQuestions.length;
    const pageCount = Math.max(1, Math.ceil(total / wrongPageSize));
    wrongPage = Math.min(Math.max(1, wrongPage), pageCount);
    $('wrongPagination').hidden = !total;
    $('wrongTotal').textContent = `共 ${total} 道待订正错题`;
    if (!total) {
        dom.wrongList.innerHTML = '<div class="empty-box">暂无错题，继续保持。</div>';
        return;
    }
    const start = (wrongPage - 1) * wrongPageSize;
    const list = wrongQuestions.slice(start, start + wrongPageSize);
    dom.wrongList.innerHTML = list.map(item => {
        const image = item.image_path ? `<img src="${esc(item.image_path)}" class="wrong-image" alt="错题示意图">` : '';
        const drawingResult = item.drawing_result_path ? `<img src="${esc(item.drawing_result_path)}" class="wrong-image" alt="绘图批改结果">` : '';
        const drawingMeta = item.question_type === 'drawing' ? `<p>算法评分：${item.drawing_score} 分 ｜ 需要订正</p>` : '';
        return `<article class="list-item"><h4>第${item.chapter}章 · ${esc(item.text)}</h4>${image}${drawingResult}` +
            `<p>题型：${esc(item.question_type || 'single')} ｜ 知识点：${esc(item.knowledge_point || '-')}</p>` +
            `${drawingMeta}<p>最近答案：${esc(disp(item.your_last_answer, item.question_type))} ｜ 参考答案：${esc(item.question_type === 'drawing' ? '请结合批改图订正' : item.correct)} ｜ 累计错答：${item.wrong_count}</p>` +
            `<button class="btn btn-light jump-btn" data-chapter="${item.chapter}" data-question="${item.question_id}">去重练</button></article>`;
    }).join('');
    $('wrongPrevPageBtn').disabled = wrongPage <= 1;
    $('wrongNextPageBtn').disabled = wrongPage >= pageCount;
    $('wrongPageInfo').textContent = `第 ${wrongPage}/${pageCount} 页 · ${start + 1}–${start + list.length} / ${total} 题`;
    const pages = [...new Set([1, wrongPage - 1, wrongPage, wrongPage + 1, pageCount])]
        .filter(page => page >= 1 && page <= pageCount).sort((a, b) => a - b);
    let previous = 0;
    $('wrongPageNumbers').innerHTML = pages.map(page => {
        const gap = previous && page - previous > 1 ? '<span class="pagination-gap">…</span>' : '';
        previous = page;
        return `${gap}<button type="button" class="page-number ${page === wrongPage ? 'active' : ''}" data-wrong-page="${page}" ${page === wrongPage ? 'aria-current="page"' : ''}>${page}</button>`;
    }).join('');
}

function changeWrongPage(page) {
    if (!Number.isInteger(page)) return;
    wrongPage = page;
    renderWrong();
    dom.wrongList.scrollIntoView({behavior: 'smooth', block: 'start'});
}

async function jumpWrong(event) {
    if (submitting) { note('正在提交，请稍候', 'warning'); return; }
    const button = event.target.closest('.jump-btn');
    if (!button) return;
    const chapter = Number(button.dataset.chapter);
    const question = Number(button.dataset.question);
    await loadChapters();
    if (!chapterInfo(chapter)?.is_unlocked) {
        note('该章节当前未解锁，无法跳转', 'warning');
        return;
    }
    setPage('studyPage');
    curChap = chapter;
    renderChapters();
    await loadQuestions(chapter, question);
}

async function loadRank() {
    dom.rankList.innerHTML = '<div class="empty-box">加载中...</div>';
    const {d} = await req(`${API_BASE}/ranking?board=${encodeURIComponent(rankingBoard)}`);
    const list = d.ranking || [];
    $('rankingHint').textContent = d.label === '积分' ? '每一次正确作答，都在刷新你的最佳排名。' : d.label === '本周进步' ? '按最近 7 天作业通过率和完成表现排名。' : '按最近 7 天提交和订正次数排名。';
    if (!d.success || !list.length) {
        dom.rankList.innerHTML = '<div class="empty-box">暂无排名数据</div>';
        return;
    }
    const medals = ['🥇', '🥈', '🥉'];
    const valueLabel = d.label || '积分';
    const podiumOrder = [1, 0, 2].filter(index => list[index]);
    const podium = podiumOrder.length ? `<div class="rank-podium">${podiumOrder.map(index => {
        const item = list[index];
        const place = index + 1;
        const mine = user && Number(item.id) === Number(user.id);
        return `<article class="podium-card place-${place} ${mine ? 'mine' : ''}">` +
            `<div class="podium-crown">${medals[index]}</div><div class="rank-avatar">${esc(String(item.username).charAt(0) || '学')}</div>` +
            `<strong>${esc(item.username)}</strong><span>第 ${place} 名</span><b>${Number(item.score || 0).toFixed(valueLabel === '积分' ? 0 : 1)}<small> ${valueLabel === '积分' ? '分' : valueLabel}</small></b>` +
            `${mine ? '<em>我的排名</em>' : ''}</article>`;
    }).join('')}</div>` : '';
    const rows = list.map((item, index) => {
        const mine = user && Number(item.id) === Number(user.id);
        const initial = esc(String(item.username).charAt(0) || '学');
        return `<div class="rank-row place-${index + 1} ${mine ? 'mine' : ''}">` +
            `<span class="rank-no">${medals[index] || `#${index + 1}`}</span><span class="rank-avatar mini">${initial}</span>` +
            `<span class="rank-name"><strong>${esc(item.username)}</strong>${mine ? '<small>我</small>' : ''}</span>` +
            `<span class="rank-score">${Number(item.score || 0).toFixed(valueLabel === '积分' ? 0 : 1)}<small> ${valueLabel === '积分' ? '分' : valueLabel}</small></span></div>`;
    }).join('');
    dom.rankList.innerHTML = `${podium}<div class="rank-table">${rows}</div>`;
}

async function loadProfile() {
    if (!user) return;
    dom.profileUser.textContent = user.username;
    dom.profileRole.textContent = roleLabel(user.role);
    const {r, d} = await req(`${API_BASE}/profile/stats`);
    if (r.status === 401) {
        showLogin();
        return;
    }
    if (!d.success) return;
    const stats = d.stats || {};
    dom.profileScore.textContent = String(stats.score ?? 0);
    dom.profileTotal.textContent = String(stats.total_answers ?? 0);
    dom.profileAcc.textContent = `${stats.accuracy ?? 0}%`;
    dom.profileWrong.textContent = String(stats.unresolved_wrong_count ?? 0);
    dom.profileUsualScore.textContent = `${stats.usual_score ?? 0}分`;
    dom.profilePraiseCount.textContent = String(stats.praises_count ?? 0);
    loadPraises();
    setScore(stats.score ?? score);
}

function gameLevel(xp) {
    const level = Math.floor(Math.max(0, xp) / 100) + 1;
    const names = ['制图新手', '投影学徒', '三视图熟练者', '组合体挑战者', '工程图学达人'];
    return {level, name: names[Math.min(names.length - 1, level - 1)]};
}

function gameMissionLink(page) {
    if (!page) return;
    setPage(page);
    if (page === 'studyPage') dom.qText?.scrollIntoView({behavior: 'smooth', block: 'center'});
}

function renderGameMission(item) {
    const state = item.done ? 'done' : '';
    return `<button type="button" class="mission-item ${state}" data-game-page="${esc(item.page)}">` +
        `<span class="mission-icon">${item.done ? '✓' : item.icon}</span><span class="mission-copy"><strong>${esc(item.title)}</strong><small>${esc(item.body)}</small></span>` +
        `<span class="mission-xp">+${item.xp} XP</span></button>`;
}

function renderGameBadges(badges) {
    const earned = badges.filter(item => item.earned).length;
    dom.gameBadgeCount.textContent = `${earned}/${badges.length}`;
    dom.gameBadges.innerHTML = badges.map(item => `<div class="game-badge ${item.earned ? 'earned' : 'locked'}" title="${esc(item.tip)}"><span class="badge-symbol">${item.earned ? item.icon : '🔒'}</span><strong>${esc(item.title)}</strong><small>${esc(item.earned ? '已获得' : item.tip)}</small></div>`).join('');
}

function renderGameChapterMap() {
    if (!chapters.length) {
        dom.gameChapterMap.innerHTML = '<div class="empty-box">暂无章节地图</div>';
        return;
    }
    const unrestricted = ['teacher', 'admin'].includes(user?.role);
    dom.gameChapterMap.innerHTML = chapters.map((chapter, index) => {
        const unlocked = unrestricted || chapter.is_unlocked;
        const complete = Boolean(chapter.is_completed);
        const status = complete ? 'completed' : unlocked ? 'current' : 'locked';
        const icon = complete ? '✓' : unlocked ? chapter.chapter : '🔒';
        const connector = index < chapters.length - 1 ? '<span class="map-connector" aria-hidden="true"></span>' : '';
        return `<button type="button" class="map-node ${status}" data-game-chapter="${chapter.chapter}" ${unlocked ? '' : 'disabled'}><span class="map-node-icon">${icon}</span><span><strong>第${chapter.chapter}章</strong><small>${esc(chapter.title)}</small></span></button>${connector}`;
    }).join('');
}

async function loadGameDashboard(force = false) {
    if (user?.role !== 'student' || !dom.gameMissions) return;
    if (!force && dom.gameMissions.dataset.loaded === '1') renderGameChapterMap();
    dom.gameMissions.innerHTML = '<div class="empty-box">正在生成今日任务…</div>';
    try {
        const [profile, todo, praise] = await Promise.all([
            req(`${API_BASE}/profile/stats`),
            req(`${API_BASE}/learning/todo`),
            req(`${API_BASE}/learning/praises`)
        ]);
        if (profile.r.status === 401) { showLogin(); return; }
        const stats = profile.d.stats || {};
        const todoItems = todo.d.items || [];
        const praiseCount = Number(stats.praises_count || praise.d.praises?.length || 0);
        const completedAssignments = todoItems.filter(item => item.kind === 'assignment' && String(item.body || '').startsWith('已完成')).length;
        const revisionDone = Number(stats.total_answers || 0) > 0 && Number(stats.unresolved_wrong_count || 0) === 0;
        const xp = Number(stats.total_answers || 0) * 10 + Number(stats.correct_answers || 0) * 5 + Number(stats.completed_chapters || 0) * 30 + praiseCount * 20;
        const level = gameLevel(xp), currentXp = xp % 100;
        dom.gameLevelName.textContent = `${level.name} · Lv.${level.level}`;
        dom.gameXpText.textContent = `${currentXp} / 100 XP`;
        dom.gameXpBar.style.width = `${currentXp}%`;
        dom.gameStreak.textContent = `🔥 ${Math.max(0, Number(stats.completed_chapters || 0) + (Number(stats.total_answers || 0) ? 1 : 0))} 天`;
        const missions = [
            {icon: '✎', title: '完成一道练习', body: stats.total_answers ? '今天已经留下闯关大冒险记录' : '去闯关练习完成第一题', done: Number(stats.total_answers || 0) > 0, xp: 10, page: 'studyPage'},
            {icon: '↻', title: '整理一次订正', body: revisionDone ? '错题已经处理得很棒' : '打开错题集完成订正', done: revisionDone, xp: 15, page: 'wrongPage'},
            {icon: '★', title: '处理一份作业', body: completedAssignments ? '已有作业全部通过' : '查看作业和老师反馈', done: completedAssignments > 0, xp: 20, page: 'assignmentsPage'}
        ];
        dom.gameMissions.innerHTML = missions.map(renderGameMission).join('');
        dom.gameMissions.dataset.loaded = '1';
        dom.gameMissions.querySelectorAll('[data-game-page]').forEach(button => button.onclick = () => gameMissionLink(button.dataset.gamePage));
        renderGameBadges([
            {icon: '🌱', title: '首题出发', tip: '完成第一道题', earned: Number(stats.total_answers || 0) >= 1},
            {icon: '🎯', title: '连中三题', tip: '累计答对 3 题', earned: Number(stats.correct_answers || 0) >= 3},
            {icon: '🗺️', title: '章节点亮', tip: '完成一个章节', earned: Number(stats.completed_chapters || 0) >= 1},
            {icon: '📚', title: '作业通关', tip: '完成一份作业', earned: completedAssignments > 0},
            {icon: '🛠️', title: '订正勇士', tip: '处理错题并完成订正', earned: revisionDone},
            {icon: '⭐', title: '老师之星', tip: '收到老师表扬卡', earned: praiseCount > 0}
        ]);
        renderGameChapterMap();
    } catch (error) {
        dom.gameMissions.innerHTML = `<div class="empty-box">${esc(error.message || '进度暂时无法加载')}</div>`;
    }
}

function continueGame() {
    if (user?.role !== 'student') return;
    const target = chapters.find(chapter => chapter.is_unlocked && !chapter.is_completed) || chapters.find(chapter => chapter.is_unlocked) || chapters[0];
    if (!target) return note('暂无可闯关章节', 'warning');
    setPage('studyPage');
    pickChapter(target.chapter);
}

async function loadPraises() {
    if (user?.role !== 'student' || !dom.praiseList) return;
    try {
        const {d} = await req(`${API_BASE}/learning/praises`);
        dom.praiseList.innerHTML = (d.praises || []).map(item => `<article class="praise-item"><span class="praise-icon">⭐</span><div><strong>${esc(item.title)}</strong><p>${esc(item.body || '继续保持这份认真！')}</p><small>${esc(item.teacher_name)}老师 · ${learningTime(item.created_at)}</small></div></article>`).join('') || '<div class="empty-box">还没有表扬卡，完成一次认真作业就有机会收到老师的鼓励。</div>';
    } catch { dom.praiseList.innerHTML = '<div class="empty-box">表扬卡暂时无法加载。</div>'; }
}

async function sendPraise() {
    const selected = Number(dom.praiseStudentSelect?.value || selectedStudentId || 0);
    if (!selected) return note('请先选择要表扬的学生', 'warning');
    selectedStudentId = selected;
    const title = $('praiseTitle').value.trim(), body = $('praiseBody').value.trim(), button = $('sendPraiseBtn');
    if (!title) return note('请先填写表扬标题', 'warning');
    button.disabled = true;
    try {
        const {d} = await req(`${API_BASE}/teacher/praise`, {method:'POST', body:JSON.stringify({student_id:selected,title,body})});
        if (!d.success) return note(d.message || '发送失败', 'error');
        $('praiseTitle').value = ''; $('praiseBody').value = ''; $('praisePreset').value = '';
        note('表扬卡已发送给学生', 'success');
    } finally { button.disabled = false; }
}

async function changePwd() {
    const oldPassword = dom.oldPwd.value;
    const newPassword = dom.newPwd.value;
    const confirmation = dom.confirmPwd.value;
    if (!oldPassword || !newPassword || !confirmation) {
        note('请完整填写旧密码、新密码和确认密码', 'warning');
        return;
    }
    if (newPassword.length < 6 || newPassword !== confirmation) {
        note(newPassword.length < 6 ? '新密码至少 6 位' : '两次输入的新密码不一致', 'warning');
        return;
    }
    const {r, d} = await req(`${API_BASE}/profile/password`, {
        method: 'POST', body: JSON.stringify({old_password: oldPassword, new_password: newPassword})
    });
    if (r.status === 401) showLogin();
    if (!d.success) {
        note(d.message || '修改密码失败', 'error');
        return;
    }
    dom.oldPwd.value = dom.newPwd.value = dom.confirmPwd.value = '';
    note('密码修改成功', 'success');
}

function filterParams() {
    const params = new URLSearchParams();
    const put = (key, value) => { if (value !== '') params.append(key, value); };
    put('keyword', dom.keyword.value.trim());
    put('min_score', dom.minScore.value.trim());
    put('max_score', dom.maxScore.value.trim());
    put('min_accuracy', dom.minAcc.value.trim());
    put('min_answers', dom.minAns.value.trim());
    put('min_completed_chapters', dom.minComp.value.trim());
    return params;
}

async function loadStudents(withFilter = true) {
    if (!user || !['teacher', 'admin'].includes(user.role)) return;
    dom.teacherBody.innerHTML = '<tr><td colspan="13">加载中...</td></tr>';
    const params = withFilter ? filterParams() : new URLSearchParams();
    const url = params.toString() ? `${API_BASE}/teacher/students?${params}` : `${API_BASE}/teacher/students`;
    const {r, d} = await req(url);
    if (r.status === 401) showLogin();
    if (!d.success) {
        dom.teacherBody.innerHTML = `<tr><td colspan="13">${esc(d.message || '加载失败')}</td></tr>`;
        return;
    }
    students = d.students || [];
    renderStudents(students);
    renderTeacherCommandCenter(students);
    // 学生列表刷新后同步更新表扬卡的目标学生选项，避免详情页沿用旧名单。
    renderPraiseStudentSelect();
}

function renderTeacherCommandCenter(list) {
    if (!dom.teacherStudentCount) return;
    const count = list.length;
    const avg = count ? list.reduce((sum, item) => sum + Number(item.accuracy || 0), 0) / count : 0;
    const completed = list.reduce((sum, item) => sum + Number(item.completed_chapters || 0), 0);
    const unlocked = list.reduce((sum, item) => sum + Number(item.unlocked_chapters || 0), 0);
    const attention = list.filter(item => Number(item.accuracy || 0) < 60 && Number(item.total_answers || 0) > 0).length;
    dom.teacherStudentCount.textContent = count;
    dom.teacherAvgAccuracy.textContent = `${avg.toFixed(1)}%`;
    dom.teacherChapterProgress.textContent = `${unlocked ? Math.round(completed / unlocked * 100) : 0}%`;
    dom.teacherAttentionCount.textContent = attention;
}

function focusTeacherStudents() {
    const attention = students.filter(item => Number(item.accuracy || 0) < 60 && Number(item.total_answers || 0) > 0);
    if (!attention.length) return note('当前没有低于 60% 的待关注学生', 'success');
    dom.keyword.value = '';
    dom.minAcc.value = '';
    renderStudents(attention);
    dom.teacherBody.closest('.table-wrap')?.scrollIntoView({behavior: 'smooth', block: 'start'});
    note(`已筛出 ${attention.length} 位待关注学生`, 'info');
}

function focusTeacherPraise() {
    const target = students.find(item => Number(item.accuracy || 0) >= 80) || students[0];
    if (!target) return note('暂无学生数据，请先刷新列表', 'warning');
    openStudentDetail(target.id);
    setTimeout(() => $('praiseTitle')?.focus(), 250);
}

function openStudentDetail(studentId) {
    if (!['teacher', 'admin'].includes(user?.role)) return;
    selectedStudentId = Number(studentId);
    setPage('studentDetailPage');
}

function renderPraiseStudentSelect() {
    const select = dom.praiseStudentSelect;
    if (!select) return;
    const previous = Number(selectedStudentId || select.value || 0);
    const list = Array.isArray(students) ? students.filter(item => item && Number(item.id) > 0) : [];
    const unique = new Map(list.map(item => [Number(item.id), item]));
    const current = unique.get(previous);
    if (!current && previous) {
        const detailName = dom.detailTitle?.textContent?.split(' · ')[0] || `学生 ${previous}`;
        unique.set(previous, {id: previous, username: detailName});
    }
    const options = [...unique.values()].sort((a, b) => String(a.username || '').localeCompare(String(b.username || ''), 'zh-CN'));
    select.innerHTML = '<option value="">选择学生</option>' + options.map(item => `<option value="${Number(item.id)}">${esc(item.username || `学生 ${item.id}`)}</option>`).join('');
    select.value = previous && unique.has(previous) ? String(previous) : '';
    select.disabled = !options.length;
}

async function loadStudentDetail() {
    if (!selectedStudentId || !['teacher', 'admin'].includes(user?.role)) return;
    const student = students.find(item => Number(item.id) === selectedStudentId);
    dom.detailTitle.textContent = student ? `${student.username} · 学生详情` : '学生详情';
    dom.detailHint.textContent = '作业批改、老师评语和撤销审核集中在此查看。';
    renderPraiseStudentSelect();
    dom.detailSummary.innerHTML = student ? [
        ['当前积分', student.score], ['闯关大冒险完成题数', student.total_answers], ['正确率', `${student.accuracy}%`],
        ['完成章节', `${student.completed_chapters}/${student.unlocked_chapters}`]
    ].map(([label, value]) => `<div class="stat-card"><span>${label}</span><strong>${esc(value)}</strong></div>`).join('') : '<div class="empty-box">正在加载学生信息…</div>';
    dom.detailAssignments.innerHTML = '<div class="empty-box">正在加载作业…</div>';
    try {
        const {r, d} = await req(`${API_BASE}/learning/assignments?student_id=${selectedStudentId}`);
        if (r.status === 401) return showLogin();
        if (!d.success) throw new Error(d.message || '作业加载失败');
        dom.detailAssignments.innerHTML = (d.assignments || []).map(item => `<article class="learning-card assignment-card"><div class="assignment-card-head"><h4>${esc(item.title)}</h4><span class="learning-badge ${item.status === 'completed' ? 'success' : item.status === 'revision' ? 'warning' : ''}">${esc(item.status === 'completed' ? '已完成' : item.status === 'revision' ? '待订正' : '进行中')}</span></div><p class="page-hint">截止：${esc(new Date(item.due_at).toLocaleString('zh-CN'))}</p><p>完成 ${item.submitted || 0}/${item.total || item.question_count || 0} 题 · 最近得分 ${item.score ?? '—'}</p></article>`).join('') || '<div class="empty-box">该学生暂未参与作业。</div>';
    } catch (error) { dom.detailAssignments.innerHTML = `<div class="empty-box">${esc(error.message)}</div>`; }
    if (typeof loadReviewAssignments === 'function') await loadReviewAssignments(selectedStudentId);
}

async function loadDrawingReviews() {
    if (!user || !['teacher', 'admin'].includes(user.role) || !dom.reviewList) return;
    dom.reviewList.innerHTML = '<div class="empty-box">加载批改记录...</div>';
    const params = new URLSearchParams();
    if (dom.reviewUser?.value.trim()) params.set('username', dom.reviewUser.value.trim());
    if (dom.reviewStatus?.value) params.set('status', dom.reviewStatus.value);
    const url = params.toString() ? `${API_BASE}/teacher/drawing-reviews?${params}` : `${API_BASE}/teacher/drawing-reviews`;
    const {r, d} = await req(url);
    if (r.status === 401) return showLogin();
    if (!d.success) {
        dom.reviewList.innerHTML = `<div class="empty-box">${esc(d.message || '批改记录加载失败')}</div>`;
        return;
    }
    if (!d.reviews?.length) {
        dom.reviewList.innerHTML = '<div class="empty-box">暂无绘图批改记录</div>';
        return;
    }
    dom.reviewList.innerHTML = d.reviews.map(item => {
        const score = item.drawing_score == null ? '待复核' : `${item.drawing_score} 分`;
        const status = item.drawing_status === 'completed' ? '已完成' : (item.drawing_status || '未知');
        const resultImage = item.result_path ? `<figure><img src="${esc(item.result_path)}" alt="算法结果图"><figcaption>算法结果</figcaption></figure>` : '';
        return `<article class="review-card"><div class="review-card-head"><strong>${esc(item.username)}</strong><span>${esc(item.source_key || '')}</span><b class="review-score">${score}</b></div>` +
            `<p class="review-title">${esc(item.text)}</p><p class="review-meta">题号：${esc(item.drawing_question_code || '-')} · 状态：${esc(status)} · 耗时：${item.drawing_elapsed_ms || '-'} ms</p>` +
            `<div class="review-images"><figure><img src="${esc(item.original_path)}" alt="学生作答图"><figcaption>学生原图</figcaption></figure>${resultImage}</div>` +
            (item.drawing_error ? `<p class="review-error">${esc(item.drawing_error)}</p>` : '') + '</article>';
    }).join('');
}

function renderStudents(list) {
    if (!Array.isArray(list) || !list.length) {
        dom.teacherBody.innerHTML = '<tr><td colspan="13">暂无学生数据</td></tr>';
        return;
    }
    dom.teacherBody.innerHTML = list.map(student => `<tr><td>${student.id}</td><td>${esc(student.username)}</td>` +
        `<td>${student.score}</td><td>${student.total_answers}</td><td>${student.correct_answers}</td>` +
        `<td>${student.wrong_answers}</td><td>${student.accuracy}%</td>` +
        `<td>${student.completed_chapters}/${student.unlocked_chapters}</td>` +
        `<td><div class="inline-tool"><input type="number" min="0" class="mini-input" id="score-input-${student.id}" value="${student.score}"><button class="btn btn-small save-score-btn" data-id="${student.id}">保存</button></div></td>` +
        `<td><div class="inline-tool"><input type="text" class="mini-input" id="pwd-input-${student.id}" value="123456"><button class="btn btn-small reset-password-btn" data-id="${student.id}">重置</button></div></td>` +
        `<td><button class="btn btn-small reset-learning-btn" data-id="${student.id}">重置</button></td>` +
        `<td><div class="inline-tool"><input type="number" min="1" class="mini-input" id="unlock-input-${student.id}" placeholder="章号"><button class="btn btn-small unlock-chapter-btn" data-id="${student.id}">解锁</button></div></td>` +
        `<td><button class="btn btn-small view-student-btn" data-id="${student.id}">查看详情</button></td></tr>`).join('');
}

async function teacherAction(event) {
    const view = event.target.closest('.view-student-btn');
    if (view) return openStudentDetail(Number(view.dataset.id));
    const save = event.target.closest('.save-score-btn');
    if (save) {
        const id = Number(save.dataset.id);
        const value = Number($(`score-input-${id}`).value);
        if (!Number.isInteger(value) || value < 0) return note('积分必须是大于等于 0 的整数', 'warning');
        return setStuScore(id, value);
    }
    const password = event.target.closest('.reset-password-btn');
    if (password) {
        const id = Number(password.dataset.id);
        const value = $(`pwd-input-${id}`).value.trim();
        if (value.length < 6) return note('新密码至少需要 6 位', 'warning');
        return resetStuPwd(id, value);
    }
    const learning = event.target.closest('.reset-learning-btn');
    if (learning) return resetStuLearning(Number(learning.dataset.id));
    const unlock = event.target.closest('.unlock-chapter-btn');
    if (unlock) {
        const id = Number(unlock.dataset.id);
        const chapter = Number($(`unlock-input-${id}`).value.trim());
        if (!Number.isInteger(chapter) || chapter < 1) return note('请输入有效章节号', 'warning');
        return unlockStuChapter(id, chapter);
    }
}

async function setStuScore(id, value) {
    const {d} = await req(`${API_BASE}/teacher/students/${id}/score`, {method: 'POST', body: JSON.stringify({score: value})});
    if (!d.success) return note(d.message || '积分更新失败', 'error');
    note('积分更新成功', 'success');
    await loadStudents(true);
    await loadRank();
}

async function resetStuPwd(id, password) {
    const {d} = await req(`${API_BASE}/teacher/students/${id}/reset_password`, {method: 'POST', body: JSON.stringify({new_password: password})});
    if (!d.success) return note(d.message || '密码重置失败', 'error');
    note(`已重置 ${d.username} 的密码`, 'success');
}

async function resetStuLearning(id) {
    const {d} = await req(`${API_BASE}/teacher/students/${id}/reset_learning`, {method: 'POST'});
    if (!d.success) return note(d.message || '重置学习失败', 'error');
    note(d.message || '学习进度已重置', 'success');
    await loadStudents(true);
    await loadRank();
}

async function unlockStuChapter(id, chapter) {
    const {d} = await req(`${API_BASE}/teacher/students/${id}/unlock_chapter`, {method: 'POST', body: JSON.stringify({chapter})});
    if (!d.success) return note(d.message || '章节解锁失败', 'error');
    note(d.message || '章节解锁成功', 'success');
    await loadStudents(true);
}

async function loadAdminQuestions() {
    if (!user || user.role !== 'admin') return;
    dom.adminList.innerHTML = '<div class="empty-box">正在加载题库...</div>';
    const {r, d} = await req(`${API_BASE}/admin/questions`);
    if (r.status === 401) return showLogin();
    if (!d.success) {
        dom.adminList.innerHTML = `<div class="empty-box">${esc(d.message || '题库加载失败')}</div>`;
        return;
    }
    adminQuestions = d.questions || [];
    renderAdminCommandCenter(adminQuestions);
    loadDrawingEngineStatus();
    adminQuestionPage = 1;
    const current = dom.adminChapter.value;
    const chapterOptions = [...new Map(adminQuestions.map(item => [item.chapter, item.chapter_title])).entries()];
    dom.adminChapter.innerHTML = '<option value="">全部章节</option>' + chapterOptions.map(([id, title]) =>
        `<option value="${id}">第${id}章 ${esc(title)}</option>`).join('');
    dom.adminChapter.value = current;
    renderAdminQuestions();
}

function renderAdminCommandCenter(list) {
    if (!dom.adminQuestionCount) return;
    dom.adminQuestionCount.textContent = list.length;
    dom.adminChapterCount.textContent = new Set(list.map(item => Number(item.chapter))).size;
    dom.adminDrawingCount.textContent = list.filter(item => String(item.question_type).toLowerCase() === 'drawing').length;
    dom.adminKnowledgeCount.textContent = new Set(list.map(item => String(item.knowledge_point || '').trim()).filter(Boolean)).size;
}

async function loadDrawingEngineStatus() {
    if (!dom.engineStatus || !user || user.role !== 'admin') return;
    const {d} = await req(`${API_BASE}/admin/drawing-engine`);
    if (!d.success) { dom.engineStatus.textContent = '绘图批改环境检查失败'; return; }
    dom.engineStatus.className = `engine-status-card ${d.runtime_ready ? 'ready' : 'not-ready'}`;
    dom.engineStatus.textContent = d.engine_exists && d.runtime_ready
        ? `绘图批改程序已就绪 · 模板 ${d.template_topics?.length || 0} 个题组 · 通过线 ${d.score_threshold} 分`
        : (d.runtime_error || '绘图批改程序暂不可用');
}

function renderAdminQuestions() {
    const chapter = dom.adminChapter.value;
    const keyword = dom.adminKeyword.value.trim().toLowerCase();
    const list = adminQuestions.filter(item => {
        if (chapter && String(item.chapter) !== chapter) return false;
        const haystack = `${item.text} ${item.source_key || ''} ${item.knowledge_point || ''}`.toLowerCase();
        return !keyword || haystack.includes(keyword);
    });
    const pageCount = Math.max(1, Math.ceil(list.length / adminQuestionPageSize));
    adminQuestionPage = Math.min(Math.max(1, adminQuestionPage), pageCount);
    const start = (adminQuestionPage - 1) * adminQuestionPageSize;
    const pageItems = list.slice(start, start + adminQuestionPageSize);
    dom.adminTotal.textContent = `数据库共 ${adminQuestions.length} 题，筛选到 ${list.length} 题`;
    if (!list.length) {
        dom.adminList.innerHTML = '<div class="empty-box">没有符合条件的题目</div>';
        dom.adminPagination.hidden = true;
        return;
    }
    dom.adminList.innerHTML = pageItems.map(item => {
        const image = item.image_path ? `<img src="${esc(item.image_path)}" class="admin-question-image" alt="题目图片">` : '';
        const options = (item.options || []).filter(option => String(option || '').trim()).map((option, index) =>
            `<li>${String.fromCharCode(65 + index)}. ${esc(option)}</li>`).join('');
        return `<article class="admin-question-card">` +
            `<div class="admin-question-head"><span>第${item.chapter}章 · ${esc(item.chapter_title)}</span>` +
            `<span class="type-badge">${esc({single: '单选', multiple: '多选', judge: '判断', fill: '填空', drawing: '绘图'}[item.question_type] || item.question_type)} · ${esc({1: '基础', 2: '进阶', 3: '挑战'}[item.difficulty] || '基础')}</span></div>` +
            `<h4>${item.question_code ? '' : '#' + item.id + ' '}${esc(item.text)}</h4>${image}${options ? `<ol>${options}</ol>` : ''}` +
            `<div class="admin-question-meta"><p><strong>答案：</strong>${esc(item.correct_answer || (item.question_type === 'drawing' ? '主观绘图' : '-'))}</p>` +
            `<p><strong>知识点：</strong>${esc(item.knowledge_point || '-')}</p>` +
            `<p><strong>解析：</strong>${esc(item.explanation || '-')}</p>` +
            `<p><strong>来源：</strong>${esc(item.source_key || '-')}</p></div>` +
            `<button type="button" class="btn btn-light question-edit-button" data-edit-question="${item.id}">编辑题目</button></article>`;
    }).join('');
    renderAdminPagination(list.length, pageCount, start, pageItems.length);
}

function renderAdminPagination(total, pageCount, start, visibleCount) {
    dom.adminPagination.hidden = false;
    dom.adminPrev.disabled = adminQuestionPage <= 1;
    dom.adminNext.disabled = adminQuestionPage >= pageCount;
    dom.adminPageInfo.textContent = `第 ${adminQuestionPage}/${pageCount} 页 · ${start + 1}-${start + visibleCount} / ${total}`;
    const candidates = [1, adminQuestionPage - 1, adminQuestionPage, adminQuestionPage + 1, pageCount]
        .filter(page => page >= 1 && page <= pageCount);
    const pages = [...new Set(candidates)].sort((a, b) => a - b);
    let previous = 0;
    dom.adminPages.innerHTML = pages.map(page => {
        const gap = previous && page - previous > 1 ? '<span class="pagination-gap">…</span>' : '';
        previous = page;
        return `${gap}<button type="button" class="page-number ${page === adminQuestionPage ? 'active' : ''}" data-admin-page="${page}">${page}</button>`;
    }).join('');
}

function changeAdminQuestionPage(page) {
    if (!Number.isInteger(page) || page === adminQuestionPage) return;
    adminQuestionPage = page;
    renderAdminQuestions();
    dom.adminList.scrollIntoView({behavior: 'smooth', block: 'start'});
}

boot();
