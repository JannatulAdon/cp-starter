const PENDING_STORAGE_KEY = 'cp_submit_pending_submissions';
const PENDING_TTL_MS = 30 * 60 * 1000;
const POLL_STALL_TIMEOUT_MS = 5 * 60 * 1000;
const POLL_HARD_MAX_MS = 10 * 60 * 1000;
const LOGIN_WAIT_MAX_MS = 5 * 60 * 1000;
const activePollIds = new Set();

const CF_COMPILER_NAMES = {
    '91': 'GNU G++23 14.2 (64 bit)',
    '89': 'GNU G++20 13.2 (64 bit)',
    '73': 'GNU G++20 11.2 (64 bit)',
    '54': 'GNU G++17 7.3.0',
    '50': 'GNU G++14 6.4.0',
    '42': 'GNU G++11 5.1.0',
    '70': 'PyPy 3-64',
    '31': 'Python 3',
    '87': 'Java 21 (64 bit)'
};

const LIGHTOJ_VERDICTS = {
    0: 'Pending',
    1: 'Accepted',
    2: 'Wrong Answer',
    3: 'Compilation Error',
    4: 'Runtime Error',
    5: 'Time Limit Exceeded',
    6: 'Memory Limit Exceeded',
    7: 'Output Limit Exceeded',
    8: 'System Error',
    9: 'Judge Validator Error',
    10: 'Judge Solution Error',
    11: 'Invalid Config',
    12: 'Presentation Error'
};

const LIGHTOJ_COMPILER_NAMES = {
    cpp20: 'C++ 20 (g++ 12.2.0)',
    c: 'C (gcc 12.2.0)',
    python3: 'Python 3 (3.11.6)',
    java: 'Java 11 (OpenJDK 11)',
    rust: 'Rust (1.66.1)'
};

function readCookie(name) {
    if (typeof document === 'undefined' || !document.cookie) return '';
    const prefix = `${name}=`;
    for (const part of document.cookie.split(';')) {
        const trimmed = part.trim();
        if (trimmed.startsWith(prefix)) {
            try {
                return decodeURIComponent(trimmed.slice(prefix.length));
            } catch (e) {
                return trimmed.slice(prefix.length);
            }
        }
    }
    return '';
}

function decodeBase64Utf8(b64) {
    if (!b64 || typeof b64 !== 'string') return '';
    try {
        if (typeof atob === 'function') {
            const bin = atob(b64);
            const bytes = new Uint8Array(bin.length);
            for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
            return new TextDecoder('utf-8', { fatal: false }).decode(bytes);
        }
        if (typeof Buffer !== 'undefined') {
            return Buffer.from(b64, 'base64').toString('utf-8');
        }
    } catch (e) {}
    return '';
}

function collapseText(text) {
    return String(text || '').replace(/\s+/g, ' ').trim();
}

function isPendingText(text) {
    const cleaned = collapseText(text);
    if (!cleaned) return true;
    return /\b(in\s*queue|queue(?:d|ing)?|queuing|pending|running|compiling|judging|testing|waiting|submitted|evaluating)\b/i.test(cleaned);
}

function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

function parseHtmlDocument(html) {
    return new DOMParser().parseFromString(html, 'text/html');
}

function isLoginUrl(rawUrl) {
    if (!rawUrl) return false;
    try {
        const u = new URL(rawUrl);
        const host = u.hostname.toLowerCase().replace(/^www\./, '');
        const path = u.pathname.toLowerCase();
        if (host === 'codeforces.com' && (path === '/enter' || path.startsWith('/enter/'))) return true;
        if ((host === 'cses.fi' || host === 'toph.co') && (path === '/login' || path.startsWith('/login/'))) return true;
        if (host === 'vjudge.net' && (path === '/login' || path === '/user/login')) return true;
        if (host === 'lightoj.com' && path.startsWith('/auth/login')) return true;
        if (host === 'atcoder.jp' && path.startsWith('/login')) return true;
        if (host === 'dmoj.ca' && path.startsWith('/accounts/login')) return true;
        if (host === 'spoj.com' && path.startsWith('/login')) return true;
    } catch (e) {}
    return false;
}

function stripCliQueryParams() {
    if (typeof window === 'undefined' || !window.history || !window.history.replaceState) return;
    try {
        const u = new URL(window.location.href);
        u.searchParams.delete('cli_submit');
        u.searchParams.delete('cp_sid');
        u.searchParams.delete('cp_port');
        window.history.replaceState(null, '', u.pathname + u.search + u.hash);
    } catch (e) {}
}

function stringifyAdditionalInfo(rawInfo, depth = 0) {
    if (rawInfo === null || rawInfo === undefined || depth > 8) return '';
    if (typeof rawInfo === 'string') return rawInfo;
    if (typeof rawInfo === 'number' || typeof rawInfo === 'boolean') return String(rawInfo);
    if (Array.isArray(rawInfo)) {
        return rawInfo.map(item => stringifyAdditionalInfo(item, depth + 1)).filter(Boolean).join('\n');
    }
    if (typeof rawInfo === 'object') {
        for (const key of ['message', 'msg', 'compileInfo', 'info', 'detail', 'text', 'error', 'content']) {
            if (typeof rawInfo[key] === 'string' && rawInfo[key].trim()) {
                return rawInfo[key];
            }
        }
        const collected = [];
        for (const val of Object.values(rawInfo)) {
            const s = stringifyAdditionalInfo(val, depth + 1);
            if (s) collected.push(s);
        }
        return collected.join('\n');
    }
    return '';
}

function extractConciseCompileError(rawInput, maxLen = 120) {
    let raw = stringifyAdditionalInfo(rawInput).replace(/\r\n/g, '\n');
    raw = raw.replace(/<br\s*\/?>/gi, '\n').replace(/<\/?(?:pre|div|span|p|code|b|strong|i)\b[^>]*>/gi, '');
    raw = raw.trim();
    if (!raw) return '';

    const lines = raw
        .split('\n')
        .map(line => collapseText(line))
        .filter(Boolean);

    if (!lines.length) return '';

    const cleanLine = (line) => {
        let s = line.replace(/(?:[A-Za-z]:)?[^\s:]*\/([^/\s:]+):(\d+):(?:\d+:)?\s*/g, '(line $2) ');
        s = s.replace(/^([a-zA-Z0-9_.-]+\.(?:cpp|cc|cxx|c|py)):(\d+):(?:\d+:)?\s*/i, '(line $2) ');
        return collapseText(s);
    };

    const errorLine = lines.find(l => /\berror:/i.test(l))
        || lines.find(l => !/^(?:in file included|from |compilation failed|warning:|note:|\^|~+$)/i.test(l))
        || lines[0];

    const out = cleanLine(errorLine);
    return out.length > maxLen ? `${out.slice(0, maxLen - 3).trim()}...` : out;
}

function hasNormalSubmitForm(doc) {
    if (!doc) return false;
    return Boolean(
        doc.querySelector('meta[name="X-Csrf-Token"]')
        || doc.querySelector('input[name="csrf_token"]')
        || doc.querySelector('textarea[name="dataJson"]')
        || doc.querySelector('#prob-operation, #submitModal, #problem-submit')
        || doc.querySelector('select[name="languageId"], form[action*="/submit"]')
        || doc.querySelector('select[name="data.LanguageId"], textarea[name="sourceCode"]')
        || doc.querySelector('input[name="csrfmiddlewaretoken"], select[name="language"]')
        || doc.querySelector('select[name="lang"], form#submit_form')
        || doc.querySelector('.problem-page, #__nuxt')
    );
}

function isCloudflareOrCaptchaPage(doc) {
    if (!doc) return false;
    const title = String(doc.title || '').toLowerCase();
    if (
        title.includes('just a moment')
        || title.includes('attention required')
        || title.includes('checking your browser')
    ) {
        return true;
    }

    if (doc.querySelector('#challenge-running, #challenge-form, #cf-challenge-running, iframe[src*="challenges.cloudflare.com"]')) {
        return true;
    }

    if (!hasNormalSubmitForm(doc) && doc.querySelector('.cf-turnstile, input[name="cf-turnstile-response"]')) {
        return true;
    }

    return false;
}

function isCodeforcesLoggedIn(doc) {
    if (!doc) return false;
    if (doc.querySelector('a[href*="/logout"]')) return true;
    if (doc.querySelector('a[href^="/enter"], a[href*="/enter?"], a[href$="/enter"]')) return false;
    if (doc.querySelector('.lang-chooser a[href^="/profile/"], #header a[href^="/profile/"]')) return true;
    return false;
}

function notifyBackground(message) {
    try {
        if (typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.sendMessage) {
            return chrome.runtime.sendMessage(message).catch(() => null);
        }
    } catch (e) {}
    return Promise.resolve(null);
}

function prunePendingList(list, now = Date.now()) {
    if (!Array.isArray(list)) return [];
    return list.filter(item => item && item.submission_id && (now - Number(item.created_at || 0)) <= PENDING_TTL_MS);
}

function pendingProblemKey(rec) {
    if (!rec || !rec.platform) return '';
    const ud = rec.url_data || {};
    if (rec.platform === 'codeforces') {
        return `cf:${ud.is_gym ? 'g' : 'c'}:${ud.contest_id || ''}:${String(ud.problem_index || '').toUpperCase()}`;
    }
    if (rec.platform === 'cses') return `cses:${ud.task_id || ''}`;
    if (rec.platform === 'toph') return `toph:${ud.problem_slug || ''}`;
    if (rec.platform === 'vjudge') {
        return ud.type === 'contest'
            ? `vj:${ud.contest_id || ''}:${String(ud.problem_index || '').toUpperCase()}`
            : `vjp:${ud.id || ''}`;
    }
    if (rec.platform === 'lightoj') return `lightoj:${String(ud.problem_slug || '').toLowerCase()}`;
    if (rec.platform === 'atcoder') return `atcoder:${ud.contest_id || ''}:${ud.task_id || ''}`;
    if (rec.platform === 'dmoj') return `dmoj:${ud.problem_code || ''}`;
    if (rec.platform === 'spoj') return `spoj:${String(ud.problem_code || '').toUpperCase()}`;
    return '';
}

async function readPendingList() {
    if (typeof chrome === 'undefined' || !chrome.storage || !chrome.storage.local) return [];
    const data = await chrome.storage.local.get(PENDING_STORAGE_KEY);
    const list = prunePendingList(data[PENDING_STORAGE_KEY]);
    if (Array.isArray(data[PENDING_STORAGE_KEY]) && list.length !== data[PENDING_STORAGE_KEY].length) {
        await chrome.storage.local.set({ [PENDING_STORAGE_KEY]: list });
    }
    return list;
}

async function savePendingSubmission(record) {
    if (typeof chrome === 'undefined' || !chrome.storage || !chrome.storage.local) return;
    const newKey = pendingProblemKey(record);
    const list = (await readPendingList()).filter(item => {
        if (item.submission_id === record.submission_id) return false;
        // Drop stale un-assigned / challenge-waiting entries for the same problem so they never hijack a newer submit
        if (newKey && pendingProblemKey(item) === newKey && (!item.remote_run_id || item.challenge_waiting)) {
            return false;
        }
        return true;
    });
    list.push({ ...record, created_at: record.created_at || Date.now() });
    await chrome.storage.local.set({ [PENDING_STORAGE_KEY]: list });
}

async function removePendingSubmission(submissionId) {
    if (typeof chrome === 'undefined' || !chrome.storage || !chrome.storage.local || !submissionId) return;
    const list = (await readPendingList()).filter(item => item.submission_id !== submissionId);
    await chrome.storage.local.set({ [PENDING_STORAGE_KEY]: list });
}

async function postStatusToLocal(pending, info) {
    if (!pending || !pending.submission_id) return false;
    const statusText = collapseText(info?.status_text || info?.text || '');
    const compilerLabel = collapseText(info?.compiler_label || '');
    const remoteRunId = info?.remote_run_id || '';
    const subUrl = info?.submission_url || '';
    if (!statusText && !compilerLabel && !remoteRunId && !subUrl) return false;

    const port = Number(pending.verdict_port) || 12346;
    const endpoint = `http://127.0.0.1:${port}/status`;

    const body = {
        submission_id: pending.submission_id,
        status_text: statusText,
        compiler_label: compilerLabel,
        remote_run_id: remoteRunId,
        submission_url: subUrl,
        detail: collapseText(info?.detail || '')
    };
    if (typeof info?.action_required === 'boolean') {
        body.action_required = info.action_required;
    }
    if (typeof info?.submitted === 'boolean') {
        body.submitted = info.submitted;
    }

    try {
        const resp = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        return resp.ok;
    } catch (err) {
        return false;
    }
}

async function postVerdictToLocal(pending, result) {
    if (!pending || !pending.submission_id || !result || !result.verdict) return false;
    const port = Number(pending.verdict_port) || 12346;
    const endpoint = `http://127.0.0.1:${port}/verdict`;

    const body = {
        submission_id: pending.submission_id,
        timestamp: pending.timestamp || '',
        file: pending.file || '',
        platform: pending.platform || '',
        verdict: result.verdict,
        remote_run_id: result.remote_run_id || '',
        submission_url: result.submission_url || '',
        runtime: result.runtime || '',
        memory: result.memory || '',
        compiler_label: collapseText(result.compiler_label || pending.compiler_label || ''),
        detail: collapseText(result.detail || ''),
        keep_open: Boolean(result.keep_open),
        pre_submit: Boolean(result.pre_submit),
        is_ac: Boolean(result.is_ac)
    };

    try {
        const resp = await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        if (resp.ok) {
            await removePendingSubmission(pending.submission_id);
            if (!result.keep_open) {
                await notifyBackground({
                    type: 'cp_submit_close_my_tab',
                    submission_id: pending.submission_id,
                    port
                });
            }
            console.log(`Captured verdict [${result.verdict}] for ${pending.file || pending.submission_id}`);
            return true;
        }
    } catch (err) {
        console.warn('Could not reach local verdict daemon:', err);
    }
    return false;
}

