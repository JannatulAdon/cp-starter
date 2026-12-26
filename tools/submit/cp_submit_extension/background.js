const DEFAULT_DAEMON_PORT = 12346;
const TAB_MAP_KEY = 'cp_submit_tab_map';
const PAYLOAD_MAP_KEY = 'cp_submit_job_payloads';
const STATE_TTL_MS = 30 * 60 * 1000;
const MAX_LOGIN_RETRIES = 3;

let ws = null;
let wsPort = DEFAULT_DAEMON_PORT;
let reconnectDelayMs = 1000;
let reconnectTimer = null;
const closingTabIds = new Set();
const recentLoginTabIds = new Set();
const resumingTabIds = new Set();
const CP_HOSTS = new Set([
    'codeforces.com',
    'cses.fi',
    'toph.co',
    'vjudge.net',
    'lightoj.com',
    'atcoder.jp',
    'dmoj.ca',
    'spoj.com'
]);

function normalizeHost(host) {
    return String(host || '').toLowerCase().replace(/^www\./, '');
}

function pruneObjectByAge(obj, now = Date.now()) {
    const out = {};
    if (!obj || typeof obj !== 'object') return out;
    for (const [k, v] of Object.entries(obj)) {
        if (v && (now - Number(v.createdAt || 0)) <= STATE_TTL_MS) {
            out[k] = v;
        }
    }
    return out;
}

function platformNameForHost(host) {
    const h = normalizeHost(host);
    if (h === 'codeforces.com') return 'Codeforces';
    if (h === 'cses.fi') return 'CSES';
    if (h === 'toph.co') return 'Toph';
    if (h === 'vjudge.net') return 'VJudge';
    if (h === 'lightoj.com') return 'LightOJ';
    if (h === 'atcoder.jp') return 'AtCoder';
    if (h === 'dmoj.ca') return 'DMOJ';
    if (h === 'spoj.com') return 'SPOJ';
    return h || 'platform';
}

