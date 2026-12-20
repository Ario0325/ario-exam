/* Ario Exam — exam builder */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var fa = new Intl.NumberFormat('fa-IR');
  var ICONS = Ario.static ? Ario.static('img/icons.svg') : '/static/img/icons.svg';

  var configEl = $('[data-builder-config]');
  var CONFIG = {
    saveUrl: configEl ? configEl.getAttribute('data-save-url') : '',
    publishUrl: configEl ? configEl.getAttribute('data-publish-url') : '',
    publicUrl: configEl ? configEl.getAttribute('data-public-url') : '',
    examId: configEl ? configEl.getAttribute('data-exam-id') : '',
    bankSaveUrl: configEl ? configEl.getAttribute('data-bank-save-url') : '',
    bankPickerUrl: configEl ? configEl.getAttribute('data-bank-picker-url') : '',
    bankImportUrl: configEl ? configEl.getAttribute('data-bank-import-url') : '',
    locked: configEl ? configEl.getAttribute('data-locked') === '1' : false
  };
  var BOOTSTRAP = {};
  try {
    var bootstrapEl = document.getElementById('builder-data');
    BOOTSTRAP = bootstrapEl ? JSON.parse(bootstrapEl.textContent) : {};
  } catch (error) { BOOTSTRAP = {}; }

  var STORAGE_PREFIX = 'ario-builder-draft-v1:';

  function keyFor(examId) {
    return STORAGE_PREFIX + (examId ? 'exam-' + examId : 'new');
  }

  var TYPES = {
    single: { label: 'تک‌گزینه‌ای', icon: 'circle-dot', hint: 'پاسخ درست را با انتخاب دایره‌ی کنار گزینه مشخص کنید؛ تصحیح خودکار انجام می‌شود.' },
    multi: { label: 'چندگزینه‌ای', icon: 'list-checks', hint: 'همه‌ی گزینه‌های درست را علامت بزنید؛ نمره‌ی جزئی هم قابل محاسبه است.' },
    truefalse: { label: 'درست / غلط', icon: 'toggle', hint: 'یکی از دو حالت درست یا غلط را به‌عنوان پاسخ صحیح انتخاب کنید.' },
    fill: { label: 'جای خالی', icon: 'type', hint: 'همه‌ی پاسخ‌های قابل قبول را وارد کنید؛ فاصله‌ها و املای متفاوت نادیده گرفته می‌شوند.' },
    numeric: { label: 'پاسخ عددی', icon: 'hash', hint: 'تلورانس، بازه‌ی پذیرش پاسخ عددی را مشخص می‌کند؛ مثلاً ۰.۰۱ برای دو رقم اعشار.' },
    short: { label: 'پاسخ کوتاه', icon: 'pencil-line', hint: 'پاسخ‌های کوتاه با تطبیق متنی ساده تصحیح می‌شوند؛ چند املای مختلف را وارد کنید.' },
    essay: { label: 'تشریحی', icon: 'align-left', hint: 'سؤال تشریحی به تصحیح دستی نیاز دارد و در کارنامه با وضعیت «در انتظار تصحیح» دیده می‌شود.' },
    matching: { label: 'تطبیق', icon: 'link-2', hint: 'هر مورد سمت راست را به پاسخ متناظر در سمت مقابل وصل کنید؛ حداقل دو جفت لازم است.' },
    ordering: { label: 'مرتب‌سازی', icon: 'list-ordered', hint: 'ترتیب زیر، ترتیب درست است؛ برای شرکت‌کننده به‌هم‌ریخته نمایش داده می‌شود.' },
    upload: { label: 'بارگذاری فایل', icon: 'upload', hint: 'فایل‌های ارسالی باید به‌صورت دستی بررسی شوند؛ فرمت و حجم مجاز را مشخص کنید.' }
  };
  var TYPE_ORDER = ['single', 'multi', 'truefalse', 'fill', 'numeric', 'short', 'essay', 'matching', 'ordering', 'upload'];

  var uidCounter = 0;
  var saveTimer = null;
  var listTimer = null;
  var syncTimer = null;
  var savePromise = null;
  var conflictError = null;

  function uid() {
    uidCounter += 1;
    return 'q-' + Date.now().toString(36) + uidCounter.toString(36);
  }

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
    });
  }

  function icon(name) {
    return '<svg class="icon" aria-hidden="true"><use href="' + ICONS + '#i-' + name + '"></use></svg>';
  }

  function parseNum(value) {
    if (typeof value === 'number') return value;
    var text = String(value == null ? '' : value).trim();
    text = text.replace(/[۰-۹]/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'.indexOf(d); });
    text = text.replace(/[٠-٩]/g, function (d) { return '٠١٢٣٤٥٦٧٨٩'.indexOf(d); });
    text = text.replace(/٫/g, '.').replace(/[,٬]/g, '');
    var num = parseFloat(text);
    return isFinite(num) ? num : NaN;
  }

  function pointsOf(question) {
    var value = parseNum(question.points);
    return isFinite(value) ? value : 0;
  }

  function typeOf(question) {
    return TYPES[question.type] || TYPES.single;
  }

  function totalPoints() {
    return state.questions.reduce(function (sum, question) { return sum + pointsOf(question); }, 0);
  }

  function normalizeQuestion(raw) {
    var source = raw && typeof raw === 'object' ? raw : {};
    var type = TYPE_ORDER.indexOf(source.type) !== -1 ? source.type : 'single';
    var options = Array.isArray(source.options) && source.options.length
      ? source.options.map(function (option) {
        option = option || {};
        return { text: typeof option.text === 'string' ? option.text : '', correct: !!option.correct };
      })
      : [{ text: '', correct: true }, { text: '' }, { text: '' }, { text: '' }];

    if (type === 'single') {
      var picked = false;
      options.forEach(function (option) {
        if (option.correct && picked) option.correct = false;
        if (option.correct) picked = true;
      });
    }

    return {
      id: typeof source.id === 'string' && source.id ? source.id : uid(),
      templateId: Number(source.templateId) > 0 ? Number(source.templateId) : null,
      type: type,
      stem: typeof source.stem === 'string' ? source.stem : '',
      topic: typeof source.topic === 'string' ? source.topic : '',
      explanation: typeof source.explanation === 'string' ? source.explanation : '',
      points: isFinite(parseNum(source.points)) ? parseNum(source.points) : 2,
      options: options,
      answer: typeof source.answer === 'boolean' ? source.answer : true,
      accepts: Array.isArray(source.accepts) && source.accepts.length ? source.accepts.map(function (value) { return String(value); }) : [''],
      value: source.value == null ? '' : String(source.value),
      tolerance: source.tolerance == null ? '0.01' : String(source.tolerance),
      unit: typeof source.unit === 'string' ? source.unit : '',
      pairs: Array.isArray(source.pairs) && source.pairs.length
        ? source.pairs.map(function (pair) {
          pair = pair || {};
          return { left: pair.left == null ? '' : String(pair.left), right: pair.right == null ? '' : String(pair.right) };
        })
        : [{ left: '', right: '' }, { left: '', right: '' }],
      items: Array.isArray(source.items) && source.items.length ? source.items.map(function (item) { return String(item); }) : ['', '', ''],
      guide: typeof source.guide === 'string' ? source.guide : '',
      exts: typeof source.exts === 'string' ? source.exts : 'pdf, jpg, png',
      maxSize: isFinite(parseNum(source.maxSize)) ? parseNum(source.maxSize) : 10
    };
  }

  var SUBJECTS = ['math', 'statistics', 'programming', 'network', 'physics', 'chemistry', 'english', 'other'];

  function normalizeSettings(raw) {
    raw = raw && typeof raw === 'object' ? raw : {};
    var level = ['intro', 'intermediate', 'advanced'].indexOf(raw.level) !== -1 ? raw.level : 'intermediate';
    var attempts = ['1', '2', '3', '0'].indexOf(String(raw.attempts)) !== -1 ? String(raw.attempts) : '1';
    var duration = parseNum(raw.duration);
    var passScore = parseNum(raw.passScore);
    var penalty = parseNum(raw.wrongPenalty);
    return {
      subject: SUBJECTS.indexOf(raw.subject) !== -1 ? raw.subject : 'math',
      level: level,
      duration: isFinite(duration) ? Math.min(300, Math.max(5, duration)) : 45,
      attempts: attempts,
      shuffle: !!raw.shuffle,
      shuffleOptions: !!raw.shuffleOptions,
      showAnswers: raw.showAnswers !== false,
      requireAll: !!raw.requireAll,
      passScore: isFinite(passScore) ? Math.min(20, Math.max(0, passScore)) : 10,
      wrongPenalty: isFinite(penalty) ? Math.min(100, Math.max(0, Math.round(penalty))) : 0,
      isPrivate: !!raw.isPrivate,
      accessCode: typeof raw.accessCode === 'string' ? raw.accessCode.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12) : '',
      integrity: !!raw.integrity,
      description: typeof raw.description === 'string' ? raw.description : '',
      startsAt: typeof raw.startsAt === 'string' ? raw.startsAt.trim() : '',
      endsAt: typeof raw.endsAt === 'string' ? raw.endsAt.trim() : ''
    };
  }

  function createSeed() {
    var question = normalizeQuestion({ id: uid(), type: 'single', stem: '', topic: '', points: 5 });
    return {
      version: 1,
      examId: CONFIG.examId || null,
      revision: 0,
      draftId: typeof BOOTSTRAP.draft_id === 'string' ? BOOTSTRAP.draft_id : null,
      title: typeof BOOTSTRAP.title === 'string' ? BOOTSTRAP.title : '',
      published: !!BOOTSTRAP.published,
      settings: normalizeSettings(BOOTSTRAP.settings),
      activeId: question.id,
      questions: [question]
    };
  }

  function fromServer(raw) {
    if (!raw || typeof raw !== 'object' || !raw.exam_id) return null;
    var questions = Array.isArray(raw.questions) && raw.questions.length
      ? raw.questions.map(normalizeQuestion)
      : [normalizeQuestion({ type: 'single', stem: '', points: 5 })];
    return {
      version: 1,
      examId: raw.exam_id,
      revision: raw.revision,
      draftId: typeof raw.draft_id === 'string' ? raw.draft_id : null,
      title: typeof raw.title === 'string' ? raw.title : '',
      published: !!raw.published,
      settings: normalizeSettings(raw.settings),
      activeId: '',
      questions: questions
    };
  }

  function loadDraft() {
    try {
      var raw = localStorage.getItem(keyFor(CONFIG.examId));
      if (!raw && CONFIG.examId) raw = localStorage.getItem(STORAGE_PREFIX + CONFIG.examId);
      if (!raw) return null;
      var data = JSON.parse(raw);
      if (!data || data.version !== 1 || !Array.isArray(data.questions) || !data.questions.length) return null;
      if (CONFIG.examId && String(data.examId || '') !== String(CONFIG.examId)) return null;
      // A draft that already lives on the server belongs to the exams list, not a blank builder.
      if (!CONFIG.examId && data.examId) return null;
      return {
        version: 1,
        examId: data.examId || CONFIG.examId || null,
        revision: data.revision,
        draftId: typeof data.draftId === 'string' ? data.draftId :
          (typeof BOOTSTRAP.draft_id === 'string' ? BOOTSTRAP.draft_id : null),
        title: typeof data.title === 'string' ? data.title : '',
        published: !!data.published,
        settings: normalizeSettings(data.settings),
        activeId: typeof data.activeId === 'string' ? data.activeId : '',
        questions: data.questions.map(normalizeQuestion)
      };
    } catch (error) {
      return null;
    }
  }

  var state = fromServer(BOOTSTRAP) || loadDraft() || createSeed();
  var activeId = state.questions.some(function (question) { return question.id === state.activeId; })
    ? state.activeId
    : state.questions[0].id;

  var titleInput = $('[data-exam-title]');
  var listEl = $('[data-question-list]');
  var countEl = $('[data-question-count]');
  var totalEl = $('[data-total-points]');
  var typePicker = $('[data-type-picker]');
  var newTypePicker = $('[data-new-type-picker]');
  var stemInput = $('[data-stem]');
  var topicInput = $('[data-topic]');
  var explanationInput = $('[data-explanation]');
  var pointsInput = $('[data-points]');
  var answerEl = $('[data-answer-editor]');
  var hintEl = $('[data-editor-hint]');
  var typeLabelEl = $('[data-type-label]');
  var editorIndexEl = $('[data-editor-index]');
  var editorCountEl = $('[data-editor-count]');
  var saveStateEl = $('[data-save-state]');
  var saveLabelEl = $('[data-save-label]');
  var saveIconEl = $('[data-save-icon]');
  var reloadLatestEl = $('[data-reload-latest]');
  var publishStatusEl = $('[data-publish-status]');
  var publishLabelEl = $('[data-publish-label]');
  var shareNoteWrap = $('[data-share-note-wrap]');
  var shareNoteEl = $('[data-share-note]');
  var shareIconEl = $('[data-share-icon]');
  var previewBody = $('[data-preview-body]');
  var previewSubEl = $('[data-preview-sub]');
  var previewMode = 'student';
  var publishConfirm = $('[data-confirm-publish]');
  var publishErrors = $('[data-publish-errors]');
  var publishErrorList = $('[data-publish-error-list]');
  var summaryQuestions = $('[data-summary-questions]');
  var summaryTypes = $('[data-summary-types]');
  var summaryPoints = $('[data-summary-points]');
  var deleteLabel = $('[data-delete-label]');
  var moveUpBtn = $('[data-move-up]');
  var moveDownBtn = $('[data-move-down]');
  var deleteBtn = $('[data-delete-question]');
  var prevBtn = $('[data-prev-question]');
  var nextBtn = $('[data-next-question]');
  var canvasCol = $('#builderCanvas');
  var bankSaveBtn = $('[data-bank-save]');
  var bankSaveLabel = $('[data-bank-save-label]');
  var bankResultsEl = $('[data-bank-results]');
  var bankSearchEl = $('[data-bank-search]');
  var bankTypeEl = $('[data-bank-type]');
  var bankCountEl = $('[data-bank-count]');
  var bankEmptyEl = $('[data-bank-empty]');
  var bankMoreBtn = $('[data-bank-more]');
  var bankAddBtn = $('[data-bank-add]');
  var bankSelectedEl = $('[data-bank-selected]');
  var picker = { page: 1, query: '', type: '', items: [], selected: {}, hasNext: false, loading: false };
  var pickerTimer = null;

  function activeIndex() {
    for (var i = 0; i < state.questions.length; i++) {
      if (state.questions[i].id === activeId) return i;
    }
    return 0;
  }

  function activeQuestion() {
    return state.questions[activeIndex()] || state.questions[0];
  }

  function typeChips(attribute) {
    return TYPE_ORDER.map(function (type) {
      return '<button class="type-chip" type="button" ' + attribute + '="' + type + '"' + (attribute === 'data-type' ? ' aria-pressed="false"' : '') + '>' +
        icon(TYPES[type].icon) + '<span>' + TYPES[type].label + '</span></button>';
    }).join('');
  }

  function renderTypePickers() {
    typePicker.innerHTML = typeChips('data-type');
    newTypePicker.innerHTML = typeChips('data-new-type');
  }

  function validate(question) {
    if (!String(question.stem || '').trim()) return 'متن سؤال خالی است.';
    if (!(pointsOf(question) > 0)) return 'امتیاز سؤال باید بیشتر از صفر باشد.';

    var options = question.options || [];
    if (question.type === 'single' || question.type === 'multi') {
      var filled = options.filter(function (option) { return String(option.text || '').trim(); });
      if (filled.length < 2) return 'حداقل دو گزینه لازم است.';
      if (!options.some(function (option) { return option.correct && String(option.text || '').trim(); })) {
        return 'پاسخ درست مشخص نشده است.';
      }
    }
    if (question.type === 'fill' || question.type === 'short') {
      if (!(question.accepts || []).some(function (value) { return String(value || '').trim(); })) {
        return 'حداقل یک پاسخ قابل قبول وارد کنید.';
      }
    }
    if (question.type === 'numeric' && !isFinite(parseNum(question.value))) {
      return 'پاسخ عددی معتبر وارد نشده است.';
    }
    if (question.type === 'matching') {
      var pairs = (question.pairs || []).filter(function (pair) {
        return String(pair.left || '').trim() && String(pair.right || '').trim();
      });
      if (pairs.length < 2) return 'حداقل دو جفت کامل لازم است.';
    }
    if (question.type === 'ordering') {
      var items = (question.items || []).filter(function (item) { return String(item || '').trim(); });
      if (items.length < 2) return 'حداقل دو مورد برای مرتب‌سازی لازم است.';
    }
    return '';
  }

  function renderList() {
    var listScroll = listEl.scrollLeft;
    listEl.innerHTML = '';

    state.questions.forEach(function (question, index) {
      var issue = validate(question);
      var item = document.createElement('button');
      item.type = 'button';
      item.className = 'builder-qitem' + (question.id === activeId ? ' is-active' : '');
      item.setAttribute('data-question-id', question.id);
      item.setAttribute('aria-current', question.id === activeId ? 'true' : 'false');

      var num = document.createElement('span');
      num.className = 'builder-qnum';
      num.textContent = fa.format(index + 1);

      var body = document.createElement('span');
      body.className = 'builder-qitem__body';
      var text = document.createElement('span');
      text.className = 'builder-qitem__text';
      text.textContent = String(question.stem || '').trim() || 'سؤال بدون متن';
      var meta = document.createElement('span');
      meta.className = 'builder-qitem__meta';
      meta.innerHTML = icon(typeOf(question).icon) + '<span>' + typeOf(question).label + '</span><span aria-hidden="true">·</span><span>' + fa.format(pointsOf(question)) + ' امتیاز</span>';
      body.appendChild(text);
      body.appendChild(meta);

      var mark = document.createElement('span');
      mark.className = 'builder-qitem__state' + (issue ? ' is-warn' : '');
      mark.title = issue || 'سؤال کامل است';
      mark.innerHTML = icon(issue ? 'alert-circle' : 'check-circle');

      item.appendChild(num);
      item.appendChild(body);
      item.appendChild(mark);
      listEl.appendChild(item);
    });

    countEl.textContent = fa.format(state.questions.length) + ' سؤال';
    listEl.scrollLeft = listScroll;
  }

  function renderSummary() {
    var types = {};
    state.questions.forEach(function (question) { types[question.type] = true; });
    var total = totalPoints();

    countEl.textContent = fa.format(state.questions.length) + ' سؤال';
    totalEl.textContent = fa.format(total) + ' امتیاز';
    summaryQuestions.textContent = fa.format(state.questions.length) + ' سؤال';
    summaryTypes.textContent = fa.format(Object.keys(types).length) + ' نوع';
    summaryPoints.textContent = fa.format(total) + ' امتیاز';
  }

  function absoluteUrl(path) {
    if (!path) return '';
    try { return new URL(path, window.location.origin).href; } catch (error) { return path; }
  }

  function renderShare() {
    var url = state.published ? absoluteUrl(CONFIG.publicUrl) : '';
    var shareUrlEl = $('[data-share-url]');
    var shareCopyBtn = shareUrlEl ? shareUrlEl.parentNode.querySelector('[data-copy]') : null;
    var publishedUrlEl = $('[data-published-url]');
    var publishedLinkEl = $('[data-published-link]');
    var publishedCopyBtn = publishedUrlEl ? publishedUrlEl.parentNode.querySelector('[data-copy]') : null;

    if (state.published && url) {
      shareNoteWrap.classList.add('is-live');
      shareNoteEl.textContent = 'لینک فعال است؛ می‌توانید آن را برای دانشجویان بفرستید.';
      shareIconEl.setAttribute('href', ICONS + '#i-check-circle');
      if (shareUrlEl) shareUrlEl.textContent = url;
      if (shareCopyBtn) shareCopyBtn.setAttribute('data-copy', url);
      if (publishedUrlEl) publishedUrlEl.textContent = url;
      if (publishedCopyBtn) publishedCopyBtn.setAttribute('data-copy', url);
      if (publishedLinkEl) publishedLinkEl.setAttribute('href', url);
    } else {
      shareNoteWrap.classList.remove('is-live');
      shareNoteEl.textContent = 'لینک فقط بعد از انتشار فعال می‌شود.';
      shareIconEl.setAttribute('href', ICONS + '#i-lock');
      if (shareUrlEl) shareUrlEl.textContent = 'پس از انتشار فعال می‌شود';
      if (shareCopyBtn) shareCopyBtn.removeAttribute('data-copy');
    }
  }

  function updatePublishStatus() {
    publishStatusEl.classList.toggle('is-live', state.published);
    publishLabelEl.textContent = state.published ? 'منتشر شده' : 'پیش‌نویس';
  }

  function setSaveState(mode, incomplete) {
    saveStateEl.classList.toggle('is-saving', mode === 'saving');
    saveStateEl.classList.toggle('is-error', mode === 'error' || mode === 'conflict');
    if (reloadLatestEl) reloadLatestEl.hidden = mode !== 'conflict';
    var partial = mode === 'saved' && Number(incomplete) > 0;
    saveLabelEl.textContent = mode === 'saving'
      ? 'در حال ذخیره…'
      : (mode === 'conflict' ? 'تعارض نسخه‌ها؛ ذخیره متوقف شد'
        : (mode === 'error' ? 'ذخیره نشد؛ برای تلاش دوباره Ctrl+S بزنید'
          : (partial ? 'همه‌چیز ذخیره شد، به‌جز ' + fa.format(Number(incomplete)) + ' سؤال ناقص' : 'همه‌چیز ذخیره شد')));
    saveIconEl.setAttribute('href', ICONS + '#i-' + (mode === 'saving'
      ? 'refresh'
      : (mode === 'error' || mode === 'conflict' || partial ? 'alert-circle' : 'check-circle')));
  }

  function persistLocal() {
    state.activeId = activeId;
    try {
      localStorage.setItem(keyFor(state.examId), JSON.stringify(state));
      if (state.examId) localStorage.removeItem(keyFor(null));
    } catch (error) {}
  }

  function persist(options) {
    persistLocal();
    if (options && options.localOnly) {
      setSaveState('saved');
      return;
    }
    setSaveState('saving');
    window.clearTimeout(syncTimer);
    syncTimer = window.setTimeout(syncServer, 700);
  }

  function serverPayload() {
    return {
      exam_id: state.examId || null,
      revision: state.revision,
      draft_id: state.examId ? null : (state.draftId || null),
      title: state.title,
      settings: state.settings,
      questions: state.questions
    };
  }

  function pushDraft() {
    if (!CONFIG.saveUrl || !Ario.api) return Promise.reject(new Error('اتصال ذخیره‌سازی در دسترس نیست.'));
    if (conflictError) return Promise.reject(conflictError);
    if (savePromise) return savePromise;

    function sendLatest() {
      window.clearTimeout(saveTimer);
      window.clearTimeout(syncTimer);
      var snapshot = JSON.parse(JSON.stringify(serverPayload()));
      var content = JSON.stringify([snapshot.title, snapshot.settings, snapshot.questions]);
      return Ario.api(CONFIG.saveUrl, { method: 'POST', body: snapshot })
        .then(function (data) {
          if (!data || !data.ok) throw new Error((data && data.error) || 'ذخیره‌ی پیش‌نویس انجام نشد.');
          var isNew = !state.examId;
          state.examId = data.exam_id || state.examId;
          state.revision = data.revision;
          persistLocal();
          CONFIG.examId = state.examId || CONFIG.examId;
          if (data.publish_url) CONFIG.publishUrl = data.publish_url;
          if (data.public_url) {
            CONFIG.publicUrl = data.public_url;
            state.published = true;
          }
          if (isNew && data.edit_url) {
            try { window.history.replaceState({}, '', data.edit_url); } catch (error) {}
          }
          renderShare();
          updatePublishStatus();
          if (content !== JSON.stringify([state.title, state.settings, state.questions])) {
            return sendLatest();
          }
          return data;
        });
    }

    savePromise = sendLatest()
      .catch(function (error) {
        var retried = error && error.status === 409 && error.data && error.data.edit_url && !state.examId;
        if (retried) {
          // The first save reached the server but its response was lost; adopt that copy.
          state.examId = error.data.exam_id;
          state.revision = error.data.revision;
          CONFIG.examId = state.examId;
          persistLocal();
          try { window.history.replaceState({}, '', error.data.edit_url); } catch (caught) {}
          renderShare();
          updatePublishStatus();
          return sendLatest();
        }
        if (error.status === 409) conflictError = error;
        persistLocal();
        throw error;
      })
      .finally(function () { savePromise = null; });
    return savePromise;
  }

  function syncServer() {
    setSaveState('saving');
    return pushDraft()
      .then(function (data) { setSaveState('saved', data && data.incomplete); })
      .catch(function (error) {
        setSaveState(error.status === 409 ? 'conflict' : 'error');
        if (Ario.toast) {
          Ario.toast({
            type: 'error',
            title: 'ذخیره نشد',
            text: error && error.message ? error.message : 'اتصال به سرور برقرار نشد.'
          });
        }
      });
  }

  function markDirty() {
    if (conflictError) {
      persistLocal();
      setSaveState('conflict');
    } else {
      setSaveState('saving');
      window.clearTimeout(saveTimer);
      saveTimer = window.setTimeout(persist, 650);
    }
    window.clearTimeout(listTimer);
    listTimer = window.setTimeout(function () {
      renderList();
      renderSummary();
    }, 320);
  }

  function renderChoice(question) {
    var multi = question.type === 'multi';
    return '<div class="answer-editor" role="group" aria-label="گزینه‌ها و پاسخ درست">' +
      '<div class="answer-editor__head"><span>' + icon('check-circle') + 'گزینه‌ها و پاسخ درست</span><small>' + fa.format(question.options.length) + ' گزینه</small></div>' +
      question.options.map(function (option, index) {
        return '<div class="answer-opt' + (multi ? ' answer-opt--multi' : '') + '">' +
          '<button class="answer-opt__pick' + (option.correct ? ' is-on' : '') + '" type="button" data-option-pick="' + index + '" aria-pressed="' + (option.correct ? 'true' : 'false') + '" aria-label="گزینه‌ی ' + fa.format(index + 1) + (multi ? ' را به‌عنوان پاسخ درست تغییر بده' : ' را پاسخ درست کن') + '">' + icon('check') + '</button>' +
          '<input class="input" type="text" data-option-text="' + index + '" value="' + esc(option.text) + '" placeholder="متن گزینه‌ی ' + fa.format(index + 1) + '" aria-label="متن گزینه‌ی ' + fa.format(index + 1) + '">' +
          '<button class="icon-btn" type="button" data-option-remove="' + index + '" aria-label="حذف گزینه‌ی ' + fa.format(index + 1) + '"' + (question.options.length <= 2 ? ' disabled' : '') + '>' + icon('trash') + '</button>' +
          '</div>';
      }).join('') +
      '<div class="answer-editor__foot"><button class="add-opt" type="button" data-option-add>' + icon('plus') + 'افزودن گزینه</button><small>' + (multi ? 'همه‌ی گزینه‌های درست را علامت بزنید.' : 'فقط یک گزینه درست است.') + '</small></div>' +
      '</div>';
  }

  function renderAccepts(question, label, hint) {
    var accepts = question.accepts && question.accepts.length ? question.accepts : [''];
    return '<div class="answer-editor" role="group" aria-label="پاسخ‌های پذیرفته‌شده">' +
      '<div class="answer-editor__head"><span>' + icon('check-circle') + label + '</span><small>' + fa.format(accepts.length) + ' پاسخ</small></div>' +
      accepts.map(function (value, index) {
        return '<div class="answer-opt">' +
          '<span class="builder-qnum" aria-hidden="true">' + fa.format(index + 1) + '</span>' +
          '<input class="input" type="text" data-accept-text="' + index + '" value="' + esc(value) + '" placeholder="پاسخ جایگزین ' + fa.format(index + 1) + '" aria-label="پاسخ پذیرفته‌شده‌ی ' + fa.format(index + 1) + '">' +
          '<button class="icon-btn" type="button" data-accept-remove="' + index + '" aria-label="حذف پاسخ ' + fa.format(index + 1) + '"' + (accepts.length <= 1 ? ' disabled' : '') + '>' + icon('trash') + '</button>' +
          '</div>';
      }).join('') +
      '<div class="answer-editor__foot"><button class="add-opt" type="button" data-accept-add>' + icon('plus') + 'افزودن پاسخ جایگزین</button><small>' + hint + '</small></div>' +
      '</div>';
  }

  function renderAnswerArea(question) {
    if (question.type === 'single' || question.type === 'multi') return renderChoice(question);

    if (question.type === 'truefalse') {
      return '<div class="answer-editor" role="group" aria-label="پاسخ درست">' +
        '<div class="answer-editor__head"><span>' + icon('check-circle') + 'پاسخ درست</span><small>یکی را انتخاب کنید</small></div>' +
        '<div class="tf-grid">' +
        '<button class="tf-btn tf-btn--true' + (question.answer !== false ? ' is-on' : '') + '" type="button" data-tf-answer="true" aria-pressed="' + (question.answer !== false ? 'true' : 'false') + '">' + icon('check-circle') + 'درست</button>' +
        '<button class="tf-btn' + (question.answer === false ? ' is-on' : '') + '" type="button" data-tf-answer="false" aria-pressed="' + (question.answer === false ? 'true' : 'false') + '">' + icon('x-circle') + 'غلط</button>' +
        '</div></div>';
    }

    if (question.type === 'fill') {
      return renderAccepts(question, 'پاسخ‌های جای خالی', 'چند املای مختلف را وارد کنید؛ فاصله‌ها نادیده گرفته می‌شوند.');
    }

    if (question.type === 'short') {
      return renderAccepts(question, 'پاسخ‌های کوتاه پذیرفته‌شده', 'پاسخ‌های چندکلمه‌ای هم مجازند.');
    }

    if (question.type === 'numeric') {
      return '<div class="answer-editor">' +
        '<div class="answer-editor__head"><span>' + icon('hash') + 'پاسخ عددی</span><small>تصحیح خودکار با تلورانس</small></div>' +
        '<div class="editor-row">' +
        '<div class="editor-field"><label class="editor-field__label" for="qNumeric">پاسخ درست</label><input class="input" id="qNumeric" type="text" inputmode="decimal" data-numeric-value value="' + esc(question.value) + '" placeholder="مثلاً ۲۵"></div>' +
        '<div class="editor-field"><label class="editor-field__label" for="qTolerance">تلورانس</label><input class="input" id="qTolerance" type="text" inputmode="decimal" data-numeric-tolerance value="' + esc(question.tolerance) + '" placeholder="۰.۰۱"></div>' +
        '</div>' +
        '<div class="editor-field"><label class="editor-field__label" for="qUnit">واحد <small>اختیاری</small></label><input class="input" id="qUnit" type="text" data-numeric-unit value="' + esc(question.unit) + '" placeholder="مثلاً متر مربع"></div>' +
        '<div class="editor-hint">' + icon('info') + '<span>پاسخ‌هایی که در بازه‌ی ± تلورانس باشند درست حساب می‌شوند.</span></div>' +
        '</div>';
    }

    if (question.type === 'matching') {
      return '<div class="answer-editor" role="group" aria-label="جفت‌های تطبیق">' +
        '<div class="answer-editor__head"><span>' + icon('link-2') + 'جفت‌های درست</span><small>' + fa.format(question.pairs.length) + ' جفت</small></div>' +
        question.pairs.map(function (pair, index) {
          return '<div class="pair-edit">' +
            '<input class="input" type="text" data-pair-left="' + index + '" value="' + esc(pair.left) + '" placeholder="مورد سمت راست" aria-label="مورد سمت راست جفت ' + fa.format(index + 1) + '">' +
            '<input class="input" type="text" data-pair-right="' + index + '" value="' + esc(pair.right) + '" placeholder="پاسخ متناظر" aria-label="پاسخ متناظر جفت ' + fa.format(index + 1) + '">' +
            '<button class="icon-btn" type="button" data-pair-remove="' + index + '" aria-label="حذف جفت ' + fa.format(index + 1) + '"' + (question.pairs.length <= 2 ? ' disabled' : '') + '>' + icon('trash') + '</button>' +
            '</div>';
        }).join('') +
        '<div class="answer-editor__foot"><button class="add-opt" type="button" data-pair-add>' + icon('plus') + 'افزودن جفت</button><small>هر دو طرف هر جفت را کامل کنید.</small></div>' +
        '</div>';
    }

    if (question.type === 'ordering') {
      return '<div class="answer-editor" role="group" aria-label="ترتیب درست">' +
        '<div class="answer-editor__head"><span>' + icon('list-ordered') + 'ترتیب درست</span><small>' + fa.format(question.items.length) + ' مورد</small></div>' +
        question.items.map(function (item, index) {
          return '<div class="order-row">' +
            '<span class="order-row__handle" aria-hidden="true">' + icon('grip') + '</span>' +
            '<span class="order-row__num">' + fa.format(index + 1) + '</span>' +
            '<input class="order-row__input" type="text" data-item-text="' + index + '" value="' + esc(item) + '" aria-label="مورد ' + fa.format(index + 1) + '">' +
            '<div class="order-row__actions">' +
            '<button type="button" data-item-up="' + index + '" aria-label="انتقال مورد ' + fa.format(index + 1) + ' به بالا"' + (index === 0 ? ' disabled' : '') + '>' + icon('arrow-up') + '</button>' +
            '<button type="button" data-item-down="' + index + '" aria-label="انتقال مورد ' + fa.format(index + 1) + ' به پایین"' + (index === question.items.length - 1 ? ' disabled' : '') + '>' + icon('arrow-down') + '</button>' +
            '<button type="button" data-item-remove="' + index + '" aria-label="حذف مورد ' + fa.format(index + 1) + '"' + (question.items.length <= 2 ? ' disabled' : '') + '>' + icon('trash') + '</button>' +
            '</div></div>';
        }).join('') +
        '<div class="answer-editor__foot"><button class="add-opt" type="button" data-item-add>' + icon('plus') + 'افزودن مورد</button><small>موارد را در ترتیب صحیح بچینید.</small></div>' +
        '</div>';
    }

    if (question.type === 'essay') {
      return '<div class="answer-editor">' +
        '<div class="answer-editor__head"><span>' + icon('align-left') + 'راهنمای تصحیح</span><small>اختیاری</small></div>' +
        '<div class="editor-field"><label class="editor-field__label" for="qGuide">معیارها یا پاسخ نمونه</label><textarea class="textarea textarea--sm" id="qGuide" data-essay-guide placeholder="مثلاً: ذکر قاعده‌ی ضرب، ساده‌سازی نهایی و نتیجه‌گیری…">' + esc(question.guide) + '</textarea></div>' +
        '<div class="editor-hint">' + icon('info') + '<span>پاسخ تشریحی به‌صورت دستی تصحیح می‌شود؛ این سؤال در کارنامه وضعیت «در انتظار تصحیح» می‌گیرد.</span></div>' +
        '</div>';
    }

    return '<div class="answer-editor">' +
      '<div class="answer-editor__head"><span>' + icon('upload') + 'تنظیمات بارگذاری</span><small>تصحیح دستی</small></div>' +
      '<div class="editor-row">' +
      '<div class="editor-field"><label class="editor-field__label" for="qExts">فرمت‌های مجاز</label><input class="input" id="qExts" type="text" data-upload-exts value="' + esc(question.exts) + '" placeholder="pdf, jpg, png"></div>' +
      '<div class="editor-field"><label class="editor-field__label" for="qMaxSize">حداکثر حجم (MB)</label><input class="input" id="qMaxSize" type="number" min="1" max="50" data-upload-size value="' + esc(question.maxSize) + '"></div>' +
      '</div>' +
      '<div class="editor-hint">' + icon('info') + '<span>شرکت‌کننده یک فایل بارگذاری می‌کند؛ بررسی و نمره‌دهی این سؤال دستی انجام می‌شود.</span></div>' +
      '</div>';
  }

  function renderEditor() {
    var question = activeQuestion();
    if (!question) return;
    if (question.id !== activeId) activeId = question.id;

    stemInput.value = question.stem;
    topicInput.value = question.topic;
    explanationInput.value = question.explanation;
    pointsInput.value = String(question.points);
    typeLabelEl.textContent = typeOf(question).label;
    hintEl.textContent = typeOf(question).hint;
    editorIndexEl.textContent = fa.format(activeIndex() + 1);
    editorCountEl.textContent = fa.format(state.questions.length);

    $$('[data-type]', typePicker).forEach(function (btn) {
      var active = btn.getAttribute('data-type') === question.type;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    answerEl.innerHTML = renderAnswerArea(question);

    if (bankSaveLabel) {
      bankSaveLabel.textContent = question.templateId ? 'به‌روزرسانی الگو' : 'ذخیره در بانک';
    }

    moveUpBtn.disabled = activeIndex() === 0;
    moveDownBtn.disabled = activeIndex() === state.questions.length - 1;
    deleteBtn.disabled = state.questions.length <= 1;
    prevBtn.disabled = activeIndex() === 0;
    nextBtn.disabled = activeIndex() === state.questions.length - 1;

    renderSummary();
  }

  function renderAll() {
    renderList();
    renderEditor();
  }

  function focusAnswer(selector) {
    window.setTimeout(function () {
      var field = $(selector, answerEl);
      if (field) field.focus();
    }, 40);
  }

  function scrollToCanvas() {
    if (!window.matchMedia('(max-width: 900px)').matches) return;
    var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    canvasCol.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
  }

  function selectQuestion(id, options) {
    options = options || {};
    if (!state.questions.some(function (question) { return question.id === id; })) return;
    activeId = id;
    state.activeId = id;
    renderList();
    renderEditor();
    canvasCol.scrollTop = 0;
    persist();
    if (options.mobileScroll) scrollToCanvas();
    if (options.focusStem) window.setTimeout(function () { stemInput.focus(); }, 80);
  }

  function addQuestion(type) {
    var question = normalizeQuestion({ id: uid(), type: type, stem: '', topic: '', points: 2 });
    if (type === 'ordering') question.items = ['', '', ''];
    if (type === 'matching') question.pairs = [{ left: '', right: '' }, { left: '', right: '' }];
    if (type === 'truefalse') question.answer = true;
    if (type === 'numeric') question.tolerance = '0.01';

    state.questions.push(question);
    activeId = question.id;
    Ario.closeModal($('#typePickerModal'));
    renderAll();
    persist();
    if (Ario.toast) {
      Ario.toast({ type: 'success', title: 'سؤال اضافه شد', text: 'نوع «' + typeOf(question).label + '» انتخاب شد؛ متن سؤال را بنویسید.' });
    }
    if (window.matchMedia('(min-width: 721px)').matches) {
      window.setTimeout(function () { stemInput.focus(); }, 140);
    } else {
      scrollToCanvas();
    }
  }

  function changeType(type) {
    var question = activeQuestion();
    if (!question || !TYPES[type] || question.type === type) return;
    question.type = type;
    if (type === 'single') {
      var picked = false;
      question.options.forEach(function (option) {
        if (option.correct && picked) option.correct = false;
        if (option.correct) picked = true;
      });
    }
    renderEditor();
    renderList();
    markDirty();
  }

  function moveQuestion(direction) {
    var index = activeIndex();
    var target = index + direction;
    if (target < 0 || target >= state.questions.length) return;
    var current = state.questions[index];
    state.questions[index] = state.questions[target];
    state.questions[target] = current;
    renderAll();
    markDirty();
  }

  function duplicateQuestion() {
    var question = activeQuestion();
    if (!question) return;
    var copy = normalizeQuestion(JSON.parse(JSON.stringify(question)));
    copy.id = uid();
    copy.templateId = null;
    if (copy.stem.trim()) copy.stem += ' (کپی)';
    state.questions.splice(activeIndex() + 1, 0, copy);
    activeId = copy.id;
    renderAll();
    persist();
    if (Ario.toast) Ario.toast({ type: 'success', title: 'سؤال تکثیر شد', text: 'نسخه‌ی کپی به‌عنوان سؤال ' + fa.format(activeIndex() + 1) + ' اضافه شد.' });
  }

  function openDelete() {
    if (state.questions.length <= 1) return;
    deleteLabel.textContent = 'سؤال ' + fa.format(activeIndex() + 1);
    Ario.openModal('deleteModal');
  }

  function deleteQuestion() {
    if (state.questions.length <= 1) return;
    var index = activeIndex();
    state.questions.splice(index, 1);
    activeId = state.questions[Math.min(index, state.questions.length - 1)].id;
    Ario.closeModal($('#deleteModal'));
    renderAll();
    persist();
    if (Ario.toast) Ario.toast({ type: 'info', title: 'سؤال حذف شد', text: 'سؤال ' + fa.format(index + 1) + ' از آزمون حذف شد.' });
  }

  function bankPayload(question) {
    return {
      template_id: question.templateId || null,
      question: {
        type: question.type,
        stem: question.stem,
        topic: question.topic,
        points: pointsOf(question),
        explanation: question.explanation,
        options: question.options,
        answer: question.answer,
        accepts: question.accepts,
        value: question.value,
        tolerance: question.tolerance,
        unit: question.unit,
        pairs: question.pairs,
        items: question.items,
        guide: question.guide,
        exts: question.exts,
        maxSize: question.maxSize
      }
    };
  }

  function saveToBank(button) {
    var question = activeQuestion();
    if (!question || !CONFIG.bankSaveUrl) return;
    var issue = validate(question);
    if (issue) {
      if (Ario.toast) Ario.toast({ type: 'error', title: 'سؤال کامل نیست', text: issue });
      return;
    }
    var wasUpdate = !!question.templateId;
    button.disabled = true;
    Ario.api(CONFIG.bankSaveUrl, { method: 'POST', body: bankPayload(question) })
      .then(function (data) {
        if (!data || !data.ok) throw new Error((data && data.error) || 'ذخیره در بانک انجام نشد.');
        question.templateId = data.id;
        persistLocal();
        renderEditor();
        if (Ario.toast) {
          Ario.toast({
            type: 'success',
            title: wasUpdate ? 'الگو به‌روز شد' : 'در بانک ذخیره شد',
            text: wasUpdate
              ? 'تغییرات این سؤال روی الگوی بانک ثبت شد؛ آزمون‌های دیگر تغییری نمی‌کنند.'
              : 'حالا می‌توانید همین سؤال را در آزمون‌های بعدی از بانک اضافه کنید.'
          });
        }
      })
      .catch(function (error) {
        if (Ario.toast) {
          Ario.toast({ type: 'error', title: 'ذخیره در بانک انجام نشد', text: error && error.message ? error.message : 'اتصال به سرور برقرار نشد.' });
        }
      })
      .finally(function () { button.disabled = false; });
  }

  function pickerUrl() {
    var params = ['page=' + picker.page];
    if (picker.query) params.push('q=' + encodeURIComponent(picker.query));
    if (picker.type) params.push('type=' + encodeURIComponent(picker.type));
    return CONFIG.bankPickerUrl + (CONFIG.bankPickerUrl.indexOf('?') === -1 ? '?' : '&') + params.join('&');
  }

  function selectedCount() {
    return Object.keys(picker.selected).length;
  }

  function updatePickerSelection() {
    var count = selectedCount();
    if (bankSelectedEl) bankSelectedEl.textContent = fa.format(count) + ' انتخاب شده';
    if (bankAddBtn) bankAddBtn.disabled = count === 0;
  }

  function renderPicker() {
    if (!bankResultsEl) return;
    bankResultsEl.innerHTML = picker.items.map(function (item) {
      var checked = picker.selected[item.id] ? ' checked' : '';
      return '<label class="bank-item">' +
        '<input type="checkbox" value="' + item.id + '" data-bank-item' + checked + '>' +
        '<span class="bank-item__body"><strong>' + esc(item.stem) + '</strong>' +
        '<span class="bank-item__meta">' + esc(item.type_label) + ' · ' + fa.format(item.points) + ' امتیاز' +
        (item.topic ? ' · ' + esc(item.topic) : '') + '</span></span>' +
        '</label>';
    }).join('');
    if (bankEmptyEl) bankEmptyEl.hidden = picker.items.length !== 0;
    updatePickerSelection();
  }

  function loadPicker(reset) {
    if (!CONFIG.bankPickerUrl || picker.loading) return;
    if (reset) {
      picker.page = 1;
      picker.items = [];
      picker.selected = {};
      renderPicker();
    }
    picker.loading = true;
    if (bankMoreBtn) bankMoreBtn.disabled = true;
    Ario.api(pickerUrl())
      .then(function (data) {
        if (!data || !data.ok) throw new Error((data && data.error) || 'بانک سؤال بارگذاری نشد.');
        picker.items = picker.items.concat(data.items || []);
        picker.hasNext = !!data.has_next;
        if (bankCountEl) bankCountEl.textContent = fa.format(data.total || 0) + ' سؤال در بانک';
        if (bankMoreBtn) bankMoreBtn.hidden = !picker.hasNext;
        renderPicker();
      })
      .catch(function (error) {
        if (Ario.toast) {
          Ario.toast({ type: 'error', title: 'بانک سؤال باز نشد', text: error && error.message ? error.message : 'اتصال به سرور برقرار نشد.' });
        }
      })
      .finally(function () {
        picker.loading = false;
        if (bankMoreBtn) bankMoreBtn.disabled = false;
      });
  }

  function openBankPicker() {
    if (CONFIG.locked) {
      if (Ario.toast) {
        Ario.toast({
          type: 'error',
          title: 'ساختار آزمون قفل است',
          text: 'پس از اولین تلاش، افزودن یا حذف سؤال ممکن نیست؛ برای استفاده از بانک، آزمون تازه بسازید.'
        });
      }
      return;
    }
    if (!CONFIG.bankPickerUrl) return;
    picker.query = '';
    picker.type = '';
    if (bankSearchEl) bankSearchEl.value = '';
    if (bankTypeEl) bankTypeEl.value = '';
    Ario.openModal('bankModal');
    loadPicker(true);
  }

  function addFromBank(button) {
    var ids = Object.keys(picker.selected).map(function (value) { return Number(value); });
    if (!ids.length) return;
    button.disabled = true;
    Ario.api(CONFIG.bankImportUrl, {
      method: 'POST',
      body: { ids: ids, exam_id: state.examId || null }
    })
      .then(function (data) {
        if (!data || !data.ok) throw new Error((data && data.error) || 'افزودن به آزمون انجام نشد.');
        var blankSeed = state.questions.length === 1
          && !String(state.questions[0].stem || '').trim()
          && !state.questions[0].options.some(function (option) { return String(option.text || '').trim(); });
        if (blankSeed) state.questions = [];
        var added = (data.questions || []).map(normalizeQuestion);
        added.forEach(function (question) { state.questions.push(question); });
        if (added.length) activeId = added[added.length - 1].id;
        Ario.closeModal($('#bankModal'));
        renderAll();
        persist();
        if (Ario.toast) {
          Ario.toast({
            type: 'success',
            title: 'از بانک اضافه شد',
            text: fa.format(added.length) + ' سؤال به آزمون اضافه شد؛ نسخه‌ای مستقل از بانک.'
          });
        }
      })
      .catch(function (error) {
        if (Ario.toast) {
          Ario.toast({ type: 'error', title: 'افزودن انجام نشد', text: error && error.message ? error.message : 'اتصال به سرور برقرار نشد.' });
        }
      })
      .finally(function () { updatePickerSelection(); });
  }

  function bindBank() {
    $$('[data-bank-open]').forEach(function (button) {
      button.addEventListener('click', openBankPicker);
    });
    if (bankSaveBtn) {
      bankSaveBtn.addEventListener('click', function () { saveToBank(bankSaveBtn); });
    }
    if (bankResultsEl) {
      bankResultsEl.addEventListener('change', function (event) {
        var input = event.target.closest('[data-bank-item]');
        if (!input) return;
        var id = Number(input.value);
        if (input.checked) picker.selected[id] = true;
        else delete picker.selected[id];
        updatePickerSelection();
      });
    }
    if (bankSearchEl) {
      bankSearchEl.addEventListener('input', function () {
        window.clearTimeout(pickerTimer);
        pickerTimer = window.setTimeout(function () {
          picker.query = bankSearchEl.value.trim();
          loadPicker(true);
        }, 320);
      });
    }
    if (bankTypeEl) {
      bankTypeEl.addEventListener('change', function () {
        picker.type = bankTypeEl.value;
        loadPicker(true);
      });
    }
    if (bankMoreBtn) {
      bankMoreBtn.addEventListener('click', function () {
        picker.page += 1;
        loadPicker(false);
      });
    }
    if (bankAddBtn) {
      bankAddBtn.addEventListener('click', function () { addFromBank(bankAddBtn); });
    }
  }

  function moveItem(index, direction) {
    var question = activeQuestion();
    var target = index + direction;
    if (!question || target < 0 || target >= question.items.length) return;
    var temp = question.items[index];
    question.items[index] = question.items[target];
    question.items[target] = temp;
    renderEditor();
    renderList();
    markDirty();
    focusAnswer('[data-item-text="' + target + '"]');
  }

  function syncPickButtons(question) {
    $$('[data-option-pick]', answerEl).forEach(function (btn) {
      var index = parseInt(btn.getAttribute('data-option-pick'), 10);
      var on = !!(question.options[index] && question.options[index].correct);
      btn.classList.toggle('is-on', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function previewTeacherAnswer(question) {
    if (question.type === 'single' || question.type === 'multi') {
      return '<div class="preview-exam__options">' + question.options.map(function (option) {
        return '<div class="preview-opt' + (option.correct ? ' is-correct' : '') + '">' + esc(option.text || '—') + '</div>';
      }).join('') + '</div>';
    }
    if (question.type === 'truefalse') {
      return '<div class="preview-exam__options">' +
        '<div class="preview-opt' + (question.answer !== false ? ' is-correct' : '') + '">درست</div>' +
        '<div class="preview-opt' + (question.answer === false ? ' is-correct' : '') + '">غلط</div>' +
        '</div>';
    }
    if (question.type === 'matching') {
      return '<div class="preview-exam__options">' + question.pairs.map(function (pair) {
        return '<div class="preview-opt is-correct">' + esc(pair.left || '—') + ' ↔ ' + esc(pair.right || '—') + '</div>';
      }).join('') + '</div>';
    }
    if (question.type === 'ordering') {
      return '<div class="preview-exam__options">' + question.items.map(function (item, index) {
        return '<div class="preview-opt">' + fa.format(index + 1) + '. ' + esc(item || '—') + '</div>';
      }).join('') + '</div>';
    }

    var answer = '—';
    if (question.type === 'fill' || question.type === 'short') {
      answer = question.accepts.filter(function (value) { return String(value || '').trim(); }).join(' یا ') || '—';
    } else if (question.type === 'numeric') {
      var value = parseNum(question.value);
      answer = isFinite(value) ? fa.format(value) + (question.unit ? ' ' + question.unit : '') : '—';
    } else if (question.type === 'essay') {
      answer = 'پاسخ تشریحی — نیازمند تصحیح دستی';
    } else if (question.type === 'upload') {
      answer = 'بارگذاری فایل (' + question.exts + ') تا ' + fa.format(parseNum(question.maxSize) || 10) + ' مگابایت';
    }
    return '<div class="preview-exam__options"><div class="preview-opt is-correct">پاسخ: ' + esc(answer) + '</div></div>';
  }

  function previewStudentAnswer(question) {
    if (question.type === 'single' || question.type === 'multi') {
      return '<div class="preview-exam__options">' + question.options.map(function (option) {
        return '<div class="preview-opt preview-opt--pick"><span class="preview-pick' +
          (question.type === 'multi' ? ' preview-pick--square' : '') + '" aria-hidden="true"></span><span>' +
          esc(option.text || 'گزینه') + '</span></div>';
      }).join('') + '</div>';
    }
    if (question.type === 'truefalse') {
      return '<div class="preview-exam__options">' +
        '<div class="preview-opt preview-opt--pick"><span class="preview-pick" aria-hidden="true"></span><span>درست</span></div>' +
        '<div class="preview-opt preview-opt--pick"><span class="preview-pick" aria-hidden="true"></span><span>غلط</span></div>' +
        '</div>';
    }
    if (question.type === 'matching') {
      return '<div class="preview-exam__options">' + question.pairs.map(function (pair) {
        return '<div class="preview-opt preview-opt--pick"><span>' + esc(pair.left || 'مورد') +
          '</span><span class="preview-select">انتخاب پاسخ…</span></div>';
      }).join('') + '</div>';
    }
    if (question.type === 'ordering') {
      var shuffled = question.items.slice();
      if (shuffled.length > 1) shuffled.push(shuffled.shift());
      return '<div class="preview-exam__options">' + shuffled.map(function (item) {
        return '<div class="preview-opt preview-opt--pick"><span class="preview-pick preview-pick--dots" aria-hidden="true"></span><span>' +
          esc(item || 'مورد') + '</span></div>';
      }).join('') + '</div>';
    }
    if (question.type === 'fill') {
      var blanks = question.accepts.length ? question.accepts : [''];
      return '<div class="preview-exam__options">' + blanks.map(function (_, index) {
        return '<div class="preview-opt"><span class="preview-blank">جای خالی ' + fa.format(index + 1) + '</span></div>';
      }).join('') + '</div>';
    }
    if (question.type === 'numeric') {
      return '<div class="preview-exam__options"><div class="preview-opt preview-input">پاسخ عددی' +
        (String(question.unit || '').trim() ? ' (' + esc(question.unit) + ')' : '') + '…</div></div>';
    }
    if (question.type === 'short') {
      return '<div class="preview-exam__options"><div class="preview-opt preview-input">پاسخ کوتاه…</div></div>';
    }
    if (question.type === 'essay') {
      return '<div class="preview-exam__options"><div class="preview-opt preview-input preview-input--area">پاسخ تشریحی…' +
        (String(question.guide || '').trim() ? '<small>' + esc(question.guide) + '</small>' : '') + '</div></div>';
    }
    if (question.type === 'upload') {
      return '<div class="preview-exam__options"><div class="preview-opt preview-upload">بارگذاری فایل (' +
        esc(question.exts) + ') تا ' + fa.format(parseNum(question.maxSize) || 10) + ' مگابایت</div></div>';
    }
    return '';
  }

  function previewStudentLead() {
    var settings = state.settings;
    var attemptsLabel = { '1': 'فقط یک بار', '2': 'حداکثر ۲ بار', '3': 'حداکثر ۳ بار', '0': 'نامحدود' }[settings.attempts] || 'فقط یک بار';
    var rules = [];
    if (settings.shuffle) rules.push('ترتیب سؤالات برای هر نفر متفاوت است.');
    if (settings.shuffleOptions) rules.push('ترتیب گزینه‌ها تصادفی می‌شود.');
    if (settings.requireAll) rules.push('پاسخ به همهٔ سؤال‌ها الزامی است.');
    rules.push(settings.showAnswers ? 'پس از ارسال، پاسخ درست و توضیح‌ها نمایش داده می‌شود.' : 'پس از ارسال، فقط نمره و وضعیت پاسخ‌ها نمایش داده می‌شود.');
    var windowInfo = '';
    if (settings.startsAt) windowInfo += '<span>' + icon('calendar') + 'شروع: ' + esc(settings.startsAt) + '</span>';
    if (settings.endsAt) windowInfo += '<span>' + icon('calendar') + 'پایان: ' + esc(settings.endsAt) + '</span>';
    return '<div class="preview-start">' +
      '<span class="preview-start__tag">' + icon('eye') + 'نمای دانشجو</span>' +
      '<h3>' + esc(String(state.title || '').trim() || 'آزمون بدون عنوان') + '</h3>' +
      '<p>' + esc(String(settings.description || '').trim() || 'توضیحی برای این آزمون نوشته نشده است.') + '</p>' +
      '<div class="preview-start__facts">' +
        '<span>' + icon('list-checks') + fa.format(state.questions.length) + ' سؤال</span>' +
        '<span>' + icon('clock') + fa.format(settings.duration) + ' دقیقه</span>' +
        '<span>' + icon('target') + fa.format(totalPoints()) + ' امتیاز</span>' +
        '<span>' + icon('refresh') + attemptsLabel + '</span>' +
        windowInfo +
      '</div>' +
      '<ul class="preview-start__rules">' + rules.map(function (rule) {
        return '<li>' + esc(rule) + '</li>';
      }).join('') + '</ul>' +
      '<button class="btn btn-secondary btn--sm" type="button" disabled>شروع آزمون</button>' +
      '<span class="preview-start__note">این پیش‌نمایش است؛ پاسخ درست پنهان می‌ماند و هیچ داده‌ای ذخیره نمی‌شود.</span>' +
      '</div>';
  }

  function renderPreview() {
    var isTeacher = previewMode === 'teacher';
    if (previewSubEl) {
      previewSubEl.textContent = isTeacher
        ? 'همهٔ سؤال‌ها با پاسخ درست و توضیح؛ برای بازبینی نهایی.'
        : 'همان تجربهٔ دانشجو پیش از شروع آزمون؛ بدون افشای پاسخ درست.';
    }

    var html = '';
    if (isTeacher) {
      html += '<div class="preview-exam">' +
        '<div class="preview-exam__top">' +
        '<img class="mini-logo" src="' + (Ario.static ? Ario.static('img/logo-mark.svg') : '/static/img/logo-mark.svg') + '" width="30" height="30" alt="">' +
        '<div><div class="preview-exam__title">' + esc(String(state.title || '').trim() || 'آزمون بدون عنوان') + '</div>' +
        '<div class="preview-exam__sub">' + fa.format(state.questions.length) + ' سؤال · ' + fa.format(state.settings.duration) + ' دقیقه · ' + fa.format(totalPoints()) + ' امتیاز</div></div>' +
        '</div>';
    } else {
      html += '<div class="preview-exam preview-exam--student">' + previewStudentLead();
    }

    state.questions.forEach(function (question, index) {
      html += '<div class="preview-exam__q">' +
        '<div class="preview-exam__meta"><span>سؤال ' + fa.format(index + 1) + ' · ' + typeOf(question).label + '</span><span>' + fa.format(pointsOf(question)) + ' امتیاز</span></div>' +
        '<p class="demo-stem">' + esc(String(question.stem || '').trim() || 'متن سؤال هنوز نوشته نشده است.') + '</p>' +
        (isTeacher ? previewTeacherAnswer(question) : previewStudentAnswer(question)) +
        '</div>';
    });

    html += '</div>';
    previewBody.innerHTML = html;
  }

  function collectIssues() {
    var issues = [];
    if (!String(state.title || '').trim()) issues.push({ target: 'title', label: 'عنوان آزمون خالی است.' });
    state.questions.forEach(function (question, index) {
      var issue = validate(question);
      if (issue) issues.push({ target: question.id, label: 'سؤال ' + fa.format(index + 1) + ': ' + issue });
    });
    return issues;
  }

  function renderPublish() {
    $('[data-publish-questions]').textContent = fa.format(state.questions.length);
    $('[data-publish-duration]').textContent = fa.format(state.settings.duration);
    $('[data-publish-points]').textContent = fa.format(totalPoints());

    var issues = collectIssues();
    publishErrors.hidden = issues.length === 0;
    publishErrorList.innerHTML = '';
    issues.forEach(function (issue) {
      var item = document.createElement('li');
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.setAttribute('data-goto-issue', issue.target);
      btn.textContent = issue.label;
      item.appendChild(btn);
      publishErrorList.appendChild(item);
    });

    publishConfirm.setAttribute('data-mode', issues.length ? 'errors' : 'publish');
    publishConfirm.innerHTML = issues.length
      ? icon('alert-triangle') + '<span>رفع ' + fa.format(issues.length) + ' خطا</span>'
      : icon('send') + '<span>انتشار آزمون</span>';
  }

  function publishExam() {
    var publishBtn = publishConfirm;
    publishBtn.disabled = true;

    pushDraft()
      .then(function (saved) {
        if (saved && Number(saved.incomplete) > 0) {
          throw new Error('چند سؤال هنوز ناقص است و ذخیره نشد؛ پیش از انتشار آن‌ها را کامل کنید.');
        }
        if (!CONFIG.publishUrl) throw new Error('ابتدا پیش‌نویس را ذخیره کنید.');
        return Ario.api(CONFIG.publishUrl, { method: 'POST' });
      })
      .then(function (data) {
        if (!data || !data.ok) throw new Error((data && data.error) || 'انتشار آزمون انجام نشد.');
        state.published = true;
        if (data.public_url) CONFIG.publicUrl = data.public_url;
        persistLocal();
        updatePublishStatus();
        renderShare();
        Ario.closeModal($('#publishModal'));
        if (Ario.toast) {
          Ario.toast({
            type: 'success',
            title: 'آزمون منتشر شد',
            text: (data && data.message) || 'لینک آزمون فعال شد؛ از بخش اشتراک‌گذاری کپی کنید.'
          });
        }
        window.setTimeout(function () { Ario.openModal('publishedModal'); }, 140);
      })
      .catch(function (error) {
        publishErrors.hidden = false;
        publishErrorList.innerHTML = '';
        var item = document.createElement('li');
        item.textContent = error && error.message ? error.message : 'انتشار انجام نشد.';
        publishErrorList.appendChild(item);
        if (Ario.toast) {
          Ario.toast({ type: 'error', title: 'انتشار انجام نشد', text: item.textContent });
        }
      })
      .finally(function () { publishBtn.disabled = false; });
  }

  function bindEditor() {
    typePicker.addEventListener('click', function (event) {
      var btn = event.target.closest('[data-type]');
      if (btn) changeType(btn.getAttribute('data-type'));
    });

    newTypePicker.addEventListener('click', function (event) {
      var btn = event.target.closest('[data-new-type]');
      if (btn) addQuestion(btn.getAttribute('data-new-type'));
    });

    $$('[data-add-question]').forEach(function (btn) {
      btn.addEventListener('click', function () { Ario.openModal('typePickerModal'); });
    });

    listEl.addEventListener('click', function (event) {
      var item = event.target.closest('[data-question-id]');
      if (item) selectQuestion(item.getAttribute('data-question-id'), { mobileScroll: true });
    });

    titleInput.addEventListener('input', function () {
      state.title = titleInput.value;
      document.title = (state.title.trim() || 'آزمون بدون عنوان') + ' | آزمون‌ساز آریو';
      markDirty();
    });

    stemInput.addEventListener('input', function () {
      activeQuestion().stem = stemInput.value;
      markDirty();
    });

    topicInput.addEventListener('input', function () {
      activeQuestion().topic = topicInput.value;
      markDirty();
    });

    explanationInput.addEventListener('input', function () {
      activeQuestion().explanation = explanationInput.value;
      markDirty();
    });

    pointsInput.addEventListener('input', function () {
      var value = parseNum(pointsInput.value);
      activeQuestion().points = isFinite(value) ? value : 0;
      markDirty();
    });

    pointsInput.addEventListener('blur', function () {
      var question = activeQuestion();
      var value = parseNum(pointsInput.value);
      if (!isFinite(value) || value <= 0) value = 1;
      question.points = Math.min(20, Math.max(0.25, value));
      pointsInput.value = String(question.points);
      renderList();
      renderSummary();
      persist();
    });

    answerEl.addEventListener('input', function (event) {
      var question = activeQuestion();
      var field = event.target;
      var index;
      if (field.matches('[data-option-text]')) {
        question.options[parseInt(field.getAttribute('data-option-text'), 10)].text = field.value;
      } else if (field.matches('[data-accept-text]')) {
        question.accepts[parseInt(field.getAttribute('data-accept-text'), 10)] = field.value;
      } else if (field.matches('[data-numeric-value]')) {
        question.value = field.value;
      } else if (field.matches('[data-numeric-tolerance]')) {
        question.tolerance = field.value;
      } else if (field.matches('[data-numeric-unit]')) {
        question.unit = field.value;
      } else if (field.matches('[data-pair-left]')) {
        index = parseInt(field.getAttribute('data-pair-left'), 10);
        question.pairs[index].left = field.value;
      } else if (field.matches('[data-pair-right]')) {
        index = parseInt(field.getAttribute('data-pair-right'), 10);
        question.pairs[index].right = field.value;
      } else if (field.matches('[data-item-text]')) {
        question.items[parseInt(field.getAttribute('data-item-text'), 10)] = field.value;
      } else if (field.matches('[data-essay-guide]')) {
        question.guide = field.value;
      } else if (field.matches('[data-upload-exts]')) {
        question.exts = field.value;
      } else if (field.matches('[data-upload-size]')) {
        question.maxSize = parseNum(field.value) || 10;
      } else {
        return;
      }
      markDirty();
    });

    answerEl.addEventListener('click', function (event) {
      var question = activeQuestion();
      if (!question) return;

      var pick = event.target.closest('[data-option-pick]');
      if (pick) {
        var pickIndex = parseInt(pick.getAttribute('data-option-pick'), 10);
        if (question.type === 'multi') {
          question.options[pickIndex].correct = !question.options[pickIndex].correct;
        } else {
          question.options.forEach(function (option, index) { option.correct = index === pickIndex; });
        }
        syncPickButtons(question);
        markDirty();
        return;
      }

      if (event.target.closest('[data-option-add]')) {
        question.options.push({ text: '', correct: false });
        renderEditor();
        renderList();
        markDirty();
        focusAnswer('[data-option-text="' + (question.options.length - 1) + '"]');
        return;
      }

      var removeOption = event.target.closest('[data-option-remove]');
      if (removeOption) {
        if (question.options.length <= 2) return;
        question.options.splice(parseInt(removeOption.getAttribute('data-option-remove'), 10), 1);
        renderEditor();
        renderList();
        markDirty();
        return;
      }

      var truth = event.target.closest('[data-tf-answer]');
      if (truth) {
        question.answer = truth.getAttribute('data-tf-answer') === 'true';
        $$('[data-tf-answer]', answerEl).forEach(function (btn) {
          var on = (btn.getAttribute('data-tf-answer') === 'true') === question.answer;
          btn.classList.toggle('is-on', on);
          btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        markDirty();
        return;
      }

      if (event.target.closest('[data-accept-add]')) {
        question.accepts.push('');
        renderEditor();
        renderList();
        markDirty();
        focusAnswer('[data-accept-text="' + (question.accepts.length - 1) + '"]');
        return;
      }

      var removeAccept = event.target.closest('[data-accept-remove]');
      if (removeAccept) {
        if (question.accepts.length <= 1) return;
        question.accepts.splice(parseInt(removeAccept.getAttribute('data-accept-remove'), 10), 1);
        renderEditor();
        renderList();
        markDirty();
        return;
      }

      if (event.target.closest('[data-pair-add]')) {
        question.pairs.push({ left: '', right: '' });
        renderEditor();
        renderList();
        markDirty();
        focusAnswer('[data-pair-left="' + (question.pairs.length - 1) + '"]');
        return;
      }

      var removePair = event.target.closest('[data-pair-remove]');
      if (removePair) {
        if (question.pairs.length <= 2) return;
        question.pairs.splice(parseInt(removePair.getAttribute('data-pair-remove'), 10), 1);
        renderEditor();
        renderList();
        markDirty();
        return;
      }

      if (event.target.closest('[data-item-add]')) {
        question.items.push('');
        renderEditor();
        renderList();
        markDirty();
        focusAnswer('[data-item-text="' + (question.items.length - 1) + '"]');
        return;
      }

      var itemUp = event.target.closest('[data-item-up]');
      if (itemUp) {
        moveItem(parseInt(itemUp.getAttribute('data-item-up'), 10), -1);
        return;
      }

      var itemDown = event.target.closest('[data-item-down]');
      if (itemDown) {
        moveItem(parseInt(itemDown.getAttribute('data-item-down'), 10), 1);
        return;
      }

      var removeItem = event.target.closest('[data-item-remove]');
      if (removeItem) {
        if (question.items.length <= 2) return;
        question.items.splice(parseInt(removeItem.getAttribute('data-item-remove'), 10), 1);
        renderEditor();
        renderList();
        markDirty();
      }
    });

    moveUpBtn.addEventListener('click', function () { moveQuestion(-1); });
    moveDownBtn.addEventListener('click', function () { moveQuestion(1); });
    $('[data-duplicate]').addEventListener('click', duplicateQuestion);
    deleteBtn.addEventListener('click', openDelete);
    $('[data-confirm-delete]').addEventListener('click', deleteQuestion);

    prevBtn.addEventListener('click', function () {
      if (activeIndex() > 0) selectQuestion(state.questions[activeIndex() - 1].id, { mobileScroll: true });
    });
    nextBtn.addEventListener('click', function () {
      if (activeIndex() < state.questions.length - 1) selectQuestion(state.questions[activeIndex() + 1].id, { mobileScroll: true });
    });
  }

  function bindSettings() {
    $$('[data-setting]').forEach(function (field) {
      var key = field.getAttribute('data-setting');
      if (field.type === 'checkbox') field.checked = !!state.settings[key];
      else field.value = state.settings[key];

      var eventName = field.tagName === 'SELECT' || field.type === 'checkbox' ? 'change' : 'input';
      field.addEventListener(eventName, function () {
        if (field.type === 'checkbox') state.settings[key] = field.checked;
        else if (key === 'duration') {
          var value = parseNum(field.value);
          if (isFinite(value)) state.settings.duration = Math.min(180, Math.max(5, value));
        } else if (key === 'passScore') {
          var pass = parseNum(field.value);
          if (isFinite(pass)) state.settings.passScore = Math.min(20, Math.max(0, pass));
        } else if (key === 'wrongPenalty') {
          var penalty = parseNum(field.value);
          if (isFinite(penalty)) state.settings.wrongPenalty = Math.min(100, Math.max(0, Math.round(penalty)));
        } else if (key === 'accessCode') {
          field.value = field.value.toUpperCase().replace(/[^A-Za-z0-9]/g, '').slice(0, 12);
          state.settings.accessCode = field.value;
        } else {
          state.settings[key] = field.value;
        }
        markDirty();
      });
    });
  }

  function bindPreviewModes() {
    var modeButtons = $$('[data-preview-mode]');
    modeButtons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        previewMode = btn.getAttribute('data-preview-mode') === 'teacher' ? 'teacher' : 'student';
        modeButtons.forEach(function (item) {
          var on = item === btn;
          item.classList.toggle('is-active', on);
          item.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        renderPreview();
      });
    });
  }

  function bindActions() {
    document.addEventListener('click', function (event) {
      var previewBtn = event.target.closest('[data-preview-open]');
      if (previewBtn) {
        event.preventDefault();
        renderPreview();
        Ario.openModal('previewModal');
        return;
      }

      var publishBtn = event.target.closest('[data-publish-open]');
      if (publishBtn) {
        event.preventDefault();
        var openDialog = $('dialog.modal[open]');
        if (openDialog) Ario.closeModal(openDialog);
        renderPublish();
        Ario.openModal('publishModal');
      }
    });

    if (reloadLatestEl) {
      reloadLatestEl.addEventListener('click', function () {
        if (window.confirm('نسخهٔ ذخیره‌شده روی سرور جایگزین تغییرات ذخیره‌نشدهٔ این تب می‌شود. ادامه می‌دهید؟')) {
          window.location.reload();
        }
      });
    }

    publishConfirm.addEventListener('click', function () {
      if (publishConfirm.getAttribute('data-mode') === 'errors') {
        var first = publishErrorList.querySelector('[data-goto-issue]');
        if (first) first.click();
        return;
      }
      publishExam();
    });

    publishErrorList.addEventListener('click', function (event) {
      var btn = event.target.closest('[data-goto-issue]');
      if (!btn) return;
      var target = btn.getAttribute('data-goto-issue');
      Ario.closeModal($('#publishModal'));
      if (target === 'title') {
        titleInput.focus();
        titleInput.select();
        return;
      }
      selectQuestion(target, { focusStem: true });
    });

    document.addEventListener('keydown', function (event) {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 's') return;
      event.preventDefault();
      window.clearTimeout(saveTimer);
      window.clearTimeout(syncTimer);
      persistLocal();
      syncServer();
    });

    window.addEventListener('pagehide', function () {
      if (saveTimer) window.clearTimeout(saveTimer);
      persistLocal();
    });
  }

  function init() {
    titleInput.value = state.title;
    document.title = (state.title.trim() || 'آزمون بدون عنوان') + ' | آزمون‌ساز آریو';
    renderTypePickers();
    bindEditor();
    bindBank();
    bindPreviewModes();
    bindSettings();
    bindActions();
    renderList();
    renderEditor();
    updatePublishStatus();
    renderShare();
    setSaveState('saved');
    persistLocal();
  }

  init();
})();