async function ackDaemonJob(submissionId, port) {
    if (!submissionId) return;
    try {
        await fetch(`http://127.0.0.1:${port}/job/ack`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ submission_id: submissionId })
        });
    } catch (e) {}
}

async function isDaemonJobStillActive(submissionId, port) {
    if (!submissionId) return false;
    try {
        const qs = new URLSearchParams({ peek: '1', id: submissionId });
        const resp = await fetch(`http://127.0.0.1:${port}/job?${qs.toString()}`);
        return resp.ok;
    } catch (e) {
        return true;
    }
}

async function markJobSubmitted(payload) {
    const port = Number(payload.verdict_port) || 12346;
    await Promise.all([
        ackDaemonJob(payload.submission_id, port),
        notifyBackground({
            type: 'cp_submit_submitted',
            submission_id: payload.submission_id,
            port
        })
    ]);
}

function resolveSelectedOptionText(doc, selectors, targetValue) {
    if (!doc) return '';
    for (const sel of selectors) {
        const selectEl = doc.querySelector(sel);
        if (!selectEl || !selectEl.options) continue;
        if (targetValue !== undefined && targetValue !== null && targetValue !== '') {
            for (const opt of selectEl.options) {
                if (String(opt.value) === String(targetValue)) {
                    return collapseText(opt.textContent || opt.label || '');
                }
            }
        }
        const selected = selectEl.selectedOptions && selectEl.selectedOptions[0];
        if (selected) return collapseText(selected.textContent || selected.label || '');
    }
    return '';
}

function getTopCodeforcesSubmissionId(doc) {
    let maxId = 0;
    const rows = doc.querySelectorAll('tr[data-submission-id]');
    for (const row of rows) {
        const id = Number(row.getAttribute('data-submission-id'));
        if (Number.isFinite(id) && id > maxId) maxId = id;
    }
    return maxId;
}

function extractCodeforcesSubmitError(doc) {
    if (!doc) return { isCaptcha: false, message: '' };
    const errNodes = Array.from(doc.querySelectorAll('.error.for__source, span.error, .field-error, .shiftUp .error'));
    const messages = errNodes.map(n => collapseText(n.textContent)).filter(Boolean);
    const joined = collapseText(messages.join(' | '));
    const hasCaptchaNode = Boolean(
        doc.querySelector('#captcha, .g-recaptcha, iframe[src*="recaptcha"], iframe[src*="challenges.cloudflare.com"]')
    );
    const mentionsCaptcha = /\b(captcha|human|robot|verify)\b/i.test(joined);
    // Prioritize explicit non-captcha form error (e.g. duplicate code) over passive widgets
    const isCaptcha = mentionsCaptcha || (!joined && hasCaptchaNode);
    return { isCaptcha, message: joined };
}

function extractCodeforcesRowCompiler(row, fallback = '') {
    if (!row) return fallback;
    const tds = row.querySelectorAll('td');
    // Standard CF status table columns: #, When, Who, Problem, Lang, Verdict, Time, Memory
    if (tds.length >= 6) {
        const langTxt = collapseText(tds[4]?.textContent || '');
        if (langTxt && !/^\d/.test(langTxt) && !/\b(?:ms|kb|mb)\b/i.test(langTxt)) {
            return langTxt;
        }
    }
    return fallback;
}

function extractCodeforcesVerdict(doc, pending) {
    const lockedId = Number(pending?.remote_run_id || 0);
    const minSubId = Number(pending?.prev_top_sub_id || 0);
    const problemIndex = String(pending?.url_data?.problem_index || '').toUpperCase();
    const kind = pending?.kind || (pending?.url_data?.is_gym ? 'gym' : 'contest');
    const contestId = String(pending?.url_data?.contest_id || '');
    const rows = Array.from(doc.querySelectorAll('tr[data-submission-id]'));

    let bestRow = null;
    let bestId = -1;

    if (lockedId > 0) {
        for (const row of rows) {
            if (Number(row.getAttribute('data-submission-id')) === lockedId) {
                bestRow = row;
                bestId = lockedId;
                break;
            }
        }
    }

    if (!bestRow && lockedId <= 0) {
        for (const row of rows) {
            const subId = Number(row.getAttribute('data-submission-id'));
            if (!Number.isFinite(subId) || subId <= minSubId) continue;

            if (problemIndex) {
                const probLink = row.querySelector('a[href*="/problem/"]');
                if (probLink) {
                    const href = probLink.getAttribute('href') || '';
                    const m = href.match(/\/problem\/([a-zA-Z0-9]+)/i);
                    if (m && m[1].toUpperCase() !== problemIndex) continue;
                }
            }

            if (subId > bestId) {
                bestId = subId;
                bestRow = row;
            }
        }
    }

    if (!bestRow) return { status: 'pending', text: 'Waiting for submission row...' };

    const cell = bestRow.querySelector('td.status-cell, .status-cell');
    const wrapper = (cell && cell.querySelector('.submissionVerdictWrapper')) || bestRow.querySelector('.submissionVerdictWrapper') || cell;
    const waitingAttr = ((wrapper && wrapper.getAttribute('waiting')) || (cell && cell.getAttribute('waiting')) || '').toLowerCase() === 'true';
    const hasWaitingClass = Boolean(bestRow.querySelector('.verdict-waiting'));
    const verdictEl = bestRow.querySelector('.verdict-accepted, .verdict-rejected, .verdict-waiting') || wrapper || bestRow;
    const text = collapseText(verdictEl?.textContent || cell?.textContent || '');
    const compilerLabel = extractCodeforcesRowCompiler(bestRow, pending?.compiler_label || '');

    const submissionUrl = contestId
        ? `https://codeforces.com/${kind}/${contestId}/submission/${bestId}`
        : '';

    if (waitingAttr || hasWaitingClass || isPendingText(text)) {
        return {
            status: 'pending',
            remote_run_id: String(bestId),
            submission_url: submissionUrl,
            compiler_label: compilerLabel,
            text
        };
    }

    const rawSubVerdict = String(
        wrapper?.getAttribute?.('submissionverdict') || cell?.getAttribute?.('submissionverdict') || ''
    ).toUpperCase();
    const hasAcceptedClass = Boolean(bestRow.querySelector('.verdict-accepted'));
    const isPretest = /pretests?\s+(?:passed|ok)/i.test(text);
    const isSemanticAc = !isPretest && (rawSubVerdict === 'OK' || hasAcceptedClass);

    const runtime = collapseText(bestRow.querySelector('td.time-consumed-cell')?.textContent || '').replace(/\s+/g, '');
    const memory = collapseText(bestRow.querySelector('td.memory-consumed-cell')?.textContent || '').replace(/\s+/g, '');

    return {
        status: 'done',
        verdict: isSemanticAc ? 'Accepted' : text,
        is_ac: isSemanticAc,
        remote_run_id: String(bestId),
        submission_url: submissionUrl,
        runtime,
        memory,
        compiler_label: compilerLabel
    };
}

function shortVerdictCode(raw) {
    const up = collapseText(raw).toUpperCase();
    if (up.includes('ACCEPTED')) return 'AC';
    if (up.includes('WRONG ANSWER')) return 'WA';
    if (up.includes('TIME LIMIT')) return 'TLE';
    if (up.includes('MEMORY LIMIT')) return 'MLE';
    if (up.includes('RUNTIME ERROR')) return 'RE';
    if (up.includes('OUTPUT LIMIT')) return 'OLE';
    if (up.includes('COMPILE ERROR')) return 'CE';
    return collapseText(raw);
}