function isLoginRedirectUrl(rawUrl) {
    if (!rawUrl) return false;
    try {
        const u = new URL(rawUrl);
        const host = normalizeHost(u.hostname);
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

function isAuthFlowUrl(rawUrl) {
    if (!rawUrl) return false;
    try {
        const u = new URL(rawUrl);
        const host = normalizeHost(u.hostname);
        const path = u.pathname.toLowerCase();
        if (host === 'codeforces.com') {
            return (
                path === '/enter'
                || path.startsWith('/enter/')
                || path.startsWith('/register')
                || path.startsWith('/passwordrecovery')
                || path.startsWith('/auth')
            );
        }
        if (host === 'cses.fi') {
            return path === '/login' || path.startsWith('/login/') || path.startsWith('/register');
        }
        if (host === 'toph.co') {
            return path === '/login' || path.startsWith('/login/') || path.startsWith('/signup') || path.startsWith('/register');
        }
        if (host === 'vjudge.net') {
            return path === '/login' || path === '/user/login' || path.startsWith('/register');
        }
        if (host === 'lightoj.com') {
            return path.startsWith('/auth/');
        }
        if (host === 'atcoder.jp') {
            return path.startsWith('/login') || path.startsWith('/register');
        }
        if (host === 'dmoj.ca') {
            return path.startsWith('/accounts/');
        }
        if (host === 'spoj.com') {
            return path.startsWith('/login') || path.startsWith('/register');
        }
    } catch (e) {}
    return false;
}

function extractSubmitInfoFromUrl(rawUrl) {
    if (!rawUrl) return null;
    try {
        const u = new URL(rawUrl);
        const host = normalizeHost(u.hostname);

        // Direct submit URL carrying ?cli_submit=true&cp_sid=...
        if (u.searchParams.get('cli_submit') === 'true' && u.searchParams.get('cp_sid')) {
            return {
                submissionId: String(u.searchParams.get('cp_sid') || '').trim(),
                port: Number(u.searchParams.get('cp_port')) || DEFAULT_DAEMON_PORT,
                targetUrl: rawUrl,
                host,
                isLoginUrl: false
            };
        }

        // Redirected login URL carrying original target inside back/next/continue/redirect param
        if (isLoginRedirectUrl(rawUrl)) {
            for (const key of ['back', 'next', 'continue', 'redirect', 'return', 'from', 'url']) {
                const candidate = u.searchParams.get(key);
                if (!candidate || !candidate.includes('cp_sid=')) continue;
                try {
                    const resolved = new URL(candidate, u.origin);
                    const sid = String(resolved.searchParams.get('cp_sid') || '').trim();
                    if (sid) {
                        return {
                            submissionId: sid,
                            port: Number(resolved.searchParams.get('cp_port')) || DEFAULT_DAEMON_PORT,
                            targetUrl: resolved.href,
                            host: normalizeHost(resolved.hostname),
                            isLoginUrl: true
                        };
                    }
                } catch (e) {}
            }
        }
    } catch (e) {}
    return null;
}

function urlMatchesSubmitTarget(rawUrl, submissionId) {
    if (!rawUrl || !submissionId) return false;
    try {
        const u = new URL(rawUrl);
        return u.searchParams.get('cli_submit') === 'true' && u.searchParams.get('cp_sid') === submissionId;
    } catch (e) {
        return false;
    }
}

async function readTabMap() {
    const data = await chrome.storage.local.get(TAB_MAP_KEY);
    return pruneObjectByAge(data[TAB_MAP_KEY]);
}

async function writeTabMap(map) {
    await chrome.storage.local.set({ [TAB_MAP_KEY]: pruneObjectByAge(map) });
}

async function readPayloadMap() {
    const data = await chrome.storage.local.get(PAYLOAD_MAP_KEY);
    return pruneObjectByAge(data[PAYLOAD_MAP_KEY]);
}

async function saveJobPayload(submissionId, payload) {
    if (!submissionId || !payload) return;
    const map = await readPayloadMap();
    map[submissionId] = { payload, createdAt: Date.now() };
    await chrome.storage.local.set({ [PAYLOAD_MAP_KEY]: pruneObjectByAge(map) });
}

async function takeJobPayload(submissionId) {
    if (!submissionId) return null;
    const map = await readPayloadMap();
    return map[submissionId]?.payload || null;
}

async function deleteJobPayload(submissionId) {
    if (!submissionId) return;
    const map = await readPayloadMap();
    if (map[submissionId]) {
        delete map[submissionId];
        await chrome.storage.local.set({ [PAYLOAD_MAP_KEY]: map });
    }
}

async function postDaemon(port, route, body) {
    const p = Number(port) || DEFAULT_DAEMON_PORT;
    try {
        await fetch(`http://127.0.0.1:${p}${route}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
    } catch (e) {}
}

async function postDaemonStatus(port, submissionId, fields) {
    if (!submissionId) return;
    await postDaemon(port, '/status', { submission_id: submissionId, ...fields });
}

async function focusTab(tabId, windowId) {
    try {
        await chrome.tabs.update(Number(tabId), { active: true });
    } catch (e) {}
    try {
        if (typeof windowId === 'number') {
            await chrome.windows.update(windowId, { focused: true });
        } else {
            const tab = await chrome.tabs.get(Number(tabId));
            if (tab && typeof tab.windowId === 'number') {
                await chrome.windows.update(tab.windowId, { focused: true });
            }
        }
    } catch (e) {}
}

function sendWsMessage(obj) {
    if (ws && ws.readyState === WebSocket.OPEN) {
        try {
            ws.send(JSON.stringify(obj));
            return true;
        } catch (e) {}
    }
    return false;
}

function scheduleReconnect() {
    if (reconnectTimer) return;
    const delay = reconnectDelayMs;
    reconnectDelayMs = Math.min(5000, Math.round(reconnectDelayMs * 1.5));
    reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        connectWebSocket(wsPort);
    }, delay);
}

function connectWebSocket(port = DEFAULT_DAEMON_PORT) {
    wsPort = Number(port) || DEFAULT_DAEMON_PORT;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        return;
    }

    try {
        const socket = new WebSocket(`ws://127.0.0.1:${wsPort}/ws`);
        ws = socket;

        socket.addEventListener('open', () => {
            reconnectDelayMs = 1000;
            sendWsMessage({ type: 'hello', client: 'cp_submit_extension', version: '7.4' });
        });

        socket.addEventListener('message', (event) => {
            try {
                const msg = JSON.parse(event.data);
                handleWsCommand(msg);
            } catch (e) {}
        });

        socket.addEventListener('close', () => {
            if (ws === socket) ws = null;
            scheduleReconnect();
        });

        socket.addEventListener('error', () => {
            try {
                socket.close();
            } catch (e) {}
        });
    } catch (e) {
        scheduleReconnect();
    }
}

async function closeManagedTab(tabId, force = false) {
    const map = await readTabMap();
    const key = String(tabId);
    const entry = map[key];
    if (entry && entry.needsAction && !force) {
        return false;
    }
    if (entry) {
        if (entry.submissionId) await deleteJobPayload(entry.submissionId);
        delete map[key];
        await writeTabMap(map);
    }
    closingTabIds.add(Number(tabId));
    try {
        await chrome.tabs.remove(Number(tabId));
    } catch (e) {
        closingTabIds.delete(Number(tabId));
    }
    return true;
}

async function handleWsCommand(msg) {
    if (!msg || typeof msg !== 'object') return;

    if (msg.type === 'submit_job') {
        const sid = String(msg.submission_id || '');
        const url = String(msg.target_url || '');
        const payload = msg.payload || {};
        if (!sid || !url) return;

        await saveJobPayload(sid, payload);

        let host = '';
        try {
            host = normalizeHost(new URL(url).hostname);
        } catch (e) {}

        let windowId;
        try {
            const win = await chrome.windows.getLastFocused({ windowTypes: ['normal'] });
            if (win && typeof win.id === 'number') windowId = win.id;
        } catch (e) {}

        const createOpts = { url, active: false };
        if (typeof windowId === 'number') createOpts.windowId = windowId;

        let tab = null;
        try {
            tab = await chrome.tabs.create(createOpts);
        } catch (e) {
            tab = await chrome.tabs.create({ url, active: false });
        }

        if (tab && typeof tab.id === 'number') {
            const map = await readTabMap();
            map[String(tab.id)] = {
                submissionId: sid,
                port: Number(payload.verdict_port) || DEFAULT_DAEMON_PORT,
                targetUrl: url,
                host,
                awaitingLogin: false,
                needsAction: false,
                submitted: false,
                finalized: false,
                loginRetryCount: 0,
                autoOpened: true,
                createdAt: Date.now()
            };
            await writeTabMap(map);
            sendWsMessage({ type: 'tab_opened', submission_id: sid, tab_id: tab.id });
        }
        return;
    }

    if (msg.type === 'cancel_job' && msg.submission_id) {
        const sid = String(msg.submission_id);
        await deleteJobPayload(sid);
        const map = await readTabMap();
        let changed = false;
        for (const [tabKey, info] of Object.entries(map)) {
            if (info && info.submissionId === sid && !info.submitted) {
                delete map[tabKey];
                changed = true;
            }
        }
        if (changed) await writeTabMap(map);
        return;
    }

    if (msg.type === 'close_tab' && msg.submission_id) {
        const sid = String(msg.submission_id);
        const map = await readTabMap();
        for (const [tabKey, info] of Object.entries(map)) {
            if (info && info.submissionId === sid) {
                info.finalized = true;
                await writeTabMap(map);
                setTimeout(() => closeManagedTab(tabKey, Boolean(msg.force)), 200);
            }
        }
    }
}

async function resumeTabAfterLogin(tabId, map, info, currentUrl) {
    const numericId = Number(tabId);
    if (resumingTabIds.has(numericId)) return;
    resumingTabIds.add(numericId);
    try {
        info.awaitingLogin = false;
        info.needsAction = false;
        info.loginRetryCount = Number(info.loginRetryCount || 0) + 1;

        if (info.loginRetryCount > MAX_LOGIN_RETRIES) {
            info.finalized = true;
            await writeTabMap(map);
            await postDaemon(info.port, '/verdict', {
                submission_id: info.submissionId,
                verdict: 'LOGIN FAILED',
                detail: `Still not logged into ${platformNameForHost(info.host)} after retrying`,
                pre_submit: true,
                keep_open: true
            });
            return;
        }

        await writeTabMap(map);
        await postDaemonStatus(info.port, info.submissionId, {
            status_text: 'Login detected — submitting...',
            action_required: false
        });

        if (info.targetUrl && !urlMatchesSubmitTarget(currentUrl, info.submissionId)) {
            try {
                await chrome.tabs.update(numericId, { url: info.targetUrl });
            } catch (e) {}
        }
    } finally {
        resumingTabIds.delete(numericId);
    }
}

if (typeof chrome !== 'undefined' && chrome.tabs && chrome.runtime) {
    chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
        const candidateUrl = changeInfo.url || tab?.url || '';
        if (!candidateUrl) return;

        let parsedHost = '';
        try {
            parsedHost = normalizeHost(new URL(candidateUrl).hostname);
        } catch (e) {
            return;
        }
        if (!CP_HOSTS.has(parsedHost)) return;

        connectWebSocket(wsPort);

        if (isLoginRedirectUrl(candidateUrl)) {
            recentLoginTabIds.add(tabId);
        }

        const map = await readTabMap();
        const key = String(tabId);
        let info = map[key];

        // Recover tracking for tabs opened via fallback OS browser launcher
        if (!info) {
            const extracted = extractSubmitInfoFromUrl(candidateUrl);
            if (extracted && extracted.submissionId) {
                info = {
                    submissionId: extracted.submissionId,
                    port: extracted.port,
                    targetUrl: extracted.targetUrl,
                    host: extracted.host,
                    awaitingLogin: false,
                    needsAction: false,
                    submitted: false,
                    finalized: false,
                    loginRetryCount: 0,
                    autoOpened: false,
                    createdAt: Date.now()
                };
                map[key] = info;
                await writeTabMap(map);
            }
        }

        if (info && !info.submitted && !info.finalized) {
            if (isLoginRedirectUrl(candidateUrl)) {
                if (!info.awaitingLogin) {
                    const extracted = extractSubmitInfoFromUrl(candidateUrl);
                    if (!info.targetUrl && extracted?.targetUrl) {
                        info.targetUrl = extracted.targetUrl;
                    }
                    info.awaitingLogin = true;
                    info.needsAction = true;
                    await writeTabMap(map);
                    await focusTab(tabId, tab?.windowId);
                    await postDaemonStatus(info.port, info.submissionId, {
                        status_text: `Login required on ${platformNameForHost(info.host)} — log in in browser to auto-submit`,
                        action_required: true
                    });
                }
                return;
            }

            // User finished logging in on the managed tab and navigated off the login page
            if (info.awaitingLogin && parsedHost === normalizeHost(info.host) && !isAuthFlowUrl(candidateUrl)) {
                await resumeTabAfterLogin(tabId, map, info, candidateUrl);
                return;
            }
        }

        // Cross-tab login detection: user logged in on a separate tab of the same host
        if (
            changeInfo.status === 'complete'
            && recentLoginTabIds.has(tabId)
            && !isAuthFlowUrl(candidateUrl)
        ) {
            recentLoginTabIds.delete(tabId);
            for (const [otherKey, otherInfo] of Object.entries(map)) {
                if (
                    otherKey !== key
                    && otherInfo
                    && otherInfo.awaitingLogin
                    && !otherInfo.submitted
                    && !otherInfo.finalized
                    && normalizeHost(otherInfo.host) === parsedHost
                ) {
                    await resumeTabAfterLogin(Number(otherKey), map, otherInfo, '');
                }
            }
        }
    });

    chrome.tabs.onRemoved.addListener(async (tabId) => {
        recentLoginTabIds.delete(tabId);
        resumingTabIds.delete(tabId);
        const closedByUs = closingTabIds.delete(tabId);

        const map = await readTabMap();
        const key = String(tabId);
        const entry = map[key];
        if (!entry) return;

        if (entry.submissionId) await deleteJobPayload(entry.submissionId);
        delete map[key];
        await writeTabMap(map);

        if (!closedByUs && !entry.finalized && entry.submissionId) {
            if (!entry.submitted) {
                await postDaemon(entry.port, '/verdict', {
                    submission_id: entry.submissionId,
                    verdict: 'TAB CLOSED',
                    detail: 'Browser tab closed before submission',
                    pre_submit: true,
                    keep_open: true
                });
            } else {
                await postDaemonStatus(entry.port, entry.submissionId, {
                    status_text: 'Browser tab closed while judging — check OJ for final verdict',
                    action_required: true
                });
            }
        }
    });

    chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
        (async () => {
            if (!msg || typeof msg !== 'object') {
                sendResponse({ ok: false });
                return;
            }

            const tabId = sender?.tab?.id;
            connectWebSocket(Number(msg.port) || wsPort);

            if (msg.type === 'cp_submit_get_payload') {
                const map = await readTabMap();
                let sid = String(msg.submission_id || '').trim();
                if (!sid && typeof tabId === 'number' && map[String(tabId)]) {
                    sid = map[String(tabId)].submissionId;
                }
                if (typeof tabId === 'number' && sid && !map[String(tabId)]) {
                    let host = '';
                    try {
                        host = normalizeHost(new URL(sender?.tab?.url || '').hostname);
                    } catch (e) {}
                    map[String(tabId)] = {
                        submissionId: sid,
                        port: Number(msg.port) || DEFAULT_DAEMON_PORT,
                        targetUrl: sender?.tab?.url || '',
                        host,
                        awaitingLogin: false,
                        needsAction: false,
                        submitted: false,
                        finalized: false,
                        loginRetryCount: 0,
                        autoOpened: false,
                        createdAt: Date.now()
                    };
                    await writeTabMap(map);
                }
                const payload = sid ? await takeJobPayload(sid) : null;
                sendResponse({ ok: true, payload });
                return;
            }

            if (msg.type === 'cp_submit_login_required' && typeof tabId === 'number') {
                const map = await readTabMap();
                const key = String(tabId);
                const prev = map[key] || { createdAt: Date.now(), port: Number(msg.port) || DEFAULT_DAEMON_PORT, loginRetryCount: 0 };
                let host = normalizeHost(prev.host || msg.host);
                if (!host) {
                    try {
                        host = normalizeHost(new URL(msg.target_url || sender?.tab?.url || '').hostname);
                    } catch (e) {}
                }
                map[key] = {
                    ...prev,
                    submissionId: String(msg.submission_id || prev.submissionId || ''),
                    port: Number(msg.port) || prev.port || DEFAULT_DAEMON_PORT,
                    targetUrl: String(msg.target_url || prev.targetUrl || sender?.tab?.url || ''),
                    host,
                    awaitingLogin: true,
                    needsAction: true,
                    submitted: false
                };
                await writeTabMap(map);
                await focusTab(tabId, sender?.tab?.windowId);
                sendResponse({ ok: true });
                return;
            }

            if (msg.type === 'cp_submit_action_required' && typeof tabId === 'number') {
                const map = await readTabMap();
                const key = String(tabId);
                const prev = map[key] || { createdAt: Date.now(), port: Number(msg.port) || DEFAULT_DAEMON_PORT };
                map[key] = {
                    ...prev,
                    submissionId: String(msg.submission_id || prev.submissionId || ''),
                    needsAction: true
                };
                await writeTabMap(map);
                await focusTab(tabId, sender?.tab?.windowId);
                sendResponse({ ok: true });
                return;
            }

            if (msg.type === 'cp_submit_clear_action' && typeof tabId === 'number') {
                const map = await readTabMap();
                const key = String(tabId);
                if (map[key]) {
                    map[key].needsAction = false;
                    map[key].awaitingLogin = false;
                    await writeTabMap(map);
                }
                sendResponse({ ok: true });
                return;
            }

            if (msg.type === 'cp_submit_submitted' && typeof tabId === 'number') {
                const map = await readTabMap();
                const key = String(tabId);
                const sid = String(msg.submission_id || map[key]?.submissionId || '');
                if (map[key]) {
                    map[key].submitted = true;
                    map[key].awaitingLogin = false;
                    map[key].needsAction = false;
                    await writeTabMap(map);
                }
                if (sid) await deleteJobPayload(sid);
                sendResponse({ ok: true });
                return;
            }

            if (msg.type === 'cp_submit_close_my_tab' && typeof tabId === 'number') {
                const map = await readTabMap();
                const key = String(tabId);
                if (map[key]) {
                    map[key].finalized = true;
                    await writeTabMap(map);
                }
                await new Promise(resolve => setTimeout(resolve, 250));
                await closeManagedTab(tabId, Boolean(msg.force));
                sendResponse({ ok: true });
                return;
            }

            sendResponse({ ok: false });
        })();
        return true;
    });

    chrome.runtime.onInstalled.addListener(() => connectWebSocket(DEFAULT_DAEMON_PORT));
    chrome.runtime.onStartup.addListener(() => connectWebSocket(DEFAULT_DAEMON_PORT));
    connectWebSocket(DEFAULT_DAEMON_PORT);
}

if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
        platformNameForHost,
        isLoginRedirectUrl,
        isAuthFlowUrl,
        extractSubmitInfoFromUrl,
        urlMatchesSubmitTarget
    };
}
