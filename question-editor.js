/* Administrator question editing, creation and transactional JSON import. */
(() => {
    const dialog = $('questionEditorDialog');
    const form = $('questionEditorForm');
    let editing = null;
    let saving = false;
    let imageData = null;
    let previewUrl = null;
    let imageLoading = false;
    let imageRequest = 0;
    let formStates = [];
    const fields = {
        chapter: $('questionEditorChapter'), type: $('questionEditorType'), text: $('questionEditorText'),
        difficulty: $('questionEditorDifficulty'), answer: $('questionEditorAnswer'), judge: $('questionEditorJudgeAnswer'),
        knowledge: $('questionEditorKnowledge'), explanation: $('questionEditorExplanation'), image: $('questionEditorImage')
    };
    $('questionEditorOptionFields').innerHTML = ['A', 'B', 'C', 'D', 'E'].map(letter =>
        `<label>${letter}<textarea class="auth-input" data-question-option="${letter}" rows="1" maxlength="5000" aria-label="选项 ${letter}"></textarea></label>`).join('');
    const optionFields = [...form.querySelectorAll('[data-question-option]')];

    function error(message = '') {
        $('questionEditorError').textContent = message;
        $('questionEditorError').hidden = !message;
    }

    function lockForm(locked) {
        if (locked) {
            formStates = [...form.elements].map(element => [element, element.disabled]);
            formStates.forEach(([element]) => element.disabled = true);
        } else {
            formStates.forEach(([element, disabled]) => element.disabled = disabled);
            formStates = [];
        }
    }

    async function refreshPractice(changedChapters) {
        for (const chapter of changedChapters) delete qsByChap[chapter];
        if (curChap && changedChapters.includes(Number(curChap)) && !learningContext) {
            const questionId = curQ?.id;
            await loadQuestions(curChap, questionId);
        }
    }

    function updateType() {
        const type = fields.type.value;
        $('questionEditorOptions').hidden = !['single', 'multiple'].includes(type);
        $('questionEditorAnswerField').hidden = type === 'drawing';
        fields.answer.hidden = type === 'judge';
        fields.judge.hidden = type !== 'judge';
        fields.answer.required = !['judge', 'drawing'].includes(type);
        $('questionEditorImageField').hidden = type === 'drawing';
        $('questionEditorAnswerHint').textContent = {
            single: '填写一个选项字母，例如 A。', multiple: '填写所有正确选项字母，例如 AC。',
            fill: '多个等价答案用 | 分隔，例如 平行|互相平行。', judge: '', drawing: ''
        }[type] || '';
    }

    function openEditor(item = null) {
        if (user?.role !== 'admin' || saving) return;
        editing = item;
        imageData = null;
        imageLoading = false;
        imageRequest++;
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = null;
        form.reset();
        error();
        $('questionEditorTitle').textContent = item ? '编辑题目' : '新增题目';
        $('questionEditorIdentity').textContent = item
            ? `第${item.chapter}章 · ${item.chapter_title} · ${item.question_code || '#' + item.id}${item.question_type === 'drawing' ? ' · 保留题号与算法模板绑定' : ''}`
            : '为章节添加一道新题，保存后即可参与练习。';
        fields.chapter.innerHTML = chapters.map(ch => `<option value="${ch.chapter}">第${ch.chapter}章 ${esc(ch.title)}</option>`).join('');
        fields.chapter.value = item?.chapter || dom.adminChapter.value || chapters[0]?.chapter || '';
        fields.chapter.disabled = Boolean(item);
        fields.type.value = item?.question_type || 'single';
        fields.type.disabled = Boolean(item);
        fields.text.value = item?.text || '';
        fields.difficulty.value = item?.difficulty || 1;
        fields.answer.value = item?.correct_answer || '';
        fields.judge.value = item?.correct_answer === 'F' ? 'F' : 'T';
        fields.knowledge.value = item?.knowledge_point || '';
        fields.explanation.value = item?.explanation || '';
        optionFields.forEach((field, index) => field.value = item?.options?.[index] || '');
        const preview = $('questionEditorImagePreview');
        preview.hidden = !item?.image_path;
        if (item?.image_path) preview.src = item.image_path;
        else preview.removeAttribute('src');
        updateType();
        dialog.showModal();
        fields.text.focus();
    }

    $('adminQuestionList').addEventListener('click', event => {
        const button = event.target.closest('[data-edit-question]');
        if (button) openEditor(adminQuestions.find(item => Number(item.id) === Number(button.dataset.editQuestion)));
    });
    $('newAdminQuestionBtn').addEventListener('click', () => openEditor());
    $('questionEditorClose').addEventListener('click', () => { if (!saving) dialog.close(); });
    dialog.addEventListener('cancel', event => { if (saving) event.preventDefault(); });
    dialog.addEventListener('close', () => { imageRequest++; imageLoading = false; });
    fields.type.addEventListener('change', updateType);
    fields.image.addEventListener('change', async () => {
        const requestId = ++imageRequest;
        error();
        imageData = null;
        const file = fields.image.files[0];
        if (!file) return;
        if (!['image/png', 'image/jpeg'].includes(file.type) || file.size > 6 * 1024 * 1024) {
            error('请选择不超过 6MB 的 PNG 或 JPG 图片。');
            fields.image.value = '';
            return;
        }
        imageLoading = true;
        try {
            const result = await new Promise((resolve, reject) => {
                const reader = new FileReader();
                reader.onload = () => resolve(reader.result);
                reader.onerror = reject;
                reader.readAsDataURL(file);
            });
            if (requestId !== imageRequest) return;
            imageData = result;
            if (previewUrl) URL.revokeObjectURL(previewUrl);
            previewUrl = URL.createObjectURL(file);
            $('questionEditorImagePreview').src = previewUrl;
            $('questionEditorImagePreview').hidden = false;
        } catch { if (requestId === imageRequest) error('图片读取失败，请重新选择。'); }
        finally { if (requestId === imageRequest) imageLoading = false; }
    });

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (saving || !form.reportValidity()) return;
        if (imageLoading) return error('图片正在读取，请稍后保存。');
        error();
        const type = fields.type.value;
        const options = ['single', 'multiple'].includes(type) ? optionFields.map(field => field.value.trim()) : [];
        while (options.length && !options[options.length - 1]) options.pop();
        const payload = {
            text: fields.text.value.trim(), options,
            correct_answer: type === 'judge' ? fields.judge.value : fields.answer.value.trim(),
            difficulty: Number(fields.difficulty.value), knowledge_point: fields.knowledge.value.trim(),
            explanation: fields.explanation.value.trim()
        };
        if (imageData) payload.image_data = imageData;
        if (editing) payload.revision = editing.revision;
        else { payload.chapter_id = Number(fields.chapter.value); payload.question_type = type; }
        saving = true;
        lockForm(true);
        $('questionEditorSave').textContent = '正在保存…';
        const account = user;
        try {
            const {r, d} = await req(`${API_BASE}/admin/questions${editing ? '/' + editing.id : ''}`, {
                method: editing ? 'PUT' : 'POST', body: JSON.stringify(payload)
            });
            if (user !== account) { dialog.close(); return; }
            if (r.status === 401) { dialog.close(); return showLogin(); }
            if (!d.success) return error(d.message || '保存失败，请稍后重试。');
            if (editing) {
                Object.assign(editing, d.question);
                delete qsByChap[editing.chapter];
                for (const key of questionStates.keys()) if (key.endsWith(`:${editing.id}`)) questionStates.delete(key);
                if (renderedQuestionKey?.endsWith(`:${editing.id}`)) renderedQuestionKey = null;
                renderAdminQuestions();
                renderAdminCommandCenter(adminQuestions);
                await refreshPractice([Number(editing.chapter)]);
            } else {
                await loadChapters();
                await loadAdminQuestions();
                await refreshPractice([payload.chapter_id]);
            }
            dialog.close();
            note(d.message, 'success');
        } catch { error('网络连接失败，请稍后重试。'); }
        finally {
            saving = false;
            lockForm(false);
            $('questionEditorSave').textContent = '保存题目';
        }
    });

    $('downloadQuestionTemplateBtn').addEventListener('click', () => {
        const chapter = Number(dom.adminChapter.value || chapters[0]?.chapter || 1);
        const template = {questions: [
            {chapter_id: chapter, question_type: 'single', text: '三视图中，主视图与俯视图应满足什么关系？', options: ['长对正', '高平齐', '宽相等'], correct_answer: 'A', difficulty: 1, knowledge_point: '三视图投影规律', explanation: '主视图和俯视图都反映物体的长度，因此应长对正。'},
            {chapter_id: chapter, question_type: 'judge', text: '主视图和左视图应高平齐。', options: [], correct_answer: 'T', difficulty: 1, knowledge_point: '三视图投影规律', explanation: '主视图和左视图都反映物体的高度。'}
        ]};
        const url = URL.createObjectURL(new Blob([JSON.stringify(template, null, 2)], {type: 'application/json;charset=utf-8'}));
        const link = document.createElement('a');
        link.href = url; link.download = '题库导入模板.json'; link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    $('importAdminQuestionsBtn').addEventListener('click', () => $('questionImportFile').click());
    $('questionImportFile').addEventListener('change', async event => {
        const file = event.target.files[0];
        if (!file) return;
        const status = $('questionImportStatus');
        status.hidden = false;
        status.className = 'question-import-status';
        status.textContent = '正在校验并导入…';
        $('importAdminQuestionsBtn').disabled = true;
        try {
            if (file.size > 8 * 1024 * 1024) throw new Error('JSON 文件不能超过 8MB。');
            let payload;
            try { payload = JSON.parse(await file.text()); }
            catch { throw new Error('无法读取 JSON，请使用下载的模板并检查文件格式。'); }
            const {r, d} = await req(`${API_BASE}/admin/questions/import`, {method: 'POST', body: JSON.stringify(payload)});
            if (r.status === 401) return showLogin();
            if (!d.success) throw new Error([d.message || '导入失败', ...(d.errors || [])].join('\n'));
            status.textContent = `${d.message}。刷新后可在所属章节练习。`;
            await loadChapters();
            await loadAdminQuestions();
            await refreshPractice([...new Set(payload.questions.map(item => Number(item.chapter_id)))]);
        } catch (err) { status.classList.add('error'); status.textContent = err.message || '网络连接失败，请重试。'; }
        finally { $('importAdminQuestionsBtn').disabled = false; event.target.value = ''; }
    });
})();