function parseCsesTestTable(doc) {
    let total = 0;
    let passed = 0;
    let firstFail = null;
    let maxMs = null;

    const rows = doc.querySelectorAll('table tr');
    for (const row of rows) {
        const cells = row.querySelectorAll('td, th');
        if (cells.length < 2) continue;
        const firstCol = collapseText(cells[0].textContent);
        const mTest = firstCol.match(/^#?(\d+)$/);
        if (!mTest) continue;

        const rowCells = Array.from(cells).map(c => collapseText(c.textContent));
        const verdictCell = rowCells.slice(1).find(txt =>
            /\b(accepted|wrong answer|time limit exceeded|memory limit exceeded|runtime error|output limit exceeded)\b/i.test(txt)
        );
        if (!verdictCell) continue;

        total += 1;
        if (/^accepted$/i.test(verdictCell)) {
            passed += 1;
        } else if (!firstFail) {
            firstFail = { num: mTest[1], short: shortVerdictCode(verdictCell) };
        }

        for (const cellTxt of rowCells.slice(1)) {
            const tm = cellTxt.match(/([0-9]+(?:\.[0-9]+)?)\s*s\b/i);
            if (tm) {
                const ms = Math.round(parseFloat(tm[1]) * 1000);
                if (maxMs === null || ms > maxMs) maxMs = ms;
            }
        }
    }

    return { total, passed, firstFail, maxMs };
}

function extractCsesVerdict(doc, pending) {
    let statusVal = '';
    let resultVal = '';
    let timeVal = '';
    let memVal = '';

    const rows = doc.querySelectorAll('.summary-table tr, table tr');
    for (const row of rows) {
        const cells = row.querySelectorAll('th, td');
        if (cells.length < 2) continue;
        const label = collapseText(cells[0].textContent).replace(/:$/, '').toLowerCase();
        const val = collapseText(cells[1].textContent);
        if (label === 'status') statusVal = val;
        else if (label === 'result' || label === 'verdict') resultVal = val;
        else if (label === 'time') timeVal = val;
        else if (label === 'memory') memVal = val;
    }

    const resultUrl = pending?.result_url || '';
    const idMatch = resultUrl.match(/\/problemset\/result\/(\d+)/i);
    const remoteRunId = idMatch ? idMatch[1] : '';

    const isReady = /\bready\b/i.test(statusVal);
    if (statusVal && !isReady) {
        return {
            status: 'pending',
            remote_run_id: remoteRunId,
            submission_url: resultUrl,
            compiler_label: pending?.compiler_label || '',
            text: statusVal
        };
    }

    if (resultVal && !isPendingText(resultVal)) {
        const compileErrEl = doc.querySelector('.compile-err');
        const testsInfo = parseCsesTestTable(doc);
        const isSemanticAc = /^accepted$/i.test(resultVal) || (testsInfo.total > 0 && testsInfo.passed === testsInfo.total && !testsInfo.firstFail);
        let detail = '';

        if (/compil/i.test(resultVal) && compileErrEl) {
            detail = extractConciseCompileError(compileErrEl.textContent || '');
        } else if (testsInfo.total > 0 && !isSemanticAc) {
            const failTxt = testsInfo.firstFail
                ? ` (first fail: #${testsInfo.firstFail.num} ${testsInfo.firstFail.short})`
                : '';
            detail = `${testsInfo.passed}/${testsInfo.total} tests passed${failTxt}`;
        }

        let runtime = '';
        if (timeVal && /([0-9]+)/.test(timeVal)) {
            runtime = timeVal;
        } else if (testsInfo.maxMs !== null) {
            runtime = `${testsInfo.maxMs}ms`;
        }

        return {
            status: 'done',
            verdict: isSemanticAc ? 'Accepted' : resultVal,
            is_ac: isSemanticAc,
            detail,
            runtime,
            memory: memVal || '',
            remote_run_id: remoteRunId,
            submission_url: resultUrl,
            compiler_label: pending?.compiler_label || ''
        };
    }

    if (isReady) {
        const compileErrEl = doc.querySelector('.compile-err');
        const bodyText = collapseText(doc.querySelector('.content')?.textContent || '');
        if (compileErrEl || /compiler output|compile error/i.test(bodyText)) {
            return {
                status: 'done',
                verdict: 'Compile error',
                detail: extractConciseCompileError(compileErrEl?.textContent || ''),
                remote_run_id: remoteRunId,
                submission_url: resultUrl,
                compiler_label: pending?.compiler_label || ''
            };
        }
    }

    return {
        status: 'pending',
        remote_run_id: remoteRunId,
        submission_url: resultUrl,
        compiler_label: pending?.compiler_label || '',
        text: statusVal || resultVal || 'Waiting for CSES result'
    };
}

function getTopTophSubmissionId(doc) {
    let maxId = 0;
    const rows = doc.querySelectorAll('tr[id^="trSubmission"]');
    for (const row of rows) {
        const m = (row.id || '').match(/^trSubmission(\d+)$/);
        if (m) {
            const id = Number(m[1]);
            if (Number.isFinite(id) && id > maxId) maxId = id;
        }
    }
    return maxId;
}

function getTophPageContext(doc) {
    const probLink = doc.querySelector('a[href*="/submissions/filter?problem="]');
    const probHref = probLink?.getAttribute('href') || '';
    const probMatch = probHref.match(/[?&]problem=([a-zA-Z0-9]+)/);
    const problemId = probMatch ? probMatch[1] : '';

    let accountId = '';
    const scripts = doc.querySelectorAll('script:not([src])');
    for (const script of scripts) {
        const text = script.textContent || '';
        const m = text.match(/\baccountId\s*:\s*(?:["']([a-zA-Z0-9]+)["']|null)/);
        if (m && m[1]) {
            accountId = m[1];
            break;
        }
    }

    let handle = '';
    const navLink = doc.querySelector('nav a[href^="/u/"], header a[href^="/u/"]');
    if (navLink) {
        const m = (navLink.getAttribute('href') || '').match(/^\/u\/([^/?#]+)/);
        if (m) handle = m[1];
    }

    return {
        problemId,
        accountId,
        handle,
        prevTopSubId: getTopTophSubmissionId(doc)
    };
}

function _extractTophMetrics(container) {
    const raw = collapseText(container?.textContent || '');
    const rtMatch = raw.match(/\b(\d+(?:\.\d+)?\s*(?:ms|s))\b/i);
    const memMatch = raw.match(/\b(\d+(?:\.\d+)?\s*(?:kB|KB|MB))\b/i);
    return {
        runtime: rtMatch ? rtMatch[1].replace(/\s+/g, '') : '',
        memory: memMatch ? memMatch[1].replace(/\s+/g, '') : ''
    };
}

function extractTophVerdict(doc, pending, currentUrl = '') {
    const urlStr = String(currentUrl || pending?.submission_url || '');
    const sMatch = urlStr.match(/\/s\/([a-zA-Z0-9]+)/);

    if (sMatch) {
        const verdictEl = doc.querySelector('.panel [class*="text-verdict-"], .panel [class*="bg-verdict-"], [class*="text-verdict-"], [class*="bg-verdict-"]');
        const text = collapseText(verdictEl?.textContent || '');
        const subUrl = urlStr;
        if (!text || isPendingText(text)) {
            return {
                status: 'pending',
                remote_run_id: sMatch[1],
                submission_url: subUrl,
                compiler_label: pending?.compiler_label || '',
                text
            };
        }
        const elClass = String(verdictEl?.className || verdictEl?.getAttribute?.('class') || '');
        const isSemanticAc = /\b(?:text|bg)-verdict-ac\b/i.test(elClass);
        const metrics = _extractTophMetrics(verdictEl?.closest('.panel, tr') || doc.body);
        return {
            status: 'done',
            verdict: isSemanticAc ? 'Accepted' : text,
            is_ac: isSemanticAc,
            remote_run_id: sMatch[1],
            submission_url: subUrl,
            runtime: metrics.runtime,
            memory: metrics.memory,
            compiler_label: pending?.compiler_label || ''
        };
    }

    const minSubId = Number(pending?.prev_top_sub_id || 0);
    const hasBaseline = Boolean(pending?.has_baseline);
    const submittedEpoch = Number(pending?.submitted_epoch_sec || 0);
    const expectedHandle = String(pending?.handle || '').toLowerCase();
    const rows = Array.from(doc.querySelectorAll('tr[id^="trSubmission"]'));

    let bestRow = null;
    let bestId = -1;

    for (const row of rows) {
        const m = (row.id || '').match(/^trSubmission(\d+)$/);
        if (!m) continue;
        const subId = Number(m[1]);
        if (!Number.isFinite(subId) || subId <= minSubId) continue;

        if (expectedHandle) {
            const authorEl = row.querySelector('a[href^="/u/"]');
            if (authorEl) {
                const authorHref = (authorEl.getAttribute('href') || '').toLowerCase();
                if (!authorHref.endsWith(`/u/${expectedHandle}`)) continue;
            }
        }

        if (!hasBaseline && submittedEpoch > 0) {
            const tsEl = row.querySelector('.timestamp[data-timestamp]');
            const rowTs = Number(tsEl?.getAttribute('data-timestamp') || 0);
            if (rowTs > 0 && rowTs < submittedEpoch - 30) continue;
        }

        if (subId > bestId) {
            bestId = subId;
            bestRow = row;
        }
    }

    if (!bestRow) return { status: 'pending', text: 'Waiting for Toph submission row' };

    const subUrl = `https://toph.co/s/${bestId}`;
    const verdictSpan = bestRow.querySelector('[class*="text-verdict-"], [class*="bg-verdict-"]');
    const cells = bestRow.querySelectorAll('td');
    const lastCell = cells.length ? cells[cells.length - 1] : null;
    const text = collapseText(verdictSpan?.textContent || lastCell?.textContent || '');

    if (!verdictSpan || !text || isPendingText(text)) {
        return {
            status: 'pending',
            remote_run_id: String(bestId),
            submission_url: subUrl,
            compiler_label: pending?.compiler_label || '',
            text
        };
    }

    const spanClass = String(verdictSpan?.className || verdictSpan?.getAttribute?.('class') || '');
    const isSemanticAc = /\b(?:text|bg)-verdict-ac\b/i.test(spanClass);
    const metrics = _extractTophMetrics(bestRow);
    return {
        status: 'done',
        verdict: isSemanticAc ? 'Accepted' : text,
        is_ac: isSemanticAc,
        remote_run_id: String(bestId),
        submission_url: subUrl,
        runtime: metrics.runtime,
        memory: metrics.memory,
        compiler_label: pending?.compiler_label || ''
    };
}

function extractVjudgeVerdict(data, pending) {
    if (!data || typeof data !== 'object') {
        return { status: 'pending', text: 'Waiting for VJudge response...' };
    }
    if (data.error) {
        const errText = stringifyAdditionalInfo(data.error)
            || (typeof data.error === 'string' ? data.error : 'VJudge error');
        return { status: 'error', error: errText };
    }

    const statusText = collapseText(data.status || '');
    const isStillProcessing =
        data.processing === true ||
        data.refreshing === true ||
        data.statusType === 2 ||
        !statusText ||
        isPendingText(statusText);

    const runId = String(data.runId || pending?.run_id || '');
    const submissionUrl = runId ? `https://vjudge.net/solution/${runId}` : '';

    if (isStillProcessing) {
        return {
            status: 'pending',
            remote_run_id: runId,
            submission_url: submissionUrl,
            compiler_label: pending?.compiler_label || '',
            text: statusText || 'Pending...'
        };
    }

    const hasRuntime = typeof data.runtime === 'number' && data.runtime >= 0;
    const hasMemory = typeof data.memory === 'number' && data.memory > 0;
    const isSemanticAc = data.statusType === 0 || String(data.statusCanonical || '').toUpperCase() === 'AC';
    const isAc = isSemanticAc || /\baccepted\b/i.test(statusText);
    const detail = (!isAc && data.additionalInfo) ? extractConciseCompileError(data.additionalInfo) : '';

    return {
        status: 'done',
        verdict: isSemanticAc ? 'Accepted' : statusText,
        is_ac: isSemanticAc,
        remote_run_id: runId,
        submission_url: submissionUrl,
        runtime: hasRuntime ? `${data.runtime}ms` : '',
        memory: hasMemory ? `${data.memory}kB` : '',
        detail,
        compiler_label: pending?.compiler_label || ''
    };
}

function pendingMatchesLocation(pending, urlObj) {
    if (!pending || !urlObj) return false;
    const host = urlObj.hostname.toLowerCase();
    const path = urlObj.pathname;

    if (pending.platform === 'codeforces' && host === 'codeforces.com') {
        const kind = pending.kind || (pending.url_data?.is_gym ? 'gym' : 'contest');
        const cid = pending.url_data?.contest_id;
        return Boolean(
            (cid && path.startsWith(`/${kind}/${cid}/`)) ||
            path.startsWith('/problemset/status')
        );
    }

    if (pending.platform === 'cses' && host === 'cses.fi') {
        if (pending.result_url) {
            try {
                return path === new URL(pending.result_url).pathname;
            } catch (e) {}
        }
        return path.startsWith('/problemset/result/');
    }

    if (pending.platform === 'toph' && host === 'toph.co') {
        const slug = pending.url_data?.problem_slug;
        if (pending.submission_url) {
            try {
                if (path === new URL(pending.submission_url).pathname) return true;
            } catch (e) {}
        }
        return Boolean(slug && path === `/p/${slug}`) || path.startsWith('/s/');
    }

    if (pending.platform === 'vjudge' && host === 'vjudge.net') {
        if (pending.run_id && path === `/solution/${pending.run_id}`) return true;
        if (pending.challenge_waiting && /^\/solution\/\d+/.test(path)) return true;
        if (pending.url_data?.type === 'contest' && path.startsWith(`/contest/${pending.url_data.contest_id}`)) return true;
        if (pending.url_data?.type === 'problem' && path.startsWith(`/problem/${pending.url_data.id}`)) return true;
    }

    if (pending.platform === 'lightoj' && host === 'lightoj.com') {
        if (pending.remote_run_id && path === `/submission/${pending.remote_run_id}`) return true;
        if (pending.url_data?.problem_slug && path.startsWith(`/problem/${pending.url_data.problem_slug}`)) return true;
    }

    if (pending.platform === 'atcoder' && host === 'atcoder.jp') {
        const cid = pending.url_data?.contest_id;
        if (cid && path.startsWith(`/contests/${cid}/submissions`)) return true;
    }

    if (pending.platform === 'dmoj' && host === 'dmoj.ca') {
        if (pending.remote_run_id && path === `/submission/${pending.remote_run_id}`) return true;
        return /^\/submission\/\d+/.test(path);
    }

    if (pending.platform === 'spoj' && (host === 'spoj.com' || host === 'www.spoj.com')) {
        if (path.startsWith('/status/')) return true;
    }

    return false;
}

async function maybeFetchCodeforcesCeDetail(subUrl) {
    if (!subUrl) return '';
    try {
        const resp = await fetch(subUrl, { credentials: 'same-origin' });
        if (!resp.ok) return '';
        const doc = parseHtmlDocument(await resp.text());
        const pre = doc.querySelector('.judgement-protocol pre, pre.prettyprint, .compile-error, pre');
        if (!pre) return '';
        return extractConciseCompileError(pre.textContent || '');
    } catch (e) {
        return '';
    }
}

async function pollUntilSettled(pending, checkFn, baseIntervalMs = 1000) {
    if (!pending?.submission_id || activePollIds.has(pending.submission_id)) return;
    activePollIds.add(pending.submission_id);

    const startedAt = Date.now();
    const hardDeadline = startedAt + POLL_HARD_MAX_MS;
    let lastProgressAt = startedAt;
    let lastReportedKey = '';
    let consecutiveErrors = 0;

    try {
        while (Date.now() < hardDeadline && (Date.now() - lastProgressAt) < POLL_STALL_TIMEOUT_MS) {
            let res = null;
            try {
                res = await checkFn();
                consecutiveErrors = 0;
            } catch (err) {
                consecutiveErrors += 1;
                console.warn(`Transient poll error (${consecutiveErrors}):`, err);
                await sleep(Math.min(5000, baseIntervalMs * (1 + consecutiveErrors)));
                continue;
            }

            if (res && res.status === 'done') {
                if (pending.platform === 'codeforces' && /compil/i.test(res.verdict || '') && !res.detail && res.submission_url) {
                    res.detail = await maybeFetchCodeforcesCeDetail(res.submission_url);
                }
                await postVerdictToLocal(pending, res);
                return;
            }

            if (res && res.status === 'error') {
                await postVerdictToLocal(pending, {
                    verdict: 'SUBMIT FAILED',
                    detail: collapseText(res.error),
                    submission_url: res.submission_url || pending.submission_url || '',
                    remote_run_id: res.remote_run_id || pending.remote_run_id || '',
                    compiler_label: pending.compiler_label || '',
                    pre_submit: !pending.remote_run_id && !res.remote_run_id
                });
                return;
            }

            if (res && res.status === 'pending') {
                if (res.remote_run_id && !pending.remote_run_id) {
                    pending.remote_run_id = String(res.remote_run_id);
                    if (res.compiler_label) pending.compiler_label = res.compiler_label;
                    await savePendingSubmission(pending);
                }
                const statusText = collapseText(res.text || 'Pending...');
                const compilerLabel = collapseText(res.compiler_label || pending.compiler_label || '');
                const key = `${statusText}|${res.remote_run_id || ''}|${res.submission_url || ''}|${compilerLabel}`;
                if (key !== lastReportedKey) {
                    lastReportedKey = key;
                    lastProgressAt = Date.now();
                    postStatusToLocal(pending, {
                        status_text: statusText,
                        compiler_label: compilerLabel,
                        remote_run_id: res.remote_run_id || '',
                        submission_url: res.submission_url || '',
                        submitted: Boolean(res.remote_run_id || res.submission_url)
                    });
                }
            }

            // Adaptive polling interval prevents hammering OJ on long judging queues
            const elapsedMs = Date.now() - startedAt;
            const delayMs = elapsedMs > 90_000 ? 2500 : (elapsedMs > 30_000 ? 1500 : baseIntervalMs);
            await sleep(delayMs);
        }
    } finally {
        activePollIds.delete(pending.submission_id);
    }
}

async function startTrackingPendingItem(pending, skipDomFirst = false) {
    if (pending.challenge_waiting) {
        pending.challenge_waiting = false;
        await notifyBackground({
            type: 'cp_submit_clear_action',
            submission_id: pending.submission_id,
            port: pending.verdict_port || 12346
        });
        await savePendingSubmission(pending);
    }

    if (pending.platform === 'vjudge' && !pending.run_id) {
        const mSol = window.location.pathname.match(/^\/solution\/(\d+)/);
        if (mSol) {
            pending.run_id = mSol[1];
            await savePendingSubmission(pending);
        }
    }

    if (pending.platform === 'vjudge' && pending.run_id) {
        return pollUntilSettled(pending, async () => {
            const resp = await fetch(`https://vjudge.net/solution/data/${pending.run_id}`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                    'X-Requested-With': 'XMLHttpRequest'
                },
                body: 'showCode=false',
                credentials: 'same-origin'
            });
            if (!resp.ok) return { status: 'pending' };
            const data = await resp.json();
            return extractVjudgeVerdict(data, pending);
        }, 900);
    }

    if (pending.platform === 'cses') {
        let first = !skipDomFirst;
        const targetUrl = pending.result_url || window.location.href;
        return pollUntilSettled(pending, async () => {
            let doc = document;
            if (!first || (pending.result_url && window.location.pathname !== new URL(targetUrl).pathname)) {
                const resp = await fetch(targetUrl, { credentials: 'same-origin' });
                if (!resp.ok) return { status: 'pending' };
                doc = parseHtmlDocument(await resp.text());
            }
            first = false;
            return extractCsesVerdict(doc, pending);
        }, 1000);
    }

    if (pending.platform === 'codeforces') {
        let first = !skipDomFirst;
        const pollUrl = pending.poll_url || window.location.href;
        return pollUntilSettled(pending, async () => {
            let doc = document;
            if (!first) {
                const resp = await fetch(pollUrl, { credentials: 'same-origin' });
                if (!resp.ok) return { status: 'pending' };
                doc = parseHtmlDocument(await resp.text());
            }
            first = false;
            return extractCodeforcesVerdict(doc, pending);
        }, 1000);
    }

    if (pending.platform === 'toph') {
        let first = !skipDomFirst;
        return pollUntilSettled(pending, async () => {
            if (first && window.location.pathname.startsWith('/s/')) {
                first = false;
                return extractTophVerdict(document, pending, window.location.href);
            }
            first = false;

            if (pending.submission_url && pending.submission_url.includes('/s/')) {
                const resp = await fetch(pending.submission_url, { credentials: 'same-origin' });
                if (!resp.ok) return { status: 'pending' };
                return extractTophVerdict(parseHtmlDocument(await resp.text()), pending, resp.url || pending.submission_url);
            }

            if (pending.problem_id) {
                const qs = new URLSearchParams({ problem: pending.problem_id });
                if (pending.account_id) qs.set('author', pending.account_id);
                const filterUrl = `https://toph.co/submissions/filter?${qs.toString()}`;
                const resp = await fetch(filterUrl, { credentials: 'same-origin' });
                if (resp.ok) {
                    const res = extractTophVerdict(parseHtmlDocument(await resp.text()), pending, filterUrl);
                    if (res.status === 'done' || res.remote_run_id) return res;
                }
            }

            const resp = await fetch(window.location.href, { credentials: 'same-origin' });
            if (!resp.ok) return { status: 'pending' };
            return extractTophVerdict(parseHtmlDocument(await resp.text()), pending, window.location.href);
        }, 1000);
    }

    if (pending.platform === 'lightoj' && pending.remote_run_id) {
        return pollUntilSettled(pending, async () => {
            const resp = await fetch(`https://lightoj.com/api/v1/submission/${pending.remote_run_id}`, {
                method: 'GET',
                headers: { Accept: 'application/json' },
                credentials: 'same-origin'
            });
            if (!resp.ok) return { status: 'pending' };
            const data = await resp.json();
            return extractLightojVerdict(data, pending);
        }, 1000);
    }

    if (pending.platform === 'atcoder') {
        let first = !skipDomFirst;
        const contestId = pending.url_data?.contest_id || '';
        const pollUrl = pending.poll_url || `https://atcoder.jp/contests/${contestId}/submissions/me`;
        return pollUntilSettled(pending, async () => {
            let doc = document;
            if (!first) {
                const resp = await fetch(pollUrl, { credentials: 'same-origin' });
                if (!resp.ok) return { status: 'pending' };
                doc = parseHtmlDocument(await resp.text());
            }
            first = false;
            const res = extractAtcoderVerdict(doc, pending);
            if (res.status === 'done' && /\bCE\b|compil/i.test(res.verdict || '') && !res.detail && res.submission_url) {
                res.detail = await maybeFetchAtcoderCeDetail(res.submission_url);
            }
            return res;
        }, 1000);
    }

    if (pending.platform === 'dmoj' && pending.remote_run_id) {
        let first = !skipDomFirst;
        const targetUrl = pending.submission_url || `https://dmoj.ca/submission/${pending.remote_run_id}`;
        return pollUntilSettled(pending, async () => {
            let doc = document;
            if (!first || window.location.pathname !== `/submission/${pending.remote_run_id}`) {
                const resp = await fetch(targetUrl, { credentials: 'same-origin' });
                if (!resp.ok) return { status: 'pending' };
                doc = parseHtmlDocument(await resp.text());
            }
            first = false;
            return extractDmojVerdict(doc, pending);
        }, 1000);
    }

    if (pending.platform === 'spoj') {
        let first = !skipDomFirst;
        const code = pending.url_data?.problem_code || '';
        const pollUrl = pending.poll_url || (pending.handle
            ? `https://www.spoj.com/status/${code},${pending.handle}/`
            : `https://www.spoj.com/status/${code}/`);
        return pollUntilSettled(pending, async () => {
            let doc = document;
            if (!first || !window.location.pathname.startsWith('/status/')) {
                const resp = await fetch(pollUrl, { credentials: 'same-origin' });
                if (!resp.ok) return { status: 'pending' };
                doc = parseHtmlDocument(await resp.text());
            }
            first = false;
            return extractSpojVerdict(doc, pending);
        }, 1200);
    }
}

async function trackPendingOnCurrentPage() {
    const list = await readPendingList();
    if (!list.length) return;
    const currentUrl = new URL(window.location.href);
    const matching = list.filter(item => pendingMatchesLocation(item, currentUrl));
    for (const item of matching) {
        startTrackingPendingItem(item);
    }
}

async function acquireJobPayload(cpSid, cpPort) {
    const bgResp = await notifyBackground({
        type: 'cp_submit_get_payload',
        submission_id: cpSid || '',
        port: cpPort
    });
    if (bgResp && bgResp.payload) {
        return { payload: bgResp.payload, source: 'background' };
    }

    try {
        const qs = new URLSearchParams({ peek: '1' });
        if (cpSid) qs.set('id', cpSid);
        const resp = await fetch(`http://127.0.0.1:${cpPort}/job?${qs.toString()}`);
        if (resp.ok) {
            const data = await resp.json();
            if (data && data.payload) {
                return { payload: data.payload, source: 'daemon_job' };
            }
        }
    } catch (e) {}

    return null;
}

async function initCpSubmitBridge() {
    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get('cli_submit') !== 'true') {
        await trackPendingOnCurrentPage();
        return;
    }

    const cpSid = urlParams.get('cp_sid') || '';
    const cpPort = Number(urlParams.get('cp_port')) || 12346;

    // Check Cloudflare / anti-bot interstitial BEFORE touching job payload
    if (isCloudflareOrCaptchaPage(document)) {
        if (cpSid) {
            await postStatusToLocal(
                { submission_id: cpSid, verdict_port: cpPort },
                {
                    status_text: 'Cloudflare / captcha verification needed in browser (tab left open)',
                    action_required: true
                }
            );
            await notifyBackground({
                type: 'cp_submit_action_required',
                submission_id: cpSid,
                port: cpPort
            });
        }
        return;
    }

    try {
        const acquired = await acquireJobPayload(cpSid, cpPort);
        const payload = acquired?.payload;
        if (!payload || !payload.code) return;

        await notifyBackground({
            type: 'cp_submit_clear_action',
            submission_id: payload.submission_id,
            port: payload.verdict_port || cpPort
        });

        if (payload.platform === 'codeforces') {
            await submitCodeforces(payload);
        } else if (payload.platform === 'cses') {
            await submitCses(payload);
        } else if (payload.platform === 'toph') {
            await submitToph(payload);
        } else if (payload.platform === 'vjudge') {
            await submitVjudge(payload);
        } else if (payload.platform === 'lightoj') {
            await submitLightoj(payload);
        } else if (payload.platform === 'atcoder') {
            await submitAtcoder(payload);
        } else if (payload.platform === 'dmoj') {
            await submitDmoj(payload);
        } else if (payload.platform === 'spoj') {
            await submitSpoj(payload);
        } else {
            console.error('Unknown platform:', payload.platform);
        }
    } catch (err) {
        console.error('CLI Bridge Error:', err);
    }
}

function makeBasePendingRecord(payload, extra = {}) {
    return {
        submission_id: payload.submission_id,
        timestamp: payload.timestamp,
        file: payload.file,
        platform: payload.platform,
        url_data: payload.url_data,
        verdict_port: payload.verdict_port || 12346,
        compiler_label: payload.compiler_label || '',
        created_at: Date.now(),
        ...extra
    };
}

async function triggerLoginRedirect(payload, platformName, loginUrl) {
    const port = Number(payload.verdict_port) || 12346;
    await notifyBackground({
        type: 'cp_submit_login_required',
        submission_id: payload.submission_id,
        port,
        target_url: window.location.href,
        host: window.location.hostname.toLowerCase()
    });
    await postStatusToLocal(payload, {
        status_text: `Login required on ${platformName} — log in in browser to auto-submit`,
        action_required: true
    });
    window.location.href = loginUrl;
}

async function submitCodeforces(payload) {
    const compilerLabel = resolveSelectedOptionText(
        document,
        ['select[name="programTypeId"]'],
        payload.compiler_id
    ) || CF_COMPILER_NAMES[String(payload.compiler_id)] || `Compiler (${payload.compiler_id})`;
    payload.compiler_label = compilerLabel;

    const csrfToken = document.querySelector('meta[name="X-Csrf-Token"]')?.content;
    if (!isCodeforcesLoggedIn(document) || !csrfToken) {
        const back = encodeURIComponent(window.location.pathname + window.location.search);
        await triggerLoginRedirect(payload, 'Codeforces', `https://codeforces.com/enter?back=${back}`);
        return;
    }

    await postStatusToLocal(payload, {
        status_text: 'Submitting to Codeforces...',
        compiler_label: compilerLabel,
        action_required: false
    });

    const kind = payload.url_data.is_gym ? 'gym' : 'contest';
    const prevTopSubId = getTopCodeforcesSubmissionId(document);

    const formData = new URLSearchParams();
    formData.append('csrf_token', csrfToken);
    formData.append('action', 'submitSolutionFormSubmitted');
    formData.append('submittedProblemIndex', payload.url_data.problem_index);
    formData.append('programTypeId', payload.compiler_id);
    formData.append('source', payload.code);
    formData.append('tabSize', '4');
    formData.append('sourceFile', '');

    const submitUrl = `https://codeforces.com/${kind}/${payload.url_data.contest_id}/submit`;
    let submitResponse;
    try {
        submitResponse = await fetch(submitUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formData.toString(),
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting Codeforces'),
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (isLoginUrl(submitResponse.url)) {
        const back = encodeURIComponent(window.location.pathname + window.location.search);
        await triggerLoginRedirect(payload, 'Codeforces', `https://codeforces.com/enter?back=${back}`);
        return;
    }

    const respHtml = await submitResponse.text();
    const respDoc = parseHtmlDocument(respHtml);
    let respPath = '';
    try {
        respPath = new URL(submitResponse.url).pathname;
    } catch (e) {}

    if (!submitResponse.ok) {
        if (isCloudflareOrCaptchaPage(respDoc)) {
            await notifyBackground({
                type: 'cp_submit_action_required',
                submission_id: payload.submission_id,
                port: payload.verdict_port || 12346
            });
            await postStatusToLocal(payload, {
                status_text: 'Cloudflare verification needed on Codeforces (tab left open)',
                compiler_label: compilerLabel,
                action_required: true
            });
            window.location.href = submitUrl;
            return;
        }
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `HTTP ${submitResponse.status} from Codeforces`,
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (respPath.includes('/submit')) {
        const errInfo = extractCodeforcesSubmitError(respDoc);
        if (errInfo.message && !errInfo.isCaptcha) {
            await postVerdictToLocal(makeBasePendingRecord(payload), {
                verdict: 'SUBMIT FAILED',
                detail: errInfo.message,
                compiler_label: compilerLabel,
                pre_submit: true
            });
            return;
        }
        if (isCloudflareOrCaptchaPage(respDoc) || errInfo.isCaptcha) {
            await notifyBackground({
                type: 'cp_submit_action_required',
                submission_id: payload.submission_id,
                port: payload.verdict_port || 12346
            });
            await postStatusToLocal(payload, {
                status_text: 'Captcha verification needed on Codeforces (tab left open)',
                compiler_label: compilerLabel,
                action_required: true
            });
            await savePendingSubmission(makeBasePendingRecord(payload, {
                kind,
                prev_top_sub_id: prevTopSubId,
                poll_url: `${window.location.origin}${window.location.pathname}`,
                challenge_waiting: true
            }));
            window.location.href = submitUrl;
            return;
        }
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: 'Rejected by Codeforces submit form',
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (!/\/(?:my|status)\b/i.test(respPath)) {
        if (!isCodeforcesLoggedIn(respDoc)) {
            const back = encodeURIComponent(window.location.pathname + window.location.search);
            await triggerLoginRedirect(payload, 'Codeforces', `https://codeforces.com/enter?back=${back}`);
            return;
        }
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `Unexpected redirect to ${respPath || submitResponse.url}`,
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    // Submission confirmed accepted by Codeforces!
    await markJobSubmitted(payload);
    stripCliQueryParams();

    const pollUrl = `${window.location.origin}${window.location.pathname}`;
    const probePending = makeBasePendingRecord(payload, {
        kind,
        prev_top_sub_id: prevTopSubId,
        poll_url: pollUrl
    });

    const initial = extractCodeforcesVerdict(respDoc, probePending);
    if (initial.compiler_label) probePending.compiler_label = initial.compiler_label;
    if (initial.remote_run_id) probePending.remote_run_id = initial.remote_run_id;

    if (initial.status === 'done') {
        if (/compil/i.test(initial.verdict || '') && !initial.detail && initial.submission_url) {
            initial.detail = await maybeFetchCodeforcesCeDetail(initial.submission_url);
        }
        await postVerdictToLocal(probePending, initial);
        return;
    }

    await savePendingSubmission(probePending);
    await postStatusToLocal(probePending, {
        status_text: initial.text || 'Submitted, awaiting run ID...',
        remote_run_id: initial.remote_run_id || '',
        submission_url: initial.submission_url || '',
        compiler_label: probePending.compiler_label,
        submitted: true,
        action_required: false
    });
    startTrackingPendingItem(probePending, true);
}

async function submitCses(payload) {
    const langName = resolveSelectedOptionText(document, ['select[name="lang"]', '#lang'], payload.compiler_id) || String(payload.compiler_id);
    const optionSelect = document.querySelector('select[name="option"]');
    let optionValue = '';
    if (optionSelect && optionSelect.options && optionSelect.options.length > 0) {
        const selected = optionSelect.selectedOptions?.[0] || optionSelect.options[0];
        optionValue = selected?.value || '';
    }
    const stdOption = resolveSelectedOptionText(document, ['select[name="option"]']);
    const compilerLabel = stdOption ? `${langName} (${stdOption})` : langName;
    payload.compiler_label = compilerLabel;

    const csrfTokenInput = document.querySelector('input[name="csrf_token"]');
    if (!csrfTokenInput) {
        await triggerLoginRedirect(payload, 'CSES', 'https://cses.fi/login');
        return;
    }

    await postStatusToLocal(payload, {
        status_text: 'Submitting to CSES...',
        compiler_label: compilerLabel,
        action_required: false
    });

    const formData = new FormData();
    formData.append('csrf_token', csrfTokenInput.value);
    formData.append('task', payload.url_data.task_id);
    const blob = new Blob([payload.code], { type: 'text/plain' });
    formData.append('file', blob, payload.file || 'solution.cpp');
    formData.append('lang', payload.compiler_id);
    formData.append('option', optionValue);
    formData.append('type', 'course');
    formData.append('target', 'problemset');

    const submitUrl = 'https://cses.fi/course/send.php';
    let submitResponse;
    try {
        submitResponse = await fetch(submitUrl, {
            method: 'POST',
            body: formData,
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting CSES'),
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (isLoginUrl(submitResponse.url)) {
        await triggerLoginRedirect(payload, 'CSES', submitResponse.url);
        return;
    }

    if (!submitResponse.ok) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `HTTP ${submitResponse.status} from CSES`,
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (submitResponse.url && submitResponse.url !== submitUrl && submitResponse.url.includes('/result/')) {
        await markJobSubmitted(payload);
        stripCliQueryParams();

        const idMatch = submitResponse.url.match(/\/result\/(\d+)/i);
        const pendingRecord = makeBasePendingRecord(payload, {
            result_url: submitResponse.url,
            remote_run_id: idMatch ? idMatch[1] : ''
        });

        const respDoc = parseHtmlDocument(await submitResponse.text());
        const initial = extractCsesVerdict(respDoc, pendingRecord);
        if (initial.status === 'done') {
            await postVerdictToLocal(pendingRecord, initial);
            return;
        }

        await savePendingSubmission(pendingRecord);
        await postStatusToLocal(pendingRecord, {
            status_text: initial.text || 'Submitted, queuing...',
            remote_run_id: pendingRecord.remote_run_id,
            submission_url: submitResponse.url,
            compiler_label: compilerLabel,
            submitted: true,
            action_required: false
        });
        startTrackingPendingItem(pendingRecord, true);
    } else {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: 'CSES did not redirect to a result page',
            compiler_label: compilerLabel,
            pre_submit: true
        });
    }
}

async function submitToph(payload) {
    const compilerLabel = resolveSelectedOptionText(
        document,
        ['select[name="languageId"]', '#languageId'],
        payload.compiler_id
    ) || `Language ${payload.compiler_id}`;
    payload.compiler_label = compilerLabel;

    const csrfTokenInput = document.querySelector('input[name="token"], input[name="_token"], meta[name="csrf-token"]');
    const csrfToken = csrfTokenInput ? (csrfTokenInput.value || csrfTokenInput.content) : '';
    const ctx = getTophPageContext(document);

    if (!csrfToken && !ctx.handle) {
        await triggerLoginRedirect(payload, 'Toph', 'https://toph.co/login');
        return;
    }

    await postStatusToLocal(payload, {
        status_text: 'Submitting to Toph...',
        compiler_label: compilerLabel,
        action_required: false
    });

    let prevTopSubId = ctx.prevTopSubId;
    let hasBaseline = prevTopSubId > 0;
    const submittedEpochSec = Math.floor(Date.now() / 1000);

    if (!hasBaseline && ctx.problemId) {
        try {
            const qs = new URLSearchParams({ problem: ctx.problemId });
            if (ctx.accountId) qs.set('author', ctx.accountId);
            const preResp = await fetch(`https://toph.co/submissions/filter?${qs.toString()}`, { credentials: 'same-origin' });
            if (preResp.ok) {
                prevTopSubId = getTopTophSubmissionId(parseHtmlDocument(await preResp.text()));
                hasBaseline = true;
            }
        } catch (err) {}
    }

    const formData = new FormData();
    if (csrfToken) {
        formData.append('_token', csrfToken);
        formData.append('token', csrfToken);
    }
    formData.append('languageId', payload.compiler_id);
    const blob = new Blob([payload.code], { type: 'text/plain' });
    formData.append('source', blob, payload.file || 'solution.cpp');

    const submitUrl = `https://toph.co/p/${payload.url_data.problem_slug}/submit`;
    let submitResponse;
    try {
        submitResponse = await fetch(submitUrl, {
            method: 'POST',
            body: formData,
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting Toph'),
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (isLoginUrl(submitResponse.url)) {
        await triggerLoginRedirect(payload, 'Toph', submitResponse.url);
        return;
    }

    if (!submitResponse.ok) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `HTTP ${submitResponse.status} from Toph`,
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    await markJobSubmitted(payload);
    stripCliQueryParams();

    const subUrl = submitResponse.url && submitResponse.url.includes('/s/') ? submitResponse.url : '';
    const sMatch = subUrl.match(/\/s\/([a-zA-Z0-9]+)/);
    const pendingRecord = makeBasePendingRecord(payload, {
        problem_id: ctx.problemId,
        account_id: ctx.accountId,
        handle: ctx.handle,
        prev_top_sub_id: prevTopSubId,
        has_baseline: hasBaseline,
        submitted_epoch_sec: submittedEpochSec,
        submission_url: subUrl,
        remote_run_id: sMatch ? sMatch[1] : ''
    });

    await savePendingSubmission(pendingRecord);
    await postStatusToLocal(pendingRecord, {
        status_text: 'Submitted, queuing...',
        remote_run_id: pendingRecord.remote_run_id,
        submission_url: subUrl,
        compiler_label: compilerLabel,
        submitted: true,
        action_required: false
    });
    startTrackingPendingItem(pendingRecord, true);
}

function findBestCppLanguageEntry(languages) {
    if (!languages || typeof languages !== 'object') return null;
    const entries = Object.entries(languages);
    if (entries.length === 0) return null;

    const priorities = [
        /(?:c\+\+|g\+\+).*23/i,
        /(?:c\+\+|g\+\+).*20/i,
        /(?:c\+\+|g\+\+).*17/i,
        /(?:c\+\+|g\+\+).*14/i,
        /(?:c\+\+|g\+\+).*11/i,
        /(?:c\+\+|g\+\+)/i,
        /cpp/i
    ];

    for (const pat of priorities) {
        const matches = entries.filter(([_, name]) => pat.test(name));
        if (matches.length > 0) {
            const match64 = matches.find(([_, name]) => /64/i.test(name));
            const chosen = match64 || matches[0];
            return { id: chosen[0], label: collapseText(chosen[1]) };
        }
    }

    return { id: entries[0][0], label: collapseText(entries[0][1]) };
}

function findVjudgeSubmitTrigger(doc = document) {
    const direct = doc.querySelector('#problem-submit, #prob-submit, [data-bs-target="#submitModal"]');
    if (direct && !direct.disabled && !direct.classList.contains('disabled')) {
        return direct;
    }
    const opArea = doc.querySelector('#prob-operation, .prob-operation, main, #problem-main');
    if (opArea) {
        return Array.from(opArea.querySelectorAll('button, a.btn')).find(
            el => !el.disabled && !el.classList.contains('disabled') && /^\s*submit\s*$/i.test(el.textContent || '')
        ) || null;
    }
    return null;
}

function _isVisibleEl(el) {
    if (!el) return false;
    if (el.hidden) return false;
    if (el.classList && (el.classList.contains('d-none') || el.classList.contains('hidden'))) return false;
    if (el.style && el.style.display === 'none') return false;
    return true;
}

function isVjudgeLoggedOut(doc = document) {
    if (!doc) return false;
    const logoutEls = Array.from(doc.querySelectorAll('a.logout, a[href*="/user/logout"], #navbar-username'));
    if (logoutEls.some(_isVisibleEl)) return false;
    const loginEls = Array.from(doc.querySelectorAll('a.login, #btn-login, a[href*="/user/login"]'));
    return loginEls.some(_isVisibleEl);
}

function detectVjudgeLanguageInfo(payload, doc = document) {
    const dataJsonEl = doc.querySelector('textarea[name="dataJson"]');
    if (dataJsonEl) {
        try {
            const parsed = JSON.parse(dataJsonEl.value);
            if (parsed && parsed.languages && typeof parsed.languages === 'object') {
                const detected = findBestCppLanguageEntry(parsed.languages);
                if (detected) return detected;
            }
            if (payload.url_data?.type === 'contest' && Array.isArray(parsed?.problems)) {
                const targetNum = String(payload.url_data.problem_index).trim().toUpperCase();
                const prob = parsed.problems.find(p => String(p.num).trim().toUpperCase() === targetNum);
                if (prob && prob.languages) {
                    const detected = findBestCppLanguageEntry(prob.languages);
                    if (detected) return detected;
                }
            }
        } catch (e) {}
    }

    const langSelect = doc.querySelector('select[name="language"], #submit-language');
    if (langSelect && langSelect.options && langSelect.options.length > 0) {
        const domLangs = {};
        for (const opt of langSelect.options) {
            if (opt.value && opt.value.trim() !== '') {
                domLangs[opt.value] = opt.text;
            }
        }
        if (Object.keys(domLangs).length > 0) {
            const detected = findBestCppLanguageEntry(domLangs);
            if (detected) return detected;
        }
    }

    if (typeof localStorage !== 'undefined') {
        try {
            const cfg = JSON.parse(localStorage.getItem('cfg') || '{}');
            const probId = payload.url_data?.id || '';
            const oj = probId.split('-')[0];
            const ojLangs = cfg.remoteOJs?.[oj]?.languages;
            if (ojLangs && Object.keys(ojLangs).length > 0) {
                const detected = findBestCppLanguageEntry(ojLangs);
                if (detected) return detected;
            }
        } catch (e) {}
    }

    if (payload.compiler_id && payload.compiler_id !== 'auto') {
        return { id: String(payload.compiler_id), label: `ID ${payload.compiler_id}` };
    }

    return null;
}

async function waitForVjudgeReady(payload, reasonText) {
    const port = Number(payload.verdict_port) || 12346;
    await notifyBackground({
        type: 'cp_submit_action_required',
        submission_id: payload.submission_id,
        port
    });
    await postStatusToLocal(payload, {
        status_text: reasonText,
        action_required: true
    });

    if (isVjudgeLoggedOut(document)) {
        document.querySelector('a.login, #btn-login')?.click();
    }

    const deadline = Date.now() + LOGIN_WAIT_MAX_MS;
    let tick = 0;
    while (Date.now() < deadline) {
        await sleep(800);
        tick += 1;
        if (tick % 4 === 0) {
            const active = await isDaemonJobStillActive(payload.submission_id, port);
            if (!active) return null;
        }
        if (!isVjudgeLoggedOut(document)) {
            const langInfo = detectVjudgeLanguageInfo(payload);
            if (langInfo) {
                await notifyBackground({
                    type: 'cp_submit_clear_action',
                    submission_id: payload.submission_id,
                    port
                });
                await postStatusToLocal(payload, {
                    status_text: 'Login detected — submitting to VJudge...',
                    compiler_label: langInfo.label,
                    action_required: false
                });
                return langInfo;
            }
        }
    }
    return null;
}

function buildVjudgeContestContext(payload, doc = document) {
    let version = '0';
    let oj = '';
    let submitMethods = null;

    if (doc) {
        const dataJsonEl = doc.querySelector('textarea[name="dataJson"]');
        if (dataJsonEl && dataJsonEl.value) {
            try {
                const cData = JSON.parse(dataJsonEl.value);
                if (cData && typeof cData === 'object') {
                    let prob = null;
                    if (payload?.url_data?.type === 'contest' && Array.isArray(cData.problems)) {
                        const targetNum = String(payload.url_data.problem_index || '').trim().toUpperCase();
                        prob = cData.problems.find(p => String(p?.num || '').trim().toUpperCase() === targetNum) || null;
                    }

                    const rawVer = cData.version !== undefined && cData.version !== null
                        ? cData.version
                        : (cData.contest && cData.contest.version !== undefined && cData.contest.version !== null
                            ? cData.contest.version
                            : (prob && prob.version !== undefined && prob.version !== null ? prob.version : null));
                    if (rawVer !== null && rawVer !== '') {
                        version = String(rawVer);
                    }

                    oj = String(prob?.oj || cData.oj || '').trim();
                    if (Array.isArray(prob?.submitMethods)) {
                        submitMethods = prob.submitMethods;
                    } else if (Array.isArray(cData.submitMethods)) {
                        submitMethods = cData.submitMethods;
                    }
                }
            } catch (e) {}
        }
    }

    if (!oj && payload?.url_data?.type === 'problem' && payload.url_data.id) {
        oj = String(payload.url_data.id).split('-')[0] || '';
    }

    if (!submitMethods && oj && typeof localStorage !== 'undefined') {
        try {
            const cfg = JSON.parse(localStorage.getItem('cfg') || '{}');
            const ojMethods = cfg?.remoteOJs?.[oj]?.submitMethods;
            if (Array.isArray(ojMethods)) {
                submitMethods = ojMethods;
            }
        } catch (e) {}
    }

    return { version, oj, submitMethods };
}

function extractVjudgeBindingFromList(raData, oj = '', preferredMap = null) {
    let list = [];
    if (Array.isArray(raData)) {
        list = raData;
    } else if (raData && typeof raData === 'object') {
        if (raData.groups && typeof raData.groups === 'object') {
            const groupKeys = Object.keys(raData.groups);
            if (oj) {
                const matchKey = groupKeys.find(k => k === oj)
                    || groupKeys.find(k => k.toLowerCase() === String(oj).toLowerCase());
                if (matchKey && Array.isArray(raData.groups[matchKey]?.bindings)) {
                    list = raData.groups[matchKey].bindings;
                }
            } else {
                list = groupKeys.flatMap(k => Array.isArray(raData.groups[k]?.bindings) ? raData.groups[k].bindings : []);
            }
        }
        if (!list.length) {
            if (Array.isArray(raData.bindings)) list = raData.bindings;
            else if (Array.isArray(raData.data?.bindings)) list = raData.data.bindings;
            else if (Array.isArray(raData.data)) list = raData.data;
            else if (oj && Array.isArray(raData[oj])) list = raData[oj];
        }
    }

    const readyList = list.filter(b => b && String(b.runtimeStatus || '').toUpperCase() === 'READY');
    const locked = list.some(b => b && String(b.runtimeStatus || '').toUpperCase() === 'REQUIRES_UNLOCK');
    let preferredId = '';
    if (preferredMap && typeof preferredMap === 'object' && oj && preferredMap[oj] !== undefined && preferredMap[oj] !== null) {
        preferredId = String(preferredMap[oj]);
    }

    const chosen = (preferredId && readyList.find(b => String(b.id ?? b.bindingId ?? '') === preferredId)) || readyList[0] || null;
    const foundId = chosen ? (chosen.id ?? chosen.bindingId) : null;
    return {
        bindingId: foundId !== undefined && foundId !== null && String(foundId) !== '' ? String(foundId) : '',
        hasBindings: list.length > 0,
        locked
    };
}

async function resolveVjudgeReadyBinding(oj) {
    if (!oj) return { bindingId: '', hasBindings: false };
    let preferredMap = null;
    if (typeof localStorage !== 'undefined') {
        try {
            preferredMap = JSON.parse(localStorage.getItem('submit_remote_accounts') || '{}');
        } catch (e) {}
    }
    try {
        const raResp = await fetch(
            `https://vjudge.net/user/remoteAccounts/list?oj=${encodeURIComponent(oj)}`,
            { credentials: 'same-origin' }
        );
        if (!raResp.ok) return { bindingId: '', hasBindings: false };
        const raData = await raResp.json();
        return extractVjudgeBindingFromList(raData, oj, preferredMap);
    } catch (e) {
        return { bindingId: '', hasBindings: false };
    }
}

async function submitVjudge(payload, retryDepth = 0, forcedMethod = null) {
    const isContest = payload.url_data.type === 'contest';
    const submitUrl = isContest
        ? `https://vjudge.net/contest/submit/${payload.url_data.contest_id}/${payload.url_data.problem_index}`
        : `https://vjudge.net/problem/submit/${payload.url_data.id}`;

    if (isVjudgeLoggedOut(document)) {
        const waitedLang = await waitForVjudgeReady(
            payload,
            'Login required on VJudge — log in in browser to auto-submit'
        );
        if (!waitedLang) return;
    }

    await postStatusToLocal(payload, { status_text: 'Detecting compiler...', action_required: false });

    let langInfo = detectVjudgeLanguageInfo(payload);
    if (!langInfo) {
        await sleep(500);
        langInfo = detectVjudgeLanguageInfo(payload);
    }

    let openedModal = false;
    if (!langInfo) {
        for (let attempt = 0; attempt < 8 && !langInfo; attempt++) {
            if (attempt === 0 || (attempt === 3 && !document.querySelector('#submitModal.show'))) {
                const trigger = findVjudgeSubmitTrigger();
                if (trigger) {
                    openedModal = true;
                    trigger.click();
                }
            }
            await sleep(250);
            langInfo = detectVjudgeLanguageInfo(payload);
        }
        if (openedModal) {
            document.querySelector('#submitModal [data-bs-dismiss="modal"], #submitModal .btn-close')?.click();
        }
    }

    if (!langInfo) {
        langInfo = await waitForVjudgeReady(
            payload,
            'Login or contest unlock required on VJudge — complete in browser to auto-submit'
        );
        if (!langInfo) return;
    }

    const languageId = langInfo.id;
    payload.compiler_label = langInfo.label;

    await postStatusToLocal(payload, {
        status_text: 'Submitting to VJudge...',
        compiler_label: langInfo.label,
        action_required: false
    });

    const vjCtx = buildVjudgeContestContext(payload, document);
    let submitMethod = '0';
    let bindingId = '';
    if (forcedMethod && forcedMethod.method) {
        submitMethod = String(forcedMethod.method);
        bindingId = String(forcedMethod.bindingId || '');
    } else if (Array.isArray(vjCtx.submitMethods) && !vjCtx.submitMethods[0] && vjCtx.oj) {
        const resolved = await resolveVjudgeReadyBinding(vjCtx.oj);
        if (resolved.bindingId) {
            submitMethod = '1';
            bindingId = resolved.bindingId;
        }
    }

    const formData = new URLSearchParams();
    formData.append('method', submitMethod);
    if (bindingId) formData.append('bindingId', bindingId);
    formData.append('language', languageId);
    formData.append('open', '1');
    formData.append('source', payload.code);

    if (isContest) {
        const accessCode = document.querySelector('#contest-access-code')?.value || '';
        formData.append('accessCode', accessCode);
        formData.append('version', vjCtx.version);
    }

    try {
        const submitResponse = await fetch(submitUrl, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                'X-Requested-With': 'XMLHttpRequest'
            },
            body: formData.toString(),
            credentials: 'same-origin'
        });

        const rawText = await submitResponse.text();
        let result = null;
        try {
            result = JSON.parse(rawText);
        } catch (e) {
            const respDoc = parseHtmlDocument(rawText);
            if (isCloudflareOrCaptchaPage(respDoc)) {
                await notifyBackground({
                    type: 'cp_submit_action_required',
                    submission_id: payload.submission_id,
                    port: payload.verdict_port || 12346
                });
                await postStatusToLocal(payload, {
                    status_text: 'Cloudflare verification needed on VJudge (tab left open)',
                    compiler_label: langInfo.label,
                    action_required: true
                });
                return;
            }
            const rawSnippet = collapseText(
                respDoc?.querySelector?.('body')?.textContent
                || respDoc?.title
                || String(rawText || '').replace(/<[^>]+>/g, ' ')
            );
            const conciseErr = rawSnippet ? (rawSnippet.length > 120 ? `${rawSnippet.slice(0, 117).trim()}...` : rawSnippet) : '';
            await postVerdictToLocal(makeBasePendingRecord(payload), {
                verdict: 'SUBMIT FAILED',
                detail: conciseErr
                    ? `HTTP ${submitResponse.status} from VJudge: ${conciseErr}`
                    : `Unexpected HTTP ${submitResponse.status} response from VJudge`,
                compiler_label: langInfo.label,
                pre_submit: true
            });
            return;
        }

        if (result && result.runId) {
            await markJobSubmitted(payload);
            stripCliQueryParams();

            const solUrl = `https://vjudge.net/solution/${result.runId}`;
            const pendingRecord = makeBasePendingRecord(payload, {
                run_id: String(result.runId),
                remote_run_id: String(result.runId)
            });
            await savePendingSubmission(pendingRecord);
            await postStatusToLocal(pendingRecord, {
                status_text: `Submitted (#${result.runId}), queuing...`,
                remote_run_id: String(result.runId),
                submission_url: solUrl,
                compiler_label: langInfo.label,
                submitted: true,
                action_required: false
            });
            startTrackingPendingItem(pendingRecord, true);
            return;
        }

        if (result && result.error) {
            const rawErr = typeof result.error === 'string'
                ? result.error
                : (result.error?.i18nKey
                    ? result.error.i18nKey.split('.').pop().replace(/_/g, ' ')
                    : stringifyAdditionalInfo(result.error) || JSON.stringify(result.error));

            if (result.challenge) {
                await notifyBackground({
                    type: 'cp_submit_action_required',
                    submission_id: payload.submission_id,
                    port: payload.verdict_port || 12346
                });
                await savePendingSubmission(makeBasePendingRecord(payload, {
                    challenge_waiting: true
                }));
                await postStatusToLocal(payload, {
                    status_text: 'Captcha verification needed on VJudge (tab left open)',
                    compiler_label: langInfo.label,
                    action_required: true
                });
                findVjudgeSubmitTrigger()?.click();
                setTimeout(() => {
                    const srcBox = document.querySelector('#submitModal textarea, #submit-solution');
                    const langBox = document.querySelector('#submitModal select[name="language"], #submit-language');
                    if (srcBox) {
                        srcBox.value = payload.code;
                        srcBox.dispatchEvent(new Event('input', { bubbles: true }));
                    }
                    if (langBox) {
                        langBox.value = languageId;
                        langBox.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }, 300);
                return;
            }

            if (/\b(login|sign\s*in|not\s+logged)\b/i.test(rawErr)) {
                if (retryDepth >= 2) {
                    await postVerdictToLocal(makeBasePendingRecord(payload), {
                        verdict: 'LOGIN FAILED',
                        detail: 'Still not logged into VJudge after retrying',
                        compiler_label: langInfo.label,
                        keep_open: true,
                        pre_submit: true
                    });
                    return;
                }
                const ready = await waitForVjudgeReady(
                    payload,
                    'Login required on VJudge — log in in browser to auto-submit'
                );
                if (ready) {
                    await submitVjudge(payload, retryDepth + 1);
                }
                return;
            }

            if (/submit\s*method\s*not\s*allowed/i.test(rawErr)) {
                let lockedAccount = false;
                if (retryDepth === 0 && submitMethod === '0' && vjCtx.oj) {
                    const resolved = await resolveVjudgeReadyBinding(vjCtx.oj);
                    lockedAccount = Boolean(resolved.locked);
                    if (resolved.bindingId) {
                        await submitVjudge(payload, retryDepth + 1, { method: '1', bindingId: resolved.bindingId });
                        return;
                    }
                }
                const ojLabel = vjCtx.oj || 'this OJ';
                await postVerdictToLocal(makeBasePendingRecord(payload), {
                    verdict: 'SUBMIT FAILED',
                    detail: lockedAccount
                        ? `Your linked ${ojLabel} account on VJudge is locked — unlock it at vjudge.net/user/remoteAccounts`
                        : `VJudge bot submit is disabled for ${ojLabel} — link/verify your ${ojLabel} account at vjudge.net/user/remoteAccounts (or submit directly on ${ojLabel})`,
                    compiler_label: langInfo.label,
                    pre_submit: true
                });
                return;
            }

            await postVerdictToLocal(makeBasePendingRecord(payload), {
                verdict: 'SUBMIT FAILED',
                detail: collapseText(rawErr),
                compiler_label: langInfo.label,
                pre_submit: true
            });
            return;
        }

        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'LOGIN FAILED',
            detail: 'VJudge rejected submission (verify login in browser)',
            compiler_label: langInfo.label,
            keep_open: true,
            pre_submit: true
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error'),
            compiler_label: langInfo.label,
            pre_submit: true
        });
    }
}

if (typeof window !== 'undefined' && typeof document !== 'undefined' && typeof chrome !== 'undefined') {
    initCpSubmitBridge();
}

function findBestLanguageEntry(languages, ext = '.cpp') {
    if (!languages || typeof languages !== 'object') return null;
    const e = String(ext || '.cpp').toLowerCase();
    if (e === '.cpp' || e === '.cc' || e === '.cxx' || !e) {
        return findBestCppLanguageEntry(languages);
    }
    const entries = Object.entries(languages);
    if (entries.length === 0) return null;

    let priorities = [];
    if (e === '.c') {
        priorities = [
            /\bgcc\b/i,
            /\bclang\b/i,
            /^c\s*(?:\(|$|\d)/i,
            /\bc\d{2}\b/i
        ];
    } else if (e === '.py') {
        priorities = [
            /pypy\s*3/i,
            /python\s*3\.?1[1234]/i,
            /python\s*3/i,
            /cpython\s*3/i,
            /python/i
        ];
    } else if (e === '.java') {
        priorities = [
            /java.*2[1-9]/i,
            /java.*1[7-9]/i,
            /java.*11/i,
            /openjdk/i,
            /java/i
        ];
    } else if (e === '.rs') {
        priorities = [/rust/i];
    }

    for (const pat of priorities) {
        const matches = entries.filter(([_, name]) => {
            if (e === '.c' && /c\+\+|cpp|c#|csharp|objective/i.test(name)) return false;
            return pat.test(name);
        });
        if (matches.length > 0) {
            const match64 = matches.find(([_, name]) => /64/i.test(name));
            const chosen = match64 || matches[0];
            return { id: chosen[0], label: collapseText(chosen[1]) };
        }
    }

    return { id: entries[0][0], label: collapseText(entries[0][1]) };
}

function detectSelectLanguageInfo(doc, selectors, compilerId, ext = '.cpp') {
    const domLangs = {};
    if (doc) {
        for (const sel of selectors) {
            const selectEl = doc.querySelector(sel);
            if (!selectEl || !selectEl.options || selectEl.options.length === 0) continue;
            for (const opt of selectEl.options) {
                const val = String(opt.value || '').trim();
                const txt = collapseText(opt.textContent || opt.label || '');
                if (val && txt) domLangs[val] = txt;
            }
            if (Object.keys(domLangs).length > 0) break;
        }
    }

    const explicit = compilerId !== undefined && compilerId !== null && String(compilerId).trim() !== '' && String(compilerId).trim() !== 'auto';
    if (explicit) {
        const idStr = String(compilerId).trim();
        return { id: idStr, label: domLangs[idStr] || `Compiler (${idStr})` };
    }

    if (Object.keys(domLangs).length > 0) {
        return findBestLanguageEntry(domLangs, ext);
    }

    return null;
}

function extractLightojVerdict(data, pending) {
    if (!data || typeof data !== 'object') {
        return { status: 'pending', text: 'Waiting for LightOJ response...' };
    }
    const sub = data?.data?.submission || data?.submission || data;
    if (!sub || typeof sub !== 'object') {
        return { status: 'pending', text: 'Waiting for LightOJ response...' };
    }
    const runId = String(sub.submissionId || pending?.remote_run_id || '');
    const subUrl = runId ? `https://lightoj.com/submission/${runId}` : (pending?.submission_url || '');
    const statusStr = String(sub.submissionStatusStr || '').toLowerCase();

    if (!statusStr || statusStr === 'queued' || statusStr === 'judging' || statusStr === 'pending') {
        const statusText = statusStr === 'judging' ? 'Judging...' : (statusStr === 'queued' ? 'Queued...' : 'Pending...');
        return {
            status: 'pending',
            remote_run_id: runId,
            submission_url: subUrl,
            compiler_label: pending?.compiler_label || '',
            text: statusText
        };
    }

    const verdictId = Number(sub.verdictId);
    const verdict = LIGHTOJ_VERDICTS[verdictId] || (statusStr === 'failed' ? 'System Error' : 'Unknown');

    let runtime = '';
    if (sub.maxCpuFloat !== undefined && sub.maxCpuFloat !== null && sub.maxCpuFloat !== '') {
        const cpu = Number(sub.maxCpuFloat);
        if (Number.isFinite(cpu) && cpu >= 0) {
            runtime = cpu < 10 && !Number.isInteger(cpu) ? `${cpu}ms` : `${Math.round(cpu)}ms`;
        }
    }

    let memory = '';
    if (sub.maxMemoryInt !== undefined && sub.maxMemoryInt !== null && sub.maxMemoryInt !== '') {
        const mem = Number(sub.maxMemoryInt);
        if (Number.isFinite(mem) && mem > 0) {
            memory = `${Math.round(mem)}kB`;
        }
    }

    let detail = '';
    if (verdictId === 3) {
        const b64Err = sub?.submissionReport?.submissionReportJson?.userSolutionCompilation?.runReport?.stderrContentBase64;
        if (b64Err) {
            detail = extractConciseCompileError(decodeBase64Utf8(b64Err));
        }
    }

    return {
        status: 'done',
        verdict,
        is_ac: verdictId === 1,
        remote_run_id: runId,
        submission_url: subUrl,
        runtime,
        memory,
        detail,
        compiler_label: pending?.compiler_label || LIGHTOJ_COMPILER_NAMES[sub.progLangStr] || sub.progLangStr || ''
    };
}

async function submitLightoj(payload) {
    const slug = payload.url_data?.problem_slug || '';
    const langKey = payload.compiler_id && payload.compiler_id !== 'auto'
        ? String(payload.compiler_id)
        : (payload.file_ext === '.c' ? 'c'
            : payload.file_ext === '.py' ? 'python3'
            : payload.file_ext === '.java' ? 'java'
            : payload.file_ext === '.rs' ? 'rust'
            : 'cpp20');
    const compilerLabel = LIGHTOJ_COMPILER_NAMES[langKey] || langKey;
    payload.compiler_label = compilerLabel;

    let authResp;
    try {
        authResp = await fetch('https://lightoj.com/api/v1/auth/me', {
            method: 'GET',
            headers: { Accept: 'application/json' },
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting LightOJ'),
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (!authResp.ok) {
        await triggerLoginRedirect(payload, 'LightOJ', 'https://lightoj.com/auth/login');
        return;
    }

    await postStatusToLocal(payload, {
        status_text: 'Submitting to LightOJ...',
        compiler_label: compilerLabel,
        action_required: false
    });

    const headers = {
        'Content-Type': 'application/json',
        Accept: 'application/json'
    };
    const xsrf = readCookie('XSRF-TOKEN');
    if (xsrf) headers['X-XSRF-TOKEN'] = xsrf;

    let submitResp;
    try {
        submitResp = await fetch(`https://lightoj.com/api/v1/problem/${slug}/submission`, {
            method: 'POST',
            headers,
            credentials: 'same-origin',
            body: JSON.stringify({
                codeStr: payload.code,
                progLangStr: langKey,
                submissionTypeStr: 'regular',
                customInputStr: null,
                customOutputStr: null
            })
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error submitting to LightOJ'),
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    if (submitResp.status === 401 || submitResp.status === 403) {
        await triggerLoginRedirect(payload, 'LightOJ', 'https://lightoj.com/auth/login');
        return;
    }

    let json = null;
    try {
        json = await submitResp.json();
    } catch (e) {}

    const subId = json?.data?.submission?.submissionId;
    if (!submitResp.ok || !json?.success || !subId) {
        const errMsg = (Array.isArray(json?.errors) && json.errors[0])
            || json?.message
            || `HTTP ${submitResp.status} from LightOJ`;
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(stringifyAdditionalInfo(errMsg)),
            compiler_label: compilerLabel,
            pre_submit: true
        });
        return;
    }

    await markJobSubmitted(payload);
    stripCliQueryParams();

    const subUrl = `https://lightoj.com/submission/${subId}`;
    const pendingRecord = makeBasePendingRecord(payload, {
        remote_run_id: String(subId),
        submission_url: subUrl
    });
    await savePendingSubmission(pendingRecord);
    await postStatusToLocal(pendingRecord, {
        status_text: `Submitted (#${subId}), queuing...`,
        remote_run_id: String(subId),
        submission_url: subUrl,
        compiler_label: compilerLabel,
        submitted: true,
        action_required: false
    });
    startTrackingPendingItem(pendingRecord, true);
}

function getTopAtcoderSubmissionId(doc) {
    let maxId = 0;
    if (!doc) return maxId;
    const links = doc.querySelectorAll('a[href*="/submissions/"]');
    for (const a of links) {
        const href = a.getAttribute('href') || '';
        const m = href.match(/\/submissions\/(\d+)/);
        if (m) {
            const id = Number(m[1]);
            if (Number.isFinite(id) && id > maxId) maxId = id;
        }
    }
    return maxId;
}

function extractAtcoderVerdict(doc, pending) {
    if (!doc) return { status: 'pending', text: 'Waiting for AtCoder response...' };
    const lockedId = Number(pending?.remote_run_id || 0);
    const minSubId = Number(pending?.prev_top_sub_id || 0);
    const taskId = String(pending?.url_data?.task_id || '').toLowerCase();
    const contestId = String(pending?.url_data?.contest_id || '');
    const rows = Array.from(doc.querySelectorAll('table tbody tr'));

    let bestRow = null;
    let bestId = -1;

    for (const row of rows) {
        const subLink = row.querySelector('a[href*="/submissions/"]');
        if (!subLink) continue;
        const m = (subLink.getAttribute('href') || '').match(/\/submissions\/(\d+)/);
        if (!m) continue;
        const subId = Number(m[1]);
        if (!Number.isFinite(subId)) continue;

        if (lockedId > 0) {
            if (subId === lockedId) {
                bestRow = row;
                bestId = subId;
                break;
            }
            continue;
        }

        if (subId <= minSubId) continue;

        if (taskId) {
            const taskLink = row.querySelector('a[href*="/tasks/"]');
            if (taskLink) {
                const tHref = (taskLink.getAttribute('href') || '').toLowerCase();
                if (!tHref.endsWith(`/tasks/${taskId}`)) continue;
            }
        }

        if (subId > bestId) {
            bestId = subId;
            bestRow = row;
        }
    }

    if (!bestRow) return { status: 'pending', text: 'Waiting for AtCoder submission row...' };

    const subUrl = contestId
        ? `https://atcoder.jp/contests/${contestId}/submissions/${bestId}`
        : `https://atcoder.jp/submissions/${bestId}`;

    const tds = Array.from(bestRow.querySelectorAll('td'));
    const statusCell = bestRow.querySelector('td.submission-status, td[class*="status"]');
    const badge = statusCell?.querySelector('.label, span') || bestRow.querySelector('.label');
    const rawStatus = collapseText(badge?.textContent || statusCell?.textContent || '');
    const fullStatus = collapseText(statusCell?.textContent || rawStatus);

    let compilerLabel = pending?.compiler_label || '';
    if (tds.length >= 4) {
        const langCandidate = collapseText(tds[3]?.textContent || '');
        if (langCandidate && !/^\d+\s*(?:ms|KB)$/i.test(langCandidate)) {
            compilerLabel = langCandidate;
        }
    }

    const isProgress = /^\d+\s*\/\s*\d+$/.test(rawStatus) || /\d+\s*\/\s*\d+/.test(fullStatus);
    const isWjWr = /^(?:WJ|WR)$/i.test(rawStatus);
    if (!rawStatus || isWjWr || isProgress || isPendingText(rawStatus)) {
        const label = isProgress ? `Judging (${fullStatus})` : (isWjWr ? 'Waiting for judge...' : (rawStatus || 'Pending...'));
        return {
            status: 'pending',
            remote_run_id: String(bestId),
            submission_url: subUrl,
            compiler_label: compilerLabel,
            text: label
        };
    }

    let runtime = '';
    let memory = '';
    for (const td of tds) {
        const txt = collapseText(td.textContent || '');
        if (!runtime) {
            const rm = txt.match(/^(\d+(?:\.\d+)?)\s*ms$/i);
            if (rm) runtime = `${rm[1]}ms`;
        }
        if (!memory) {
            const mm = txt.match(/^(\d+(?:\.\d+)?)\s*KB$/i);
            if (mm) memory = `${mm[1]}kB`;
        }
    }

    const badgeClass = String(badge?.className || badge?.getAttribute?.('class') || '');
    const isSemanticAc = /\blabel-success\b/i.test(badgeClass) && !isPendingText(rawStatus);

    return {
        status: 'done',
        verdict: isSemanticAc ? 'AC' : rawStatus,
        is_ac: isSemanticAc,
        remote_run_id: String(bestId),
        submission_url: subUrl,
        runtime,
        memory,
        compiler_label: compilerLabel
    };
}

async function maybeFetchAtcoderCeDetail(subUrl) {
    if (!subUrl) return '';
    try {
        const resp = await fetch(subUrl, { credentials: 'same-origin' });
        if (!resp.ok) return '';
        const doc = parseHtmlDocument(await resp.text());
        const pre = doc.querySelector('pre#submission-code ~ pre, .panel pre, pre:not(#submission-code)');
        if (!pre) return '';
        return extractConciseCompileError(pre.textContent || '');
    } catch (e) {
        return '';
    }
}

async function submitAtcoder(payload) {
    const contestId = payload.url_data?.contest_id || '';
    const taskId = payload.url_data?.task_id || '';
    const csrfInput = document.querySelector('input[name="csrf_token"]');

    if (isLoginUrl(window.location.href) || !csrfInput || !csrfInput.value) {
        const cont = encodeURIComponent(window.location.href);
        await triggerLoginRedirect(payload, 'AtCoder', `https://atcoder.jp/login?continue=${cont}`);
        return;
    }

    const langInfo = detectSelectLanguageInfo(
        document,
        [`div#select-lang-${taskId} select[name="data.LanguageId"]`, 'select[name="data.LanguageId"]'],
        payload.compiler_id,
        payload.file_ext
    );
    if (!langInfo) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: 'Could not detect AtCoder compiler option',
            pre_submit: true
        });
        return;
    }
    payload.compiler_label = langInfo.label;

    await postStatusToLocal(payload, {
        status_text: 'Submitting to AtCoder...',
        compiler_label: langInfo.label,
        action_required: false
    });

    const pollUrl = `https://atcoder.jp/contests/${contestId}/submissions/me`;
    let prevTopSubId = 0;
    try {
        const preResp = await fetch(pollUrl, { credentials: 'same-origin' });
        if (preResp.ok && !isLoginUrl(preResp.url)) {
            prevTopSubId = getTopAtcoderSubmissionId(parseHtmlDocument(await preResp.text()));
        }
    } catch (e) {}

    const formData = new URLSearchParams();
    formData.append('csrf_token', csrfInput.value);
    formData.append('data.TaskScreenName', taskId);
    formData.append('data.LanguageId', langInfo.id);
    formData.append('sourceCode', payload.code);

    const submitUrl = `https://atcoder.jp/contests/${contestId}/submit`;
    let submitResp;
    try {
        submitResp = await fetch(submitUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formData.toString(),
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting AtCoder'),
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    if (isLoginUrl(submitResp.url)) {
        const cont = encodeURIComponent(window.location.href);
        await triggerLoginRedirect(payload, 'AtCoder', `https://atcoder.jp/login?continue=${cont}`);
        return;
    }

    const respHtml = await submitResp.text();
    const respDoc = parseHtmlDocument(respHtml);
    let respPath = '';
    try {
        respPath = new URL(submitResp.url).pathname;
    } catch (e) {}

    if (respPath.includes('/submit') && !respPath.includes('/submissions')) {
        const errEl = respDoc.querySelector('.alert-danger, .alert-error, .text-danger');
        const errMsg = collapseText(errEl?.textContent || '') || `Rejected by AtCoder submit form (HTTP ${submitResp.status})`;
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: errMsg,
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    if (!submitResp.ok || !respPath.includes('/submissions')) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `Unexpected HTTP ${submitResp.status} from AtCoder (${respPath || submitResp.url})`,
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    await markJobSubmitted(payload);
    stripCliQueryParams();

    const pendingRecord = makeBasePendingRecord(payload, {
        prev_top_sub_id: prevTopSubId,
        poll_url: pollUrl
    });

    const initial = extractAtcoderVerdict(respDoc, pendingRecord);
    if (initial.remote_run_id) pendingRecord.remote_run_id = initial.remote_run_id;
    if (initial.compiler_label) pendingRecord.compiler_label = initial.compiler_label;

    if (initial.status === 'done') {
        if (/\bCE\b|compil/i.test(initial.verdict || '') && !initial.detail && initial.submission_url) {
            initial.detail = await maybeFetchAtcoderCeDetail(initial.submission_url);
        }
        await postVerdictToLocal(pendingRecord, initial);
        return;
    }

    await savePendingSubmission(pendingRecord);
    await postStatusToLocal(pendingRecord, {
        status_text: initial.text || 'Submitted, waiting for judge...',
        remote_run_id: initial.remote_run_id || '',
        submission_url: initial.submission_url || '',
        compiler_label: pendingRecord.compiler_label,
        submitted: true,
        action_required: false
    });
    startTrackingPendingItem(pendingRecord, true);
}

function extractDmojVerdict(doc, pending) {
    if (!doc) return { status: 'pending', text: 'Waiting for DMOJ response...' };
    const runId = String(pending?.remote_run_id || '');
    const subUrl = runId ? `https://dmoj.ca/submission/${runId}` : (pending?.submission_url || '');

    const statusEl = doc.querySelector('.submission-status, #submission-status, .submission-result, span[class*="verdict"], .status-cell');
    const rawStatus = collapseText(statusEl?.textContent || '');
    const isStillRunning = !rawStatus || /\b(compiling|running|grading|pending|queued|in\s*queue|waiting|preparing|aborted\s*\?)\b/i.test(rawStatus);

    if (isStillRunning) {
        return {
            status: 'pending',
            remote_run_id: runId,
            submission_url: subUrl,
            compiler_label: pending?.compiler_label || '',
            text: rawStatus || 'Grading...'
        };
    }

    let runtime = '';
    let memory = '';
    let maxMs = -1;
    let maxKb = -1;

    const rows = doc.querySelectorAll('.case-row, table.cases tr, .submission-info, .sub-info');
    for (const row of rows) {
        const txt = collapseText(row.textContent || '');
        const tm = txt.match(/([0-9]+(?:\.[0-9]+)?)\s*(ms|s)\b/i);
        if (tm) {
            const ms = tm[2].toLowerCase() === 's' ? parseFloat(tm[1]) * 1000 : parseFloat(tm[1]);
            if (Number.isFinite(ms) && ms > maxMs) maxMs = ms;
        }
        const mm = txt.match(/([0-9]+(?:\.[0-9]+)?)\s*(KB|MB)\b/i);
        if (mm) {
            const kb = mm[2].toUpperCase() === 'MB' ? parseFloat(mm[1]) * 1024 : parseFloat(mm[1]);
            if (Number.isFinite(kb) && kb > maxKb) maxKb = kb;
        }
    }
    if (maxMs >= 0) runtime = `${Math.round(maxMs)}ms`;
    if (maxKb > 0) memory = `${Math.round(maxKb)}kB`;

    let detail = '';
    if (/\bCE\b|compil/i.test(rawStatus)) {
        const ceEl = doc.querySelector('.compile-error, pre');
        if (ceEl) detail = extractConciseCompileError(ceEl.textContent || '');
    }

    const stClass = String(statusEl?.className || statusEl?.getAttribute?.('class') || '');
    const isSemanticAc = /\b(?:status|verdict)-ac\b/i.test(stClass);

    return {
        status: 'done',
        verdict: isSemanticAc ? 'AC' : rawStatus,
        is_ac: isSemanticAc,
        remote_run_id: runId,
        submission_url: subUrl,
        runtime,
        memory,
        detail,
        compiler_label: pending?.compiler_label || ''
    };
}

async function submitDmoj(payload) {
    const code = payload.url_data?.problem_code || '';
    const csrfInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
    const langSelect = document.querySelector('select[name="language"], #id_language');

    if (isLoginUrl(window.location.href) || !csrfInput || !langSelect) {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        await triggerLoginRedirect(payload, 'DMOJ', `https://dmoj.ca/accounts/login/?next=${next}`);
        return;
    }

    const langInfo = detectSelectLanguageInfo(
        document,
        ['select[name="language"]', '#id_language'],
        payload.compiler_id,
        payload.file_ext
    );
    if (!langInfo) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: 'Could not detect DMOJ compiler option',
            pre_submit: true
        });
        return;
    }
    payload.compiler_label = langInfo.label;

    await postStatusToLocal(payload, {
        status_text: 'Submitting to DMOJ...',
        compiler_label: langInfo.label,
        action_required: false
    });

    const formData = new URLSearchParams();
    const formEl = langSelect.closest('form');
    if (formEl) {
        for (const hidden of formEl.querySelectorAll('input[type="hidden"][name]')) {
            if (hidden.name && hidden.name !== 'csrfmiddlewaretoken') {
                formData.append(hidden.name, hidden.value || '');
            }
        }
    }
    formData.set('csrfmiddlewaretoken', csrfInput.value);
    formData.set('language', langInfo.id);
    formData.set('source', payload.code);

    const submitUrl = `https://dmoj.ca/problem/${code}/submit`;
    let submitResp;
    try {
        submitResp = await fetch(submitUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: formData.toString(),
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting DMOJ'),
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    if (isLoginUrl(submitResp.url)) {
        const next = encodeURIComponent(window.location.pathname + window.location.search);
        await triggerLoginRedirect(payload, 'DMOJ', `https://dmoj.ca/accounts/login/?next=${next}`);
        return;
    }

    const mSub = String(submitResp.url || '').match(/\/submission\/(\d+)/i);
    if (!submitResp.ok || !mSub) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `DMOJ did not redirect to a submission page (HTTP ${submitResp.status})`,
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    const subId = mSub[1];
    const subUrl = `https://dmoj.ca/submission/${subId}`;
    await markJobSubmitted(payload);
    stripCliQueryParams();

    const pendingRecord = makeBasePendingRecord(payload, {
        remote_run_id: subId,
        submission_url: subUrl
    });

    const respDoc = parseHtmlDocument(await submitResp.text());
    const initial = extractDmojVerdict(respDoc, pendingRecord);
    if (initial.status === 'done') {
        await postVerdictToLocal(pendingRecord, initial);
        return;
    }

    await savePendingSubmission(pendingRecord);
    await postStatusToLocal(pendingRecord, {
        status_text: initial.text || `Submitted (#${subId}), grading...`,
        remote_run_id: subId,
        submission_url: subUrl,
        compiler_label: langInfo.label,
        submitted: true,
        action_required: false
    });
    startTrackingPendingItem(pendingRecord, true);
}

function getTopSpojSubmissionId(doc) {
    let maxId = 0;
    if (!doc) return maxId;
    const rows = doc.querySelectorAll('tr[id^="statusrow_"], table.problems tbody tr');
    for (const row of rows) {
        let id = 0;
        const mRow = (row.id || '').match(/^statusrow_(\d+)$/);
        if (mRow) {
            id = Number(mRow[1]);
        } else {
            const firstTd = row.querySelector('td.statustext, td');
            const mTxt = collapseText(firstTd?.textContent || '').match(/^(\d{5,})$/);
            if (mTxt) id = Number(mTxt[1]);
        }
        if (Number.isFinite(id) && id > maxId) maxId = id;
    }
    return maxId;
}

function extractSpojVerdict(doc, pending) {
    if (!doc) return { status: 'pending', text: 'Waiting for SPOJ response...' };
    const lockedId = Number(pending?.remote_run_id || 0);
    const minSubId = Number(pending?.prev_top_sub_id || 0);
    const code = String(pending?.url_data?.problem_code || '').toUpperCase();
    const rows = Array.from(doc.querySelectorAll('tr[id^="statusrow_"], table.problems tbody tr'));

    let bestRow = null;
    let bestId = -1;

    for (const row of rows) {
        let subId = 0;
        const mRow = (row.id || '').match(/^statusrow_(\d+)$/);
        if (mRow) {
            subId = Number(mRow[1]);
        } else {
            const firstTd = row.querySelector('td.statustext, td');
            const mTxt = collapseText(firstTd?.textContent || '').match(/^(\d{5,})$/);
            if (mTxt) subId = Number(mTxt[1]);
        }
        if (!Number.isFinite(subId) || subId <= 0) continue;

        if (lockedId > 0) {
            if (subId === lockedId) {
                bestRow = row;
                bestId = subId;
                break;
            }
            continue;
        }

        if (subId <= minSubId) continue;
        if (subId > bestId) {
            bestId = subId;
            bestRow = row;
        }
    }

    if (!bestRow) return { status: 'pending', text: 'Waiting for SPOJ submission row...' };

    const subUrl = `https://www.spoj.com/status/${code}/#${bestId}`;
    const resCell = bestRow.querySelector('td.statusres');
    const rawRes = collapseText(resCell?.textContent || '');
    const isRunning = !rawRes
        || /\b(waiting|compiling|running|queue|judging|pending)\b/i.test(rawRes)
        || /\(\d+%\)/.test(rawRes);

    if (isRunning) {
        return {
            status: 'pending',
            remote_run_id: String(bestId),
            submission_url: subUrl,
            compiler_label: pending?.compiler_label || '',
            text: rawRes || 'Judging...'
        };
    }

    const rtRaw = collapseText(bestRow.querySelector('td.stime')?.textContent || '');
    const memRaw = collapseText(bestRow.querySelector('td.smemory')?.textContent || '');
    let runtime = '';
    const tm = rtRaw.match(/([0-9]+(?:\.[0-9]+)?)/);
    if (tm && rtRaw !== '-') {
        runtime = `${Math.round(parseFloat(tm[1]) * 1000)}ms`;
    }
    let memory = '';
    const mm = memRaw.match(/([0-9]+(?:\.[0-9]+)?)\s*(M|k|K)/);
    if (mm && memRaw !== '-') {
        memory = mm[2].toUpperCase() === 'M'
            ? `${Math.round(parseFloat(mm[1]) * 1024)}kB`
            : `${Math.round(parseFloat(mm[1]))}kB`;
    }

    const statusAttr = String(resCell?.getAttribute?.('status') || '');
    const isSemanticAc = statusAttr === '15';

    return {
        status: 'done',
        verdict: isSemanticAc ? 'Accepted' : rawRes.replace(/\s*edit\s*$/i, '').trim(),
        is_ac: isSemanticAc,
        remote_run_id: String(bestId),
        submission_url: subUrl,
        runtime,
        memory,
        compiler_label: pending?.compiler_label || ''
    };
}

async function submitSpoj(payload) {
    const code = String(payload.url_data?.problem_code || '').toUpperCase();
    const langSelect = document.querySelector('select[name="lang"], #lang');
    const formEl = document.querySelector('form#submit_form') || langSelect?.closest('form');

    if (isLoginUrl(window.location.href) || !langSelect || !formEl) {
        await triggerLoginRedirect(payload, 'SPOJ', 'https://www.spoj.com/login/');
        return;
    }

    const langInfo = detectSelectLanguageInfo(
        document,
        ['select[name="lang"]', '#lang'],
        payload.compiler_id,
        payload.file_ext
    );
    if (!langInfo) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: 'Could not detect SPOJ compiler option',
            pre_submit: true
        });
        return;
    }
    payload.compiler_label = langInfo.label;

    let handle = '';
    const userLink = document.querySelector('a[href^="/users/"]');
    if (userLink) {
        const m = (userLink.getAttribute('href') || '').match(/^\/users\/([^/?#]+)/);
        if (m) handle = m[1];
    }
    const pollUrl = handle
        ? `https://www.spoj.com/status/${code},${handle}/`
        : `https://www.spoj.com/status/${code}/`;

    let prevTopSubId = 0;
    try {
        const preResp = await fetch(pollUrl, { credentials: 'same-origin' });
        if (preResp.ok) {
            prevTopSubId = getTopSpojSubmissionId(parseHtmlDocument(await preResp.text()));
        }
    } catch (e) {}

    await postStatusToLocal(payload, {
        status_text: 'Submitting to SPOJ...',
        compiler_label: langInfo.label,
        action_required: false
    });

    const formData = new FormData(formEl);
    formData.set('problemcode', code);
    formData.set('lang', langInfo.id);
    formData.set('file', payload.code);
    if (!formData.has('subm_file')) {
        formData.set('subm_file', new Blob([], { type: 'text/plain' }), '');
    }

    const submitUrl = formEl.getAttribute('action')
        ? new URL(formEl.getAttribute('action'), window.location.origin).href
        : 'https://www.spoj.com/submit/complete/';

    let submitResp;
    try {
        submitResp = await fetch(submitUrl, {
            method: 'POST',
            body: formData,
            credentials: 'same-origin'
        });
    } catch (err) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: collapseText(err?.message || 'Network error contacting SPOJ'),
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    if (isLoginUrl(submitResp.url)) {
        await triggerLoginRedirect(payload, 'SPOJ', 'https://www.spoj.com/login/');
        return;
    }

    const respHtml = await submitResp.text();
    const mNewId = respHtml.match(/name=["']newSubmissionId["'][^>]*value=["'](\d+)["']/i)
        || respHtml.match(/newSubmissionId\s*=\s*["']?(\d+)/i);
    const hasStatusRedirect = String(submitResp.url || '').includes('/status/');

    if (!submitResp.ok || (!mNewId && !hasStatusRedirect)) {
        await postVerdictToLocal(makeBasePendingRecord(payload), {
            verdict: 'SUBMIT FAILED',
            detail: `SPOJ submit failed (HTTP ${submitResp.status})`,
            compiler_label: langInfo.label,
            pre_submit: true
        });
        return;
    }

    const newSubId = mNewId ? mNewId[1] : '';
    const subUrl = newSubId ? `https://www.spoj.com/status/${code}/#${newSubId}` : pollUrl;

    await markJobSubmitted(payload);
    stripCliQueryParams();

    const pendingRecord = makeBasePendingRecord(payload, {
        handle,
        prev_top_sub_id: prevTopSubId,
        poll_url: pollUrl,
        remote_run_id: newSubId,
        submission_url: subUrl
    });
    await savePendingSubmission(pendingRecord);
    await postStatusToLocal(pendingRecord, {
        status_text: newSubId ? `Submitted (#${newSubId}), queuing...` : 'Submitted, queuing...',
        remote_run_id: newSubId,
        submission_url: subUrl,
        compiler_label: langInfo.label,
        submitted: true,
        action_required: false
    });
    startTrackingPendingItem(pendingRecord, true);
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        collapseText,
        isPendingText,
        isLoginUrl,
        stringifyAdditionalInfo,
        extractConciseCompileError,
        isCloudflareOrCaptchaPage,
        isCodeforcesLoggedIn,
        prunePendingList,
        pendingProblemKey,
        getTopCodeforcesSubmissionId,
        extractCodeforcesSubmitError,
        extractCodeforcesVerdict,
        extractCsesVerdict,
        getTopTophSubmissionId,
        getTophPageContext,
        extractTophVerdict,
        extractVjudgeVerdict,
        extractLightojVerdict,
        getTopAtcoderSubmissionId,
        extractAtcoderVerdict,
        extractDmojVerdict,
        getTopSpojSubmissionId,
        extractSpojVerdict,
        pendingMatchesLocation,
        findBestCppLanguageEntry,
        findBestLanguageEntry,
        detectVjudgeLanguageInfo,
        buildVjudgeContestContext,
        extractVjudgeBindingFromList,
        decodeBase64Utf8
    };
}
