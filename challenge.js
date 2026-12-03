// Shared chapter questions; student-only detours are persisted by the server.
let challengeState = null;
let remediationBusy = false;
let challengeGeneration = 0;
let challengeAdvanceTimer = null;

function isChapterChallenge() { return user?.role === 'student' && !learningContext && Boolean(challengeState); }
function challengePending() { return isChapterChallenge() ? challengeState.pending : null; }
function challengePassed(questionId = curQ?.id) { return challengeState?.passed_question_ids?.includes(Number(questionId)); }

function resetChallenge() {
    challengeGeneration++;
    clearTimeout(challengeAdvanceTimer);
    challengeState = null; remediationBusy = false;
    if ($('remediationDialog')?.open) $('remediationDialog').close();
}

function bindChallenge() {
    $('challengeResumeBtn').onclick = openRemediation;
    $('remediationDialog').addEventListener('cancel', event => event.preventDefault());
    $('remediationLaterBtn').onclick = () => $('remediationDialog').close();
    $('remediationContinueBtn').onclick = () => {
        $('remediationDialog').close();
        if (!challengePending()) nextQ();
    };
    $('remediationForm').onsubmit = submitRemediation;
}

function applyChallenge(state) {
    if (state) challengeState = state;
}

function canVisitChallengeQuestion(index) {
    if (!isChapterChallenge()) return true;
    if (challengePending()) return currentQuestions()[index]?.id === challengeState.pending.question_id;
    const frontier = currentQuestions().findIndex(q => q.id === challengeState.current_question_id);
    return frontier < 0 || index <= frontier;
}

function updateChallengeControls() {
    const resume = $('challengeResumeBtn');
    const pending = challengePending();
    resume.hidden = !pending || !chapterStarted;
    if (!isChapterChallenge() || !chapterStarted || questionLoading) return;
    const passed = challengePassed();
    if (pending || !passed) dom.next.disabled = true;
    if (pending) dom.prev.disabled = true;
    if (pending || passed) dom.submit.disabled = true;
    if (passed) dom.submit.textContent = '本关已通过';
    $('reviseAnswerBtn').hidden = true;
    dom.opts.querySelectorAll('button, input').forEach(control => {
        if (pending || passed) control.disabled = true;
    });
    const select = $('drawingQuestionSelect');
    [...select.options].forEach((option, index) => { option.disabled = !canVisitChallengeQuestion(index); });
    select.disabled = Boolean(pending) || submitting;
}

function openRemediation() {
    const pending = challengePending();
    if (!pending || !chapterStarted || questionLoading) return;
    const card = pending.card;
    $('remediationTitle').textContent = '同类补练：答对再继续';
    $('remediationStatus').textContent = `主线已暂停 · 第 ${pending.attempts + 1} 次补练`;
    $('remediationKnowledge').textContent = card.knowledge_point;
    $('remediationTip').textContent = card.tip;
    $('remediationQuestion').textContent = card.text;
    $('remediationOptions').innerHTML = card.options.map((text, i) => `<label class="remediation-option"><input type="radio" name="remediationAnswer" value="${String.fromCharCode(65+i)}"><span><b>${String.fromCharCode(65+i)}.</b> ${esc(text)}</span></label>`).join('');
    $('remediationForm').hidden = false;
    $('remediationContinueBtn').hidden = true;
    $('remediationLaterBtn').hidden = false;
    $('remediationFeedback').textContent = '';
    $('remediationFeedback').className = 'remediation-feedback';
    if (!$('remediationDialog').open) $('remediationDialog').showModal();
    $('remediationOptions').querySelector('input')?.focus();
}

async function submitRemediation(event) {
    event.preventDefault();
    const pending = challengePending(), account = user, generation = challengeGeneration;
    if (!pending || remediationBusy) return;
    const answer = $('remediationForm').querySelector('input:checked')?.value;
    if (!answer) { $('remediationFeedback').textContent = '请先选择一个答案'; return; }
    remediationBusy = true;
    $('remediationSubmitBtn').disabled = true;
    $('remediationLaterBtn').disabled = true;
    $('remediationForm').querySelectorAll('input').forEach(node => node.disabled = true);
    try {
        const {r,d} = await req(`${API_BASE}/challenge/remediation`, {method:'POST',body:JSON.stringify({question_id:pending.question_id,token:pending.card.token,answer})});
        if (user !== account || generation !== challengeGeneration) return;
        if (r.status === 401) { showLogin(); return; }
        applyChallenge(d.challenge);
        if (!d.success) {
            if (d.challenge?.pending) openRemediation();
            $('remediationFeedback').textContent = d.message || '提交失败，请重试';
            return;
        }
        if (d.correct) {
            $('remediationStatus').textContent = '补练已通过，主线恢复';
            $('remediationForm').hidden = true;
            $('remediationContinueBtn').hidden = false;
            $('remediationLaterBtn').hidden = true;
            $('remediationFeedback').textContent = '回答正确！这一关已完成，可以继续下一题。';
            $('remediationFeedback').className = 'remediation-feedback correct';
            if (d.chapter_statuses) mergeChapterStatus(d.chapter_statuses);
            submitted = true;
            dom.fb.textContent = '同类补练已通过，可以继续主线闯关';
            dom.fb.className = 'feedback correct'; dom.fb.style.display = 'block';
            $('remediationContinueBtn').focus();
        } else {
            openRemediation();
            $('remediationFeedback').textContent = '这次还没有答对，请结合知识点完成新的同类题。';
            $('remediationFeedback').className = 'remediation-feedback wrong';
        }
    } catch {
        if (user === account && generation === challengeGeneration) $('remediationFeedback').textContent = '网络连接失败，请重试。';
    } finally {
        if (user === account && generation === challengeGeneration) {
            remediationBusy = false;
            $('remediationSubmitBtn').disabled = false;
            $('remediationLaterBtn').disabled = false;
            $('remediationForm').querySelectorAll('input').forEach(node => node.disabled = false);
            updateQuestionNavigation();
        }
    }
}

function handleChallengeResult(data) {
    if (!isChapterChallenge() || !data.challenge) return;
    applyChallenge(data.challenge);
    if (challengePending()) { openRemediation(); return; }
    if (!data.correct) return;
    const key = renderedQuestionKey, account = user, generation = challengeGeneration;
    clearTimeout(challengeAdvanceTimer);
    challengeAdvanceTimer = setTimeout(() => {
        if (user === account && generation === challengeGeneration && key === renderedQuestionKey && !learningContext && $('studyPage').classList.contains('active')) nextQ();
    }, 1200);
}
