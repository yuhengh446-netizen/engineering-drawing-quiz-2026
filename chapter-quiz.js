/* Chapter quizzes use their own attempts: they do not award practice points. */
(() => {
    'use strict';
    const title = document.getElementById('chapterTitle');
    if (!title) return;

    const entry = document.createElement('button');
    entry.id = 'chapterQuizBtn';
    entry.type = 'button';
    entry.className = 'btn btn-light chapter-quiz-entry';
    entry.textContent = '章节测验';
    title.parentElement.appendChild(entry);

    const dialog = document.createElement('dialog');
    dialog.id = 'chapterQuizDialog';
    dialog.className = 'chapter-quiz-dialog';
    dialog.setAttribute('aria-labelledby', 'chapterQuizTitle');
    dialog.innerHTML = `<div class="quiz-dialog-head"><div><span class="quiz-kicker">检验本章所学</span><h2 id="chapterQuizTitle">章节测验</h2></div><div class="quiz-header-actions"><button id="quizHistory" class="btn btn-light" type="button">测验记录</button><button id="chapterQuizClose" class="btn btn-light" type="button" aria-label="关闭测验窗口">关闭</button></div></div><div id="chapterQuizBody"></div>`;
    document.body.appendChild(dialog);
    const body = dialog.querySelector('#chapterQuizBody');
    let accountId = null;
    let epoch = 0;
    let attempt = null;
    let answers = {};
    let index = 0;
    let dirty = false;
    let saving = false;
    let savePromise = null;
    let submittingQuiz = false;
    let expired = false;
    let serverOffset = 0;
    let saveTimer = null;
    let tickTimer = null;
    let checking = false;
    let errorText = '';

    const byId = id => dialog.querySelector(`#${id}`);
    const typeOf = question => String(question.question_type || 'single').toLowerCase();
    const questionTypes = {single: '单选题', multiple: '多选题', judge: '判断题', fill: '填空题'};
    const escape = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[character]));
    const key = () => attempt ? `chapter-quiz-draft:${accountId}:${attempt.id}` : '';
    const answered = () => Object.values(answers).filter(value => String(value || '').trim()).length;
    const active = () => attempt && attempt.status === 'in_progress';
    const currentAccount = () => user?.id ?? null;
    const formatAnswer = (value, type) => !String(value ?? '').trim() ? '未作答' : type === 'judge' ? ({T: '正确', F: '错误'}[String(value).toUpperCase()] || String(value)) : String(value);
    const timeValue = value => {
        if (!value) return NaN;
        // API timestamps are UTC when an explicit offset is not supplied.
        const text = String(value);
        return Date.parse(/(?:Z|[+-]\d\d:\d\d)$/i.test(text) ? text : text.replace(' ', 'T') + 'Z');
    };

    async function api(path, options = {}) {
        const result = await req(`${API_BASE}/quizzes${path}`, options);
        if (!result.r.ok || !result.d.success) throw new Error(result.d.message || '测验服务暂时不可用，请稍后重试。');
        return result.d;
    }

    function rememberDraft() {
        if (!attempt) return;
        try {
            if (dirty) localStorage.setItem(key(), JSON.stringify(answers));
            else localStorage.removeItem(key());
        } catch { /* Server saving remains available if local storage is full. */ }
    }

    function updateEntry() {
        entry.hidden = Boolean(learningContext) && !active();
        entry.disabled = !user || questionLoading || !curChap;
        entry.textContent = active() ? '继续测验' : '章节测验';
        byId('quizHistory').hidden = Boolean(active());
    }

    function message(text, isError = false) {
        const node = byId('quizSaveStatus');
        if (node) {
            node.textContent = text;
            node.classList.toggle('quiz-error', isError);
        }
    }

    function acceptAttempt(value, restoreDraft = false) {
        attempt = value;
        if (!attempt) return;
        answers = {...(attempt.answers || {})};
        const now = timeValue(attempt.server_now);
        serverOffset = Number.isFinite(now) ? now - Date.now() : 0;
        expired = false;
        dirty = false;
        errorText = '';
        if (restoreDraft && active()) {
            try {
                const pending = JSON.parse(localStorage.getItem(key()) || 'null');
                if (pending && typeof pending === 'object' && !Array.isArray(pending)) {
                    const ids = new Set(attempt.questions.map(question => String(question.id)));
                    for (const [id, answer] of Object.entries(pending)) {
                        if (ids.has(id) && typeof answer === 'string') answers[id] = answer;
                    }
                    dirty = true;
                }
            } catch { /* Ignore an incomplete browser draft. */ }
        }
        index = 0;
        updateEntry();
        clearInterval(tickTimer);
        if (active()) {
            tickTimer = setInterval(tick, 1000);
            if (dirty) scheduleSave();
        } else rememberDraft();
    }

    async function checkCurrent(openAfter = false) {
        if (!user) return;
        if (checking) {
            if (openAfter) body.innerHTML = '<div class="empty-box">正在加载测验…</div>';
            return;
        }
        checking = true;
        const requestEpoch = epoch;
        if (openAfter) body.innerHTML = '<div class="empty-box">正在加载测验…</div>';
        try {
            const data = await api('/current');
            if (requestEpoch !== epoch) return;
            if (data.attempt) acceptAttempt(data.attempt, true);
            else if (active()) {
                const latest = await api(`/${attempt.id}`);
                if (requestEpoch !== epoch) return;
                acceptAttempt(latest.attempt);
            }
            if (openAfter || dialog.open) render();
            tick();
        } catch (error) {
            if (requestEpoch !== epoch) return;
            if (openAfter || dialog.open) {
                body.innerHTML = `<div class="quiz-alert quiz-error" role="alert">${escape(error.message)}</div><button id="quizRetryLoad" class="btn btn-primary" type="button">重新加载</button>`;
                byId('quizRetryLoad').onclick = () => checkCurrent(true);
            }
        } finally {
            if (requestEpoch === epoch) checking = false;
        }
    }

    async function open() {
        syncAccount();
        if (!user || questionLoading || !curChap) return;
        if (!dialog.open) dialog.showModal();
        if (attempt) { render(); tick(); }
        else await checkCurrent(true);
    }

    function render() {
        if (active()) renderQuestion();
        else if (attempt?.status === 'submitted') renderResults();
        else renderSetup();
    }

    function renderSetup() {
        const chapter = chapterInfo(curChap);
        const pool = (qsByChap[curChap] || []).filter(question => questionTypes[typeOf(question)]);
        byId('chapterQuizTitle').textContent = `第${curChap}章 · 章节测验`;
        body.innerHTML = `<div class="quiz-intro"><h3>${escape(chapter?.title || '')}</h3><p>随机抽题，限时作答。交卷后查看得分、参考答案和解析。</p><p class="page-hint">本章可用于测验的客观题共 ${pool.length} 题。测验成绩单独保存，练习积分和章节进度不受影响。</p></div>
            ${pool.length ? `<form id="quizSetupForm"><div class="quiz-setup-grid"><label>抽题数量<input id="quizCount" class="auth-input" type="number" min="1" max="${Math.min(pool.length, 50)}" value="${Math.min(pool.length, 10)}" required></label><label>作答时间（分钟）<input id="quizMinutes" class="auth-input" type="number" min="1" max="120" value="15" required></label></div><div class="quiz-alert">倒计时开始后，关闭窗口或刷新页面仍会继续计时。答案自动保存，到时自动交卷。</div><p id="quizSetupError" class="quiz-error" role="alert"></p><button id="quizStart" class="btn btn-primary" type="submit">开始测验</button></form>` : '<div class="empty-box">本章暂无可测验的客观题。绘图题请在闯关练习中完成。</div>'}`;
        if (pool.length) byId('quizSetupForm').onsubmit = async event => {
            event.preventDefault();
            if (!event.target.reportValidity()) return;
            const chapterId = curChap;
            const count = Number(byId('quizCount').value);
            const duration = Number(byId('quizMinutes').value);
            const requestEpoch = epoch;
            byId('quizStart').disabled = true;
            byId('quizStart').textContent = '正在生成试卷…';
            try {
                const data = await api('', {method: 'POST', body: JSON.stringify({chapter_id: chapterId, count, duration_minutes: duration})});
                if (requestEpoch !== epoch) return;
                acceptAttempt(data.attempt, true);
                render(); tick();
            } catch (error) {
                if (requestEpoch !== epoch || !byId('quizStart')) return;
                byId('quizSetupError').textContent = error.message;
                byId('quizStart').disabled = false;
                byId('quizStart').textContent = '开始测验';
            }
        };
    }

    function renderQuestion() {
        const question = attempt.questions[index];
        if (!question) return;
        const type = typeOf(question);
        byId('chapterQuizTitle').textContent = `第${attempt.chapter_id}章 · 章节测验`;
        body.innerHTML = `<div class="quiz-status-row"><span>${escape(attempt.chapter_title || '')}</span><strong id="quizClock" class="quiz-clock" role="timer">--:--</strong></div><div class="quiz-progress"><span id="quizAnsweredCount">已答 ${answered()} / ${attempt.questions.length} 题</span><span id="quizSaveStatus" role="status">${dirty ? '正在保存…' : '答案已保存'}</span></div><nav class="quiz-number-grid" aria-label="闯关大冒险题目导航">${attempt.questions.map((item, itemIndex) => `<button type="button" class="quiz-number ${itemIndex === index ? 'current' : ''} ${String(answers[item.id] || '').trim() ? 'answered' : ''}" data-quiz-index="${itemIndex}" aria-label="第 ${itemIndex + 1} 题${String(answers[item.id] || '').trim() ? '，已作答' : '，未作答'}" ${itemIndex === index ? 'aria-current="step"' : ''}>${itemIndex + 1}</button>`).join('')}</nav><div class="quiz-question"><span class="quiz-type">${questionTypes[type] || '客观题'} · 第 ${index + 1} 题</span><h3>${escape(question.text)}</h3>${question.image_path ? `<img class="quiz-question-image" src="${escape(question.image_path)}" alt="第 ${index + 1} 题示意图">` : ''}<div id="quizAnswerControls" class="quiz-answer-controls"></div></div><div id="quizSubmitPrompt" class="quiz-submit-prompt" hidden></div><div class="quiz-actions"><button id="quizPrev" class="btn btn-light" type="button" ${index === 0 ? 'disabled' : ''}>上一题</button><button id="quizNext" class="btn btn-light" type="button" ${index === attempt.questions.length - 1 ? 'disabled' : ''}>下一题</button><button id="quizSubmit" class="btn btn-primary" type="button">交卷评分</button></div><p class="page-hint quiz-footer-hint">答案自动保存，可通过上方闯关大冒险题目导航跳转。关闭窗口后可点击“继续测验”返回。</p>`;
        const controls = byId('quizAnswerControls');
        if (type === 'fill') {
            controls.innerHTML = '<label for="quizFillAnswer">填写答案</label><input id="quizFillAnswer" class="auth-input" maxlength="2000" placeholder="请输入答案" autocomplete="off">';
            byId('quizFillAnswer').value = answers[question.id] || '';
            byId('quizFillAnswer').oninput = event => setAnswer(question.id, event.target.value);
        } else {
            const options = type === 'judge' ? [{value: 'T', text: '正确'}, {value: 'F', text: '错误'}] : (question.options || []).map((text, optionIndex) => ({value: String.fromCharCode(65 + optionIndex), text})).filter(option => String(option.text || '').trim());
            controls.innerHTML = `${type === 'multiple' ? '<p class="page-hint">可选择多个答案，全部选对才计为正确。</p>' : ''}${options.map(option => `<button type="button" class="quiz-option" data-quiz-value="${option.value}" aria-pressed="false"><span>${escape(option.value)}</span>${escape(option.text)}</button>`).join('')}`;
            controls.querySelectorAll('[data-quiz-value]').forEach(button => button.onclick = () => {
                const old = answers[question.id] || '';
                const value = button.dataset.quizValue;
                const next = type === 'multiple' ? (old.includes(value) ? old.replace(value, '') : [...old, value].sort().join('')) : value;
                setAnswer(question.id, next);
                updateSelected(question);
                saveAnswers();
            });
            updateSelected(question);
        }
        body.querySelectorAll('[data-quiz-index]').forEach(button => button.onclick = () => { index = Number(button.dataset.quizIndex); renderQuestion(); tick(); });
        byId('quizPrev').onclick = () => { index--; renderQuestion(); tick(); };
        byId('quizNext').onclick = () => { index++; renderQuestion(); tick(); };
        byId('quizSubmit').onclick = () => expired ? submitQuiz(true) : showSubmitPrompt();
        if (errorText) message(errorText, true);
        setBusy(submittingQuiz || expired);
        tick();
    }

    function updateSelected(question) {
        const value = answers[question.id] || '';
        byId('quizAnswerControls').querySelectorAll('[data-quiz-value]').forEach(button => {
            const selected = typeOf(question) === 'multiple' ? value.includes(button.dataset.quizValue) : value === button.dataset.quizValue;
            button.classList.toggle('selected', selected);
            button.setAttribute('aria-pressed', String(selected));
        });
    }

    function setAnswer(questionId, value) {
        if (!active() || expired || submittingQuiz) return;
        answers[questionId] = value;
        dirty = true;
        errorText = '';
        rememberDraft();
        byId('quizAnsweredCount').textContent = `已答 ${answered()} / ${attempt.questions.length} 题`;
        const button = body.querySelector(`[data-quiz-index="${index}"]`);
        button?.classList.toggle('answered', Boolean(value.trim()));
        button?.setAttribute('aria-label', `第 ${index + 1} 题，${value.trim() ? '已作答' : '未作答'}`);
        message('正在保存…');
        scheduleSave();
    }

    function scheduleSave() {
        clearTimeout(saveTimer);
        saveTimer = setTimeout(() => saveAnswers(), 250);
    }

    async function saveAnswers() {
        if (!active() || !dirty || submittingQuiz) return;
        if (saving) return savePromise;
        const requestEpoch = epoch;
        const id = attempt.id;
        const snapshot = JSON.stringify(answers);
        saving = true;
        savePromise = (async () => {
            try {
                const data = await api(`/${id}/answers`, {method: 'PUT', body: JSON.stringify({answers: JSON.parse(snapshot)})});
                if (requestEpoch !== epoch || attempt?.id !== id) return;
                if (data.attempt?.status === 'submitted') {
                    acceptAttempt(data.attempt);
                    if (dialog.open) render();
                    return;
                }
                dirty = snapshot !== JSON.stringify(answers);
                rememberDraft();
                errorText = '';
                message(dirty ? '正在保存…' : '答案已保存');
            } catch (error) {
                if (requestEpoch !== epoch) return;
                errorText = '暂存失败，答案已保留在本机；恢复网络后会重试。';
                message(errorText, true);
            } finally {
                if (requestEpoch === epoch) {
                    saving = false;
                    savePromise = null;
                    if (dirty && active() && !submittingQuiz) saveTimer = setTimeout(() => saveAnswers(), errorText ? 5000 : 100);
                }
            }
        })();
        return savePromise;
    }

    function showSubmitPrompt() {
        const missing = attempt.questions.length - answered();
        const prompt = byId('quizSubmitPrompt');
        prompt.hidden = false;
        prompt.innerHTML = `<p>${missing ? `还有 ${missing} 题未作答，未完成题目按错误计分。` : '已完成全部作答。'}交卷后可查看成绩与解析。</p><button id="quizConfirmSubmit" class="btn btn-primary" type="button">确认交卷</button><button id="quizKeepWorking" class="btn btn-light" type="button">继续检查</button>`;
        byId('quizConfirmSubmit').onclick = () => submitQuiz(false);
        byId('quizKeepWorking').onclick = () => { prompt.hidden = true; };
        byId('quizConfirmSubmit').focus();
    }

    function setBusy(value) {
        body.querySelectorAll('#quizAnswerControls input, #quizAnswerControls button, #quizSubmit, #quizConfirmSubmit').forEach(control => { control.disabled = value; });
        if (byId('quizSubmit')) {
            byId('quizSubmit').disabled = submittingQuiz;
            byId('quizSubmit').textContent = submittingQuiz ? '正在交卷…' : expired ? '重新交卷' : '交卷评分';
        }
    }

    async function submitQuiz(automatic = false) {
        if (!active() || submittingQuiz) return;
        submittingQuiz = true;
        const requestEpoch = epoch;
        const id = attempt.id;
        clearTimeout(saveTimer);
        setBusy(true);
        message(automatic ? '时间已到，正在自动交卷…' : '正在评分，请稍候…');
        try {
            // Finish any earlier autosave before the final, immutable submission.
            if (savePromise) await savePromise;
            if (requestEpoch !== epoch || !active()) return;
            const data = await api(`/${id}/submit`, {method: 'POST', body: JSON.stringify({answers})});
            if (requestEpoch !== epoch) return;
            dirty = false;
            rememberDraft();
            acceptAttempt(data.attempt);
            if (dialog.open) renderResults();
            else note('章节测验已自动交卷，可打开章节测验查看成绩。', 'success', 5000);
        } catch (error) {
            if (requestEpoch !== epoch) return;
            errorText = error.message;
            const prompt = byId('quizSubmitPrompt');
            if (prompt) {
                prompt.hidden = false;
                prompt.innerHTML = `<p class="quiz-error" role="alert">交卷失败：${escape(error.message)} 答案已保留，请重试。</p><button id="quizRetrySubmit" class="btn btn-primary" type="button">重新交卷</button>`;
                byId('quizRetrySubmit').onclick = () => submitQuiz(expired);
            }
            message('交卷未完成，请重试。', true);
        } finally {
            if (requestEpoch === epoch) { submittingQuiz = false; setBusy(expired); }
        }
    }

    function tick() {
        if (!active()) return;
        const deadline = timeValue(attempt.expires_at);
        if (!Number.isFinite(deadline)) return;
        const remaining = Math.max(0, Math.ceil((deadline - Date.now() - serverOffset) / 1000));
        const clock = byId('quizClock');
        if (clock) {
            clock.textContent = `${String(Math.floor(remaining / 60)).padStart(2, '0')}:${String(remaining % 60).padStart(2, '0')}`;
            clock.classList.toggle('urgent', remaining <= 60);
        }
        if (!remaining && !expired) {
            expired = true;
            setBusy(true);
            submitQuiz(true);
        }
    }

    function renderResults() {
        clearInterval(tickTimer);
        byId('chapterQuizTitle').textContent = `第${attempt.chapter_id}章 · 测验结果`;
        const results = attempt.results || [];
        const resultMap = new Map(results.map(result => [String(result.question_id), result]));
        const correctCount = Number(attempt.correct_count ?? results.filter(result => result.is_correct).length);
        const total = attempt.questions.length;
        const grade = Number(attempt.score ?? Math.round(correctCount * 100 / Math.max(total, 1)));
        body.innerHTML = `<div class="quiz-result-summary"><div class="quiz-score">${grade}<small>分</small></div><div><h3>${grade >= 80 ? '掌握得不错，继续保持！' : grade >= 60 ? '已达到及格线，继续巩固薄弱点。' : '对照解析复习，再来一次。'}</h3><p>答对 ${correctCount} / ${total} 题 · 正确率 ${Math.round(correctCount * 100 / Math.max(total, 1))}%</p><p class="page-hint">${escape(attempt.chapter_title || '')} · 每题等权计分 · 结果已保存</p></div></div><div class="quiz-actions"><button id="quizAgain" class="btn btn-primary" type="button">再测一次</button><button id="quizBackToPractice" class="btn btn-light" type="button">返回练习</button></div><h3 class="quiz-review-heading">逐题回顾</h3><div class="quiz-results">${attempt.questions.map((question, questionIndex) => {
            const result = resultMap.get(String(question.id)) || {};
            const type = typeOf(question);
            return `<article class="quiz-result-card ${result.is_correct ? 'correct' : 'incorrect'}"><div class="quiz-result-card-head"><strong>第 ${questionIndex + 1} 题 · ${questionTypes[type] || '客观题'}</strong><span>${result.is_correct ? '回答正确' : '需要复习'}</span></div><h4>${escape(question.text)}</h4>${question.image_path ? `<img class="quiz-question-image" src="${escape(question.image_path)}" alt="第 ${questionIndex + 1} 题示意图">` : ''}${!['judge', 'fill'].includes(type) ? `<div class="quiz-review-options">${(question.options || []).map((option, optionIndex) => String(option || '').trim() ? `<p>${String.fromCharCode(65 + optionIndex)}. ${escape(option)}</p>` : '').join('')}</div>` : ''}<div class="quiz-result-answers"><p>你的答案：<strong>${escape(formatAnswer(result.answer ?? answers[question.id], type))}</strong></p><p>参考答案：<strong>${escape(formatAnswer(result.correct_answer, type))}</strong></p></div><p class="quiz-knowledge">知识点：${escape(result.knowledge_point || '本章知识')}</p><p class="quiz-explanation">${escape(result.explanation || '本题暂未提供解析，可结合章节知识卡复习或向老师提问。')}</p></article>`;
        }).join('')}</div>`;
        byId('quizAgain').textContent = `测验当前第${curChap}章`;
        byId('quizAgain').onclick = () => { attempt = null; answers = {}; index = 0; updateEntry(); renderSetup(); };
        byId('quizBackToPractice').onclick = close;
        updateEntry();
    }

    async function showHistory() {
        if (active()) return;
        const requestEpoch = epoch;
        byId('chapterQuizTitle').textContent = '测验记录';
        body.innerHTML = '<div class="empty-box">正在加载测验记录…</div>';
        try {
            const data = await api('');
            if (requestEpoch !== epoch) return;
            body.innerHTML = `<p class="page-hint">最近 30 次测验，可继续作答或查看成绩与解析。</p><div class="quiz-history-list">${(data.attempts || []).map(item => `<article class="quiz-history-card"><div><h3>第${item.chapter_id}章 · ${escape(item.chapter_title)}</h3><p>${escape(new Date(timeValue(item.started_at)).toLocaleString('zh-CN'))} · ${item.total} 题 · ${item.duration_minutes} 分钟</p></div><div class="quiz-history-result"><strong>${item.status === 'submitted' ? `${Number(item.score)} 分` : '进行中'}</strong><button class="btn btn-light" type="button" data-quiz-history="${item.id}">${item.status === 'submitted' ? '查看解析' : '继续测验'}</button></div></article>`).join('') || '<div class="empty-box">还没有测验记录，完成一次章节测验后会显示在这里。</div>'}</div><div class="quiz-actions"><button id="quizHistoryBack" class="btn btn-primary" type="button">返回测验</button></div>`;
            byId('quizHistoryBack').onclick = render;
            body.querySelectorAll('[data-quiz-history]').forEach(button => button.onclick = async () => {
                button.disabled = true;
                try {
                    const detail = await api(`/${button.dataset.quizHistory}`);
                    if (requestEpoch !== epoch) return;
                    acceptAttempt(detail.attempt, true);
                    render(); tick();
                } catch (error) {
                    if (requestEpoch !== epoch) return;
                    button.disabled = false;
                    note(error.message, 'error');
                }
            });
        } catch (error) {
            if (requestEpoch !== epoch) return;
            body.innerHTML = `<div class="quiz-alert quiz-error" role="alert">${escape(error.message)}</div><button id="quizRetryHistory" class="btn btn-primary" type="button">重新加载记录</button>`;
            byId('quizRetryHistory').onclick = showHistory;
        }
    }

    function close() {
        if (active() && dirty && !submittingQuiz) saveAnswers();
        dialog.close();
    }

    function syncAccount() {
        const next = currentAccount();
        if (next !== accountId) {
            epoch++;
            accountId = next;
            attempt = null; answers = {}; dirty = false; saving = false; savePromise = null;
            submittingQuiz = false; checking = false; errorText = ''; expired = false;
            clearTimeout(saveTimer); clearInterval(tickTimer);
            if (dialog.open) dialog.close();
            if (accountId) checkCurrent();
        }
        updateEntry();
    }

    entry.onclick = open;
    byId('quizHistory').onclick = showHistory;
    byId('chapterQuizClose').onclick = close;
    dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
    document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); else if (dirty) saveAnswers(); });
    window.addEventListener('online', () => { if (expired && active()) submitQuiz(true); else saveAnswers(); });
    window.addEventListener('beforeunload', event => {
        if (active() && (dirty || saving || submittingQuiz)) { rememberDraft(); event.preventDefault(); event.returnValue = ''; }
    });
    new MutationObserver(syncAccount).observe(document.getElementById('mainContent'), {attributes: true, attributeFilter: ['style']});
    new MutationObserver(updateEntry).observe(title, {childList: true, subtree: true, characterData: true});
    syncAccount();
})();
