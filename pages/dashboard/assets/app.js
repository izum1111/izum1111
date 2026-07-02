/* ============================================================
   弗洛洛生活控制台 — App 入口
   ============================================================ */
(() => {
  'use strict';
  var _log = (typeof window._L === 'function') ? window._L : function(m) { console.log('[app]', m); };
  _log('app.js loaded');

  var PLUGIN_NAME = "phrolova_life_sim";

  // ---- safe localStorage (sandboxed iframes lack allow-same-origin) ----
  var safeStore = (function() {
    try {
      var testKey = '_t_' + Date.now();
      window.localStorage.setItem(testKey, '1');
      window.localStorage.removeItem(testKey);
      return window.localStorage;
    } catch (e) { return null; }
  })();
  var storeGet = function(k) { try { return safeStore ? safeStore.getItem(k) : null; } catch(e) { return null; } };
  var storeSet = function(k, v) { try { if (safeStore) safeStore.setItem(k, v); } catch(e) {} };
  var diaryGenerationInFlight = false;

  // ---- Bridge detection & wait ----
  var inIframe = (function() { try { return window.parent !== window; } catch(_) { return false; } })();
  _log('inIframe=' + inIframe + ' store=' + !!safeStore);

  function getBridge() { return window.AstrBotPluginPage; }

  function waitForBridge(timeoutMs) {
    return new Promise(function(resolve, reject) {
      var b = getBridge();
      if (b) { resolve(b); return; }
      var start = Date.now();
      var timer = setInterval(function() {
        b = getBridge();
        if (b) { clearInterval(timer); _log('bridge ready after ' + (Date.now()-start) + 'ms'); resolve(b); return; }
        if (Date.now() - start > timeoutMs) { clearInterval(timer); reject(new Error('Bridge timeout')); }
      }, 80);
    });
  }

  // ---- API transport ----
  var _baseUrls = [
    '/api/plug/' + PLUGIN_NAME + '/',
    '/' + PLUGIN_NAME + '/',
    '/' + PLUGIN_NAME + '/page/',
  ];
  var _resolvedBase = null;
  function _resolveBaseUrl() {
    if (_resolvedBase) return Promise.resolve(_resolvedBase);
    var probeEp = 'world/summary';
    return Promise.all(_baseUrls.map(function(base) {
      return fetch(base + probeEp, { credentials: 'include' }).then(function(r) {
        return r.ok ? base : null;
      }).catch(function() { return null; });
    })).then(function(results) {
      _resolvedBase = results.find(function(b) { return b !== null; }) || _baseUrls[0];
      _log('resolved base URL: ' + _resolvedBase);
      return _resolvedBase;
    });
  }

  function directFetch(ep, method, query, body) {
    return _resolveBaseUrl().then(function(base) {
      var url = base + ep;
      if (method === 'GET' && query && Object.keys(query).length) {
        url += '?' + new URLSearchParams(query).toString();
      }
      var opts = { method: method, credentials: 'include' };
      if (method === 'POST') {
        opts.headers = { 'Content-Type': 'application/json' };
        opts.body = JSON.stringify(body || {});
      }
      return fetch(url, opts).then(function(r) {
        return r.text().then(function(text) {
          var json = null;
          try { json = text ? JSON.parse(text) : null; } catch(_) {}
          if (!r.ok) {
            var msg = (json && (json.error || json.message)) || text || r.statusText;
            throw new Error(r.status + ' ' + ep + ': ' + String(msg).slice(0, 200));
          }
          return json;
        });
      });
    });
  }

  var _bridgeReady = null;
  function ensureBridge() {
    if (!_bridgeReady) _bridgeReady = waitForBridge(15000);
    return _bridgeReady;
  }

  var api = function(path, opts) {
    opts = opts || {};
    var method = (opts.method || (opts.body ? 'POST' : 'GET')).toUpperCase();
    var query = opts.query || {};
    var ep = String(path).split('?')[0];

    if (inIframe) {
      // Sandboxed iframe: direct fetch has no cookies → must use bridge
      return ensureBridge().then(function(b) {
        _log('bridge-call ' + ep);
        if (method === 'POST') return b.apiPost(ep, opts.body || {});
        return b.apiGet(ep, Object.keys(query).length ? query : undefined);
      });
    }

    // Standalone: direct fetch with credentials
    return directFetch(ep, method, query, opts.body);
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const escapeHtml = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const statusTone = (value) => {
    const s = String(value ?? '').toLowerCase();
    if (['error', 'fail', 'failed', 'dropped', 'blocked', 'high', 'critical', 'private'].some(k => s.includes(k))) return 'danger';
    if (['warning', 'defer', 'pending', 'medium'].some(k => s.includes(k))) return 'warn';
    if (['ok', 'success', 'approved', 'running', 'green', 'low'].some(k => s.includes(k))) return 'success';
    return 'info';
  };

  // ==== FE-011: DOM builder (safe alternative to innerHTML for dynamic content) ====
  function el(tag, props, children) {
    var node = document.createElement(tag);
    if (props) {
      for (var key in props) {
        if (key === 'class') node.className = props[key];
        else if (key === 'dataset') Object.assign(node.dataset, props[key]);
        else if (key.startsWith('on') && typeof props[key] === 'function') node.addEventListener(key.slice(2), props[key]);
        else if (key === 'style' && typeof props[key] === 'object') Object.assign(node.style, props[key]);
        else node.setAttribute(key, props[key]);
      }
    }
    if (children) {
      (Array.isArray(children) ? children : [children]).forEach(function(c) {
        if (c == null) return;
        node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
      });
    }
    return node;
  }

  // ==== FE-004: requestApi wrapper (uniform ok/error contract) ====
  function requestApi(route, opts) {
    opts = opts || {};
    return api(route, opts).then(function(data) {
      return { ok: true, data: data, error: null };
    }).catch(function(err) {
      return { ok: false, data: null, error: err.message || String(err) };
    });
  }

  // ==== FE-005: withLoading for write buttons ====
  function withLoading(btn, action) {
    if (!btn || btn.disabled) return Promise.resolve(null);
    var origText = btn.textContent;
    btn.disabled = true;
    btn.textContent = '处理中…';
    return Promise.resolve().then(action).then(function(r) {
      return r;
    }).catch(function(e) {
      _log('withLoading error: ' + (e && e.message));
      return null;
    }).finally(function() {
      btn.disabled = false;
      btn.textContent = origText;
    });
  }

  function errorMessage(r, fallback) {
    return (r && (r.message || r.detail || r.error)) || fallback || '失败';
  }

  // ==== FE-006: render sequencing to prevent stale overwrites ====
  var _renderSeqs = {};
  function nextSeq(key) {
    _renderSeqs[key] = (_renderSeqs[key] || 0) + 1;
    return _renderSeqs[key];
  }
  function isCurrentSeq(key, seq) {
    return _renderSeqs[key] === seq;
  }

  // ==== FE-008: modal helpers with focus trap & ARIA ====
  function openModal(id) {
    var modal = document.getElementById(id);
    if (!modal) return;
    modal.hidden = false;
    modal.setAttribute('aria-modal', 'true');
    modal._lastFocused = document.activeElement;
    var focusable = modal.querySelector('button, input, select, textarea, [tabindex]:not([tabindex="-1"])');
    if (focusable) focusable.focus();
    modal.addEventListener('keydown', trapFocus);
  }
  function closeModal(id) {
    var modal = document.getElementById(id);
    if (!modal) return;
    modal.hidden = true;
    modal.setAttribute('aria-modal', 'false');
    modal.removeEventListener('keydown', trapFocus);
    if (modal._lastFocused && modal._lastFocused.focus) modal._lastFocused.focus();
  }
  function trapFocus(e) {
    if (e.key !== 'Tab') return;
    var modal = e.currentTarget;
    var focusable = modal.querySelectorAll('button, input, select, textarea, [tabindex]:not([tabindex="-1"])');
    if (!focusable.length) return;
    var first = focusable[0], last = focusable[focusable.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
  document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
      document.querySelectorAll('.modal-backdrop:not([hidden])').forEach(function(m) { if (m.id) closeModal(m.id); });
    }
  });

  function toast(msg, type = 'ok') {
    const el = $('#toast');
    if (!el) return;
    el.textContent = msg;
    el.className = 'toast show' + (type === 'error' ? ' error' : '');
    clearTimeout(el._t);
    el._t = setTimeout(() => el.classList.remove('show'), 2400);
  }

  const todayStr = () => new Date().toISOString().slice(0, 10);

  function show(ids) { ids.split(' ').forEach(id => { const el = $('#'+id); if (el) el.style.display = ''; }); }
  function hd(ids) { ids.split(' ').forEach(id => { const el = $('#'+id); if (el) el.style.display = 'none'; }); }

  function initTopbar() {
    const dateInput = $('#worldDate');
    if (dateInput) dateInput.value = todayStr();
    $('#btnRefresh')?.addEventListener('click', () => { renderMonitor(); toast('已刷新'); });
    $('#btnReloadWorldEvents')?.addEventListener('click', () => {
      const date = $('#worldDate')?.value || todayStr();
      const source = $('#worldEventQuery')?.value.trim() || '';
      api('world/events', { query: { date, source, limit: 100, role: 'owner' } }).then(renderWorldEvents);
    });
    $('#btnReloadTimeline')?.addEventListener('click', () => {
      const date = $('#worldDate')?.value || todayStr();
      const q = $('#timelineQuery')?.value.trim() || '';
      api('world/timeline', { query: { date, q, limit: 100, role: 'owner' } }).then(renderTimeline);
    });
    $('#btnTick')?.addEventListener('click', () => {
      const btn = $('#btnTick');
      const d = $('#worldDate')?.value || todayStr();
      withLoading(btn, () => api('world/tick', { method: 'POST', body: { date: d } })).then(r => {
        if (!r) return;
        toast(r.ok ? `已推进到 ${d}` : (r.error || '推进失败'), r.ok ? 'ok' : 'error');
        renderMonitor();
      });
    });
    $('#btnMaintain')?.addEventListener('click', async () => {
      const r = await api('world/maintain', { method: 'POST' });
      toast(r.ok ? '维护完成' : (r.error || '维护失败'), r.ok ? 'ok' : 'error');
      renderMonitor();
    });
  }

  function initNavigation() {
    const primaryBtns = $$('#primaryNav .nav-btn');
    const sections = $$('.section');
    primaryBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        primaryBtns.forEach(b => { b.classList.remove('active'); b.setAttribute('aria-selected', 'false'); });
        btn.classList.add('active');
        btn.setAttribute('aria-selected', 'true');
        const target = btn.dataset.section;
        sections.forEach(s => s.classList.toggle('active', s.dataset.section === target));
        storeSet('primarySection', target);
        if (target === 'monitor') renderMonitor();
        if (target === 'control') renderControl();
        if (target === 'search') renderSearch();
        if (target === 'tools') renderTools();
      });
    });
    const initialBtn = primaryBtns.find(b => b.dataset.section === 'monitor');
    if (initialBtn) initialBtn.click();
    $$('.subnav').forEach(nav => {
      const btns = $$('.sub-btn', nav);
      const subAttr = nav.id === 'monitorSubnav' ? 'monitor'
        : nav.id === 'controlSubnav' ? 'control'
        : nav.id === 'searchSubnav' ? 'search'
        : nav.id === 'toolsSubnav' ? 'tools' : null;
      if (!subAttr) return;
      const subs = $$(`.subsection[data-${subAttr}]`);
      btns.forEach(btn => {
        btn.addEventListener('click', () => {
          btns.forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          const target = btn.dataset[subAttr];
          subs.forEach(s => s.classList.toggle('active', s.dataset[subAttr] === target));
          storeSet(subAttr + 'Sub', target);
        });
      });
      const storedSub = storeGet(subAttr + 'Sub');
      if (storedSub) {
        const t = btns.find(b => b.dataset[subAttr] === storedSub);
        if (t) t.click();
      }
    });
  }

  async function renderMonitor() {
    const mySeq = nextSeq('monitor');
    const date = $('#worldDate')?.value || todayStr();
    const names = ['state','current','fatigue','goals','assets','ledger','weather','npcs','opps','choices','rag','updateLog','summary','events','timeline'];
    const calls = [
      api('world/state'),
      api('world/current'),
      api('world/fatigue'),
      api('world/goals'),
      api('world/assets'),
      api('world/ledger', { query: { date } }),
      api('world/weather_today', { query: { date } }),
      api('world/npcs'),
      api('world/opportunities', { query: { status: 'active' } }),
      api('world/choices'),
      api('world/rag', { query: { limit: 20 } }),
      api('world/update_log', { query: { limit: 30 } }),
      api('world/summary'),
      api('world/events', { query: { date, limit: 80, role: 'owner' } }),
      api('world/timeline', { query: { date, limit: 80, role: 'owner' } }),
    ];
    const results = await Promise.allSettled(calls);
    if (!isCurrentSeq('monitor', mySeq)) { _log('stale monitor discarded'); return; }
    const errs = [];
    const data = results.map((r, i) => {
      if (r.status === 'fulfilled') return r.value;
      errs.push(`${names[i]}: ${r.reason?.message || r.reason}`);
      return null;
    });
    if (errs.length) console.error('[renderMonitor] failed endpoints:', errs);
    const [state, current, fatigue, goals, assets, ledger, weather, npcs, opps, choices, rag, updateLog, summary, events, timeline] = data;
    renderOverview(state, current, fatigue, goals, assets, ledger, weather, npcs, opps, choices);
    renderMood(fatigue, current);
    renderWorldState(state, ledger);
    renderWeather(weather, date);
    renderSkills(state);
    renderNpcs(npcs);
    renderMap();
    renderGoalsInto(goals, assets, '#goalsList', '#assetsList');
    renderGoalLifecycle();
    renderOpps(opps, choices);
    renderRag(rag);
    renderUpdateLog(updateLog);
    renderWorldEvents(events);
    renderTimeline(timeline);
    renderInterestingHighlights();
    renderDailySnapshots();
    if ($('#headerStatus')) {
      $('#headerStatus').textContent = summary?.state?.date
        ? `当前日期 ${summary.state.date} · 余额 ${summary.state?.balance ?? '?'}`
        : (state?.date ? `当前日期 ${state.date} · 余额 ${state?.balance ?? '?'}` : '世界状态已加载');
    }
    if (errs.length) toast(`${errs.length} 个端点异常: ${errs[0]}`, 'error');
  }

  function renderOverview(state, current, fatigue, goals, assets, ledger, weather, npcs, opps, choices) {
    const bal = state?.balance ?? 0;
    const fatigueVal = state?.work_fatigue ?? 0;
    const energyVal = state?.energy ?? 0;
    const rep = state?.reputation ?? 0;
    const npcCount = (npcs?.npcs || []).length;
    const goalsCount = (goals?.goals || []).length;
    const oppsCount = (opps?.opportunities || opps?.items || []).length;
    const choicesCount = (choices?.choices || []).length;
    if (!$('#overviewMetrics')) return;
    $('#overviewMetrics').innerHTML = `
      <div class="metric"><div class="metric-label">余额</div><div class="metric-value">${bal.toFixed(2)}</div><div class="metric-detail">元</div></div>
      <div class="metric gold"><div class="metric-label">疲劳</div><div class="metric-value">${(fatigueVal * 100).toFixed(0)}%</div></div>
      <div class="metric green"><div class="metric-label">能量</div><div class="metric-value">${(energyVal * 100).toFixed(0)}%</div></div>
      <div class="metric blue"><div class="metric-label">声誉</div><div class="metric-value">${(rep * 100).toFixed(0)}%</div></div>
      <div class="metric"><div class="metric-label">NPC</div><div class="metric-value">${npcCount}</div><div class="metric-detail">${goalsCount} 目标 · ${oppsCount} 机会 · ${choicesCount} 选择</div></div>
      <div class="metric gold"><div class="metric-label">今日天气</div><div class="metric-value" style="font-size:16px">${escapeHtml(weather?.weather || '晴')}</div><div class="metric-detail">${escapeHtml(weather?.temperature || '')}</div></div>
    `;
    renderCurrentState(current);
    renderEconomy(state);
    renderFatigue(fatigueVal);
    renderOverviewWeather(weather);
    renderGoalsInto(goals, assets, '#worldGoals', '#worldAssets');
    renderLedger(ledger, '#worldLedger');
    if ($('#currentUpdated')) {
      const updated = current?.date || current?.current_date || state?.current_date || state?.last_world_tick || '';
      $('#currentUpdated').textContent = updated ? `更新 ${updated}` : '';
    }
  }

  function renderCurrentState(current) {
    const el = $('#worldCurrent');
    if (!el) return;
    if (!current) { el.innerHTML = '<div class="empty">无数据</div>'; return; }
    const ms = current.mood_state || {};
    el.innerHTML = `
      <div class="curr-item"><div class="lbl">基础情绪</div><div class="val">${escapeHtml(ms.base_mood || '-')}</div></div>
      <div class="curr-item"><div class="lbl">表层情绪</div><div class="val">${escapeHtml(ms.surface_mood || '-')}</div></div>
      <div class="curr-item"><div class="lbl">能量</div><div class="val">${(current.energy || 0).toFixed(2)}</div></div>
      <div class="curr-item"><div class="lbl">财务压力</div><div class="val">${(current.financial_pressure || 0).toFixed(2)}</div></div>
      <div class="curr-item"><div class="lbl">工作疲劳</div><div class="val">${(current.work_fatigue || 0).toFixed(2)}</div></div>
      <div class="curr-item"><div class="lbl">语气引导</div><div class="val" style="font-size:12px">${escapeHtml(ms.tone_guidance || '-')}</div></div>
    `;
  }

  function renderEconomy(state) {
    const el = $('#worldEconomy');
    if (!el) return;
    if (!state) { el.innerHTML = '<div class="empty">无数据</div>'; return; }
    const b = state.budgets || {};
    const g = (k) => b[k] || 0;
    el.innerHTML = `
      <div class="bar-row"><span class="bar-label">生活费</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, g('living') / 200)}%"></div></div><span class="bar-value">${g('living').toFixed(0)}</span></div>
      <div class="bar-row"><span class="bar-label">艺术基金</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, g('art') / 200)}%"></div></div><span class="bar-value">${g('art').toFixed(0)}</span></div>
      <div class="bar-row"><span class="bar-label">旅行</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, g('travel') / 200)}%"></div></div><span class="bar-value">${g('travel').toFixed(0)}</span></div>
      <div class="bar-row"><span class="bar-label">储备</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, g('reserve') / 500)}%"></div></div><span class="bar-value">${g('reserve').toFixed(0)}</span></div>
      <div class="bar-row"><span class="bar-label">目标</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, g('goals') / 200)}%"></div></div><span class="bar-value">${g('goals').toFixed(0)}</span></div>
    `;
  }

  function renderFatigue(fatigueVal) {
    const el = $('#worldFatigue');
    if (!el) return;
    el.innerHTML = `<div class="bar-row"><span class="bar-label">工作疲劳</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, fatigueVal * 100)}%"></div></div><span class="bar-value">${(fatigueVal * 100).toFixed(0)}%</span></div>`;
  }

  function renderOverviewWeather(weather) {
    const el = $('#overviewWeather');
    if (!el) return;
    if (!weather) { el.innerHTML = '<div class="empty">无数据</div>'; return; }
    el.innerHTML = `
      <div class="curr-item"><div class="lbl">天气</div><div class="val">${escapeHtml(weather.weather || '晴')}</div></div>
      <div class="curr-item"><div class="lbl">温度</div><div class="val">${escapeHtml(weather.temperature || '-')}</div></div>
      <div class="curr-item"><div class="lbl">风力</div><div class="val">${escapeHtml(weather.wind || '微风')}</div></div>
      <div class="curr-item"><div class="lbl">活动提示</div><div class="val" style="font-size:12px">${escapeHtml(weather.hint || '-')}</div></div>
    `;
  }

  function renderGoalsInto(goals, assets, goalsSel, assetsSel) {
    const g = $(goalsSel);
    const a = $(assetsSel);
    if (g) {
      const list = (goals?.goals || []);
      if (!list.length) g.innerHTML = '<div class="empty">无目标</div>';
      else g.innerHTML = list.map(it => `<div class="item"><div class="item-title">${escapeHtml(it.name || '')}</div><div class="item-meta">${escapeHtml(it.status || 'watching')} · ${(it.price || 0).toFixed(0)}元 · 欲望 ${(it.desire || 0).toFixed(2)}</div><div class="item-body">${escapeHtml(it.progress_note || '')}</div></div>`).join('');
    }
    if (a) {
      const list = (assets?.assets || []);
      if (!list.length) a.innerHTML = '<div class="empty">无物品</div>';
      else a.innerHTML = list.map(it => `<div class="item"><div class="item-title">${escapeHtml(it.name || '')}</div><div class="item-meta">${escapeHtml(it.kind || '')} · 状态 ${((it.condition || 0) * 100).toFixed(0)}%</div></div>`).join('');
    }
  }

  function renderLedger(ledger, selector) {
    const el = $(selector);
    if (!el) return;
    const list = (ledger?.entries || []);
    if (!list.length) { el.innerHTML = '<div class="empty">无流水</div>'; return; }
    el.innerHTML = list.slice(0, 30).map(e => `<div class="item"><div class="item-title">${escapeHtml(e.description || e.source || '')}</div><div class="item-meta">${escapeHtml(e.date || '')} · ${escapeHtml(e.type || '')} · ${escapeHtml(e.category || '')}</div><div class="item-body">${(e.amount || 0).toFixed(2)}元</div></div>`).join('');
  }

  function renderMood(fatigue, current) {
    const moodBars = $('#moodBars');
    if (!moodBars) return;
    const s = current || {};
    const ms = s.mood_state || {};
    moodBars.innerHTML = `
      <div class="bar-row"><span class="bar-label">基础情绪</span><div class="bar-track"><div class="bar-fill" style="width:60%;background:var(--c-gold)"></div></div><span class="bar-value">${escapeHtml(ms.base_mood || '-')}</span></div>
      <div class="bar-row"><span class="bar-label">表层情绪</span><div class="bar-track"><div class="bar-fill" style="width:60%;background:var(--c-gold)"></div></div><span class="bar-value">${escapeHtml(ms.surface_mood || '-')}</span></div>
      <div class="bar-row"><span class="bar-label">隐藏情绪</span><div class="bar-track"><div class="bar-fill" style="width:60%;background:var(--c-gold)"></div></div><span class="bar-value">${escapeHtml(ms.hidden_mood || '-')}</span></div>
      <div class="bar-row"><span class="bar-label">能量</span><div class="bar-track"><div class="bar-fill" style="width:${(s.energy || 0) * 100}%"></div></div><span class="bar-value">${((s.energy || 0) * 100).toFixed(0)}%</span></div>
      <div class="bar-row"><span class="bar-label">疲劳</span><div class="bar-track"><div class="bar-fill" style="width:${(s.work_fatigue || 0) * 100}%;background:var(--c-red)"></div></div><span class="bar-value">${((s.work_fatigue || 0) * 100).toFixed(0)}%</span></div>
    `;
    const fs = fatigue?.history || fatigue?.items || [];
    const fatigueEl = $('#moodFatigue');
    if (fatigueEl) {
      if (!fs.length) fatigueEl.innerHTML = '<div class="empty">无疲劳数据</div>';
      else fatigueEl.innerHTML = fs.slice(0, 10).map(f => `<div class="item"><div class="item-title">${escapeHtml(f.source || f.reason || '-')}</div><div class="item-meta">${escapeHtml(f.date || '')}</div><div class="item-body">+${(f.delta || 0).toFixed(2)}</div></div>`).join('');
    }
    if ($('#moodPressure')) $('#moodPressure').innerHTML = '<div class="empty">压力趋势（更多天数后可见）</div>';
  }

  function renderWorldState(state, ledger) {
    const metrics = $('#worldStateMetrics');
    if (!metrics) return;
    // Auto-discover all state fields: render every numeric field dynamically
    var metaKeys = ['version','current_date','last_world_tick','last_daily_simulation','budgets','flags','skills'];
    var html = '';
    var keys = Object.keys(state || {}).sort();
    // Phase 1: top-level simple values
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i];
      var val = state[key];
      if (val === undefined || val === null || typeof val === 'object' || metaKeys.indexOf(key) >= 0) continue;
      var display = key === 'balance' ? val.toFixed(0) : (val * 100).toFixed(0) + '%';
      var nameMap = {balance:'余额(元)',financial_security:'财务安全感',spending_temperature:'消费温度',
        work_pressure:'工作压力',work_fatigue:'工作疲劳',autonomy_need:'自由度需求',
        reputation:'声誉',network_strength:'人脉强度',energy:'精力'};
      var label = nameMap[key] || key.replace(/_/g, ' ');
      html += '<div class="metric"><div class="metric-label">' + label + '</div><div class="metric-value">' + display + '</div></div>';
    }
    // Phase 2: budgets nested object
    var budgets = state?.budgets || {};
    var budgetKeys = Object.keys(budgets);
    if (budgetKeys.length) {
      html += '<div style="grid-column:1/-1;margin-top:8px;font-weight:700">预算分布</div>';
      budgetKeys.forEach(function(k){
        html += '<div class="metric"><div class="metric-label">' + k + '</div><div class="metric-value">' + budgets[k].toFixed(0) + '</div></div>';
      });
    }
    // Phase 3: flags
    var flags = state?.flags || {};
    var flagKeys = Object.keys(flags);
    if (flagKeys.length) {
      html += '<div style="grid-column:1/-1;margin-top:4px;font-weight:700">状态标记</div>';
      flagKeys.forEach(function(k){
        var fv = flags[k];
        var fdisplay = typeof fv === 'number' ? fv.toFixed(2) : String(fv);
        html += '<div class="metric"><div class="metric-label">' + k + '</div><div class="metric-value" style="font-size:11px">' + escapeHtml(fdisplay) + '</div></div>';
      });
    }
    // Phase 4: skills
    var skills = state?.skills || {};
    var skillKeys = Object.keys(skills);
    if (skillKeys.length) {
      var skillNameMap = {violin_skill:'小提琴',conducting_skill:'指挥',teaching_skill:'教学',music_theory:'乐理',improvisation:'即兴'};
      html += '<div style="grid-column:1/-1;margin-top:8px;font-weight:700">技能</div>';
      skillKeys.forEach(function(sk){
        html += '<div class="metric"><div class="metric-label">' + (skillNameMap[sk] || sk) + '</div><div class="metric-value">' + skills[sk].toFixed(0) + '</div></div>';
      });
    }
    metrics.innerHTML = html;
    renderLedger({ entries: (ledger?.entries || []) }, '#stateLedger');
    if ($('#stateSecurity')) $('#stateSecurity').innerHTML = `<div class="curr-item"><div class="lbl">财务安全感</div><div class="val">${((state?.financial_security || 0) * 100).toFixed(0)}%</div></div>`;
    if ($('#stateBudgets')) {
      const b = state?.budgets || {};
      $('#stateBudgets').innerHTML = Object.entries(b).map(([k, v]) => `<div class="bar-row"><span class="bar-label">${k}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, v / 300)}%"></div></div><span class="bar-value">${v.toFixed(0)}</span></div>`).join('');
    }
  }

  function renderSkills(state) {
    api('music/repertoire').then(d => {
      var el = $('#skillsRep');
      if (!el || !d?.ok) return;
      var rep = d?.repertoire || [];
      if (!rep.length) { el.innerHTML = '<div class="empty">无曲目数据</div>'; return; }
      el.innerHTML = rep.map(p => 
        '<div class="item"><div class="item-title">' + escapeHtml(p.composer || '') + ' — ' + escapeHtml(p.name || '') + '</div>'
        + '<div class="item-meta">' + escapeHtml(p.kind || '') + ' · 熟练度: ' + ((p.mastery || 0) * 100).toFixed(0) + '%</div></div>'
      ).join('');
    }).catch(function() {});
    api('world/diary_style').then(d => {
      var el = $('#stylePanel');
      if (!el || !d?.ok) return;
      var s = d?.diary_style || {};
      var labels = { vocabulary_richness: '词汇丰富度', emotional_depth: '情感深度', self_reflection_freq: '自省频率', paragraph_length: '段落长度', metaphor_usage: '隐喻使用' };
      var html = '<div class="item"><div class="item-title">日记风格演化</div>';
      for (var k in labels) { html += '<div class="bar-row"><span class="bar-label">' + labels[k] + '</span><div class="bar-track"><div class="bar-fill" style="width:' + Math.min(100, (s[k] || 0) * 100) + '%"></div></div><span class="bar-value">' + (s[k] || 0).toFixed(2) + '</span></div>'; }
      html += '</div>';
      el.innerHTML = html;
    }).catch(function() {});
  }

function renderWeather(weather, date) {
    if (!weather) {
      if ($('#weatherCurrent')) $('#weatherCurrent').innerHTML = '<div class="empty">无天气数据</div>';
      return;
    }
    if ($('#weatherCurrent')) {
      $('#weatherCurrent').innerHTML = `
        <div class="metric"><div class="metric-label">天气</div><div class="metric-value" style="font-size:18px">${escapeHtml(weather.weather || '晴')}</div></div>
        <div class="metric gold"><div class="metric-label">温度</div><div class="metric-value" style="font-size:18px">${escapeHtml(weather.temperature || '-')}</div></div>
        <div class="metric blue"><div class="metric-label">风力</div><div class="metric-value" style="font-size:18px">${escapeHtml(weather.wind || '微风')}</div></div>
        <div class="metric"><div class="metric-label">活动提示</div><div class="metric-value" style="font-size:13px">${escapeHtml(weather.hint || '-')}</div></div>
      `;
    }
    api('world/weather_forecast', { query: { days: 7 } }).then(fc => {
      const forecast = $('#weatherForecast');
      if (!forecast) return;
      const items = fc?.forecast || [];
      if (!items.length) { forecast.innerHTML = '<div class="empty">无预报</div>'; return; }
      forecast.innerHTML = items.map(w => `<div class="item ${w.extreme ? 'important' : ''}"><div class="item-title">${escapeHtml(w.date)} · ${escapeHtml(w.weather)}</div><div class="item-meta">${escapeHtml(w.temperature || '')}</div>${w.extreme ? `<div class="item-body" style="color:var(--c-red-deep)">⚡ 极端天气</div>` : ''}</div>`).join('');
    }).catch(() => { if ($('#weatherForecast')) $('#weatherForecast').innerHTML = '<div class="empty">无预报</div>'; });
    if ($('#weatherExtreme')) {
      const isExtreme = weather.extreme || ['雷暴', '冰雹', '大雪'].includes(weather.weather);
      $('#weatherExtreme').innerHTML = isExtreme ? `<div class="note" style="border-left-color:var(--c-red)">⚡ 当前为极端天气（${escapeHtml(weather.weather)}）</div>` : '<div class="empty">当前无极端天气</div>';
    }
    if ($('#weatherSeason')) $('#weatherSeason').innerHTML = `<div class="curr-item"><div class="lbl">季节</div><div class="val">${escapeHtml(weather.season || '-')}</div></div><div class="curr-item"><div class="lbl">温度</div><div class="val">${escapeHtml(weather.temperature || '-')}</div></div>`;
    if ($('#weatherDetail')) $('#weatherDetail').innerHTML = `<div class="curr-item"><div class="lbl">风力</div><div class="val">${escapeHtml(weather.wind || '微风')}</div></div><div class="curr-item"><div class="lbl">活动建议</div><div class="val" style="font-size:12px">${escapeHtml(weather.hint || '-')}</div></div>`;
  }

  function renderNpcs(npcs) {
    const imp = $('#importantNpcList');
    const norm = $('#normalNpcList');
    const story = $('#npcStorylineList');
    const all = (npcs?.npcs || []);
    const impList = all.filter(n => n.sub_type === 'important');
    const normList = all.filter(n => n.sub_type !== 'important');

    if (imp) {
      if (!impList.length) imp.innerHTML = '<div class="empty">无重要NPC</div>';
      else imp.innerHTML = impList.map(n => `<div class="item important" data-npc-id="${escapeHtml(n.id)}">
        <div class="item-title">${escapeHtml(n.name)} <span class="badge red">${escapeHtml(n.movement_type || 'fixed')}</span></div>
        <div class="item-meta">${escapeHtml(n.role || '')}</div>
        <div class="item-body">${escapeHtml(n.current_state || '')}</div>
        <div class="item-meta">家: ${escapeHtml(n.home_grid || '-')} · 信任 ${(n.trust || 0).toFixed(2)} · 压力 ${(n.pressure || 0).toFixed(2)}</div>
        <div class="item-actions">
          <button class="btn small" data-action="view-profile" data-npc-id="${escapeHtml(n.id)}">查看档案</button>
          <button class="btn small" data-action="read-npc-diary" data-npc-id="${escapeHtml(n.id)}">最近日记</button>
          <button class="btn small" data-action="set-outline" data-npc-id="${escapeHtml(n.id)}">注入大纲</button>
        </div>
      </div>`).join('');
    }
    if (norm) {
      if (!normList.length) norm.innerHTML = '<div class="empty">无普通NPC</div>';
      else norm.innerHTML = normList.slice(0, 30).map(n => `<div class="item" data-npc-id="${escapeHtml(n.id)}">
        <div class="item-title">${escapeHtml(n.name)}</div>
        <div class="item-meta">${escapeHtml(n.role || '')}</div>
        <div class="item-body">${escapeHtml(n.current_state || '').slice(0, 80)}</div>
        <div class="item-actions">
          <button class="btn small" data-action="view-profile" data-npc-id="${escapeHtml(n.id)}">档案</button>
          <button class="btn small" data-action="rename-npc" data-npc-id="${escapeHtml(n.id)}">改名</button>
        </div>
      </div>`).join('');
    }
    if (story) {
      story.innerHTML = impList.slice(0, 6).map(n => `<div class="item">
        <div class="item-title">${escapeHtml(n.name)}</div>
        <div class="item-body" style="font-size:11.5px">${escapeHtml(n.recent_story || '').slice(0, 100)}</div>
        <div class="item-actions"><button class="btn small" data-action="view-storyline" data-npc-id="${escapeHtml(n.id)}">故事线</button></div>
      </div>`).join('');
    }
  }

  function renderMap() {
    const grid = $('#mapGrid');
    if (!grid) return;
    api('npc/map').then(d => {
      const cells = d?.cells || {};
      const npcMap = d?.npc_map || {};
      const items = [];
      for (let r = 0; r < 6; r++) {
        for (let c = 0; c < 6; c++) {
          const key = r + ',' + c;
          const cell = cells[key] || {};
          const cellNpcs = npcMap[key] || { important: [], normal: [] };
          const roamer = cell.owner_npc_id ? ' has-roaming' : '';
          items.push('<div class="map-cell' + roamer + '" data-coord="' + key + '" role="button" tabindex="0" aria-label="' + escapeHtml(cell.name || key) + '">'
            + '<div class="map-cell-name">' + escapeHtml(cell.name || key) + '</div>'
            + renderMapNpcs(cellNpcs)
            + '</div>');
        }
      }
      grid.innerHTML = items.join('');
      $$('.map-cell', grid).forEach(el => {
        el.addEventListener('click', () => selectMapCell(el, grid));
        el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectMapCell(el, grid); } });
      });

      function selectMapCell(el, grid) {
        $$('.map-cell', grid).forEach(x => x.classList.remove('selected'));
        el.classList.add('selected');
        const coord = el.dataset.coord;
        api('npc/grid', { query: { coord } }).then(detail => {
          const panel = $('#mapCellDetail');
          if (!panel) return;
          var html = '<h3 class="section-title">' + escapeHtml(detail.name || coord) + '</h3>'
            + '<p class="subtle">' + escapeHtml(detail.description || '') + '</p>'
            + '<div class="detail-meta">'
            + '<span><b>面积:</b> ' + escapeHtml(detail.size_estimate || '-') + '</span>'
            + '<span><b>步行:</b> ' + escapeHtml(detail.walk_time || '-') + '</span>'
            + '<span><b>温度:</b> ' + escapeHtml(detail.temperature || '-') + '</span>'
            + '<span><b>经济:</b> ' + escapeHtml(detail.economy || '-') + '</span>'
            + '<span><b>人口:</b> ' + escapeHtml(detail.population_density || '-') + '</span>'
            + '</div>';
          var lms = detail.landmarks || detail.buildings || [];
          if (lms.length) {
            html += '<h3 class="section-title" style="margin-top:10px">地标建筑 (' + lms.length + ')</h3>';
            lms.forEach(function(lm, i) {
              var desc = lm.description || lm.purpose || '';
              var shortDesc = desc.length > 80 ? desc.slice(0, 80) + '…' : desc;
              html += '<div class="lm-card" data-lm-idx="' + i + '">'
                + '<div class="lm-head" onclick="this.parentNode.classList.toggle(\'open\')">'
                + '<span class="lm-name">' + escapeHtml(lm.name) + '</span>'
                + (lm.type ? '<span class="badge outline">' + escapeHtml(lm.type) + '</span>' : '')
                + '</div>'
                + '<div class="lm-body">' + escapeHtml(desc) + '</div>'
                + '</div>';
            });
          }
          panel.innerHTML = html;
        });
      }
    });
  }

  function renderMapNpcs(cellNpcs) {
    var html = '';
    var imp = cellNpcs.important || [];
    var nor = cellNpcs.normal || [];
    imp.forEach(function(n) {
      html += '<div class="map-npc-imp" title="' + escapeHtml(n.role || '') + '">'
        + '<span class="map-npc-imp-name">' + escapeHtml(n.name) + '</span>'
        + (n.role ? '<span class="map-npc-imp-role">' + escapeHtml(n.role.slice(0, 8)) + '</span>' : '')
        + '</div>';
    });
    if (nor.length) {
      html += '<div class="map-npc-normal">' + nor.map(function(n) { return escapeHtml(n.name); }).join(' · ') + '</div>';
    }
    return html;
  }

  function renderMapIntoControl() {
    const grid = $('#mapGridControl');
    if (!grid) return;
    api('npc/map').then(d => {
      const cells = d?.cells || {};
      const npcMap = d?.npc_map || {};
      const items = [];
      for (let r = 0; r < 6; r++) {
        for (let c = 0; c < 6; c++) {
          const key = r + ',' + c;
          const cell = cells[key] || {};
          const cellNpcs = npcMap[key] || { important: [], normal: [] };
          items.push('<div class="map-cell" data-coord="' + key + '">'
            + '<div class="map-cell-name">' + escapeHtml(cell.name || key) + '</div>'
            + renderMapNpcs(cellNpcs)
            + '</div>');
        }
      }
      grid.innerHTML = items.join('');
    });
  }

  function renderOpps(opps, choices) {
    const opEl = $('#worldOpportunities');
    if (opEl) {
      const list = (opps?.opportunities || opps?.items || []);
      if (!list.length) opEl.innerHTML = '<div class="empty">无当前机会</div>';
      else opEl.innerHTML = list.map(o => `<div class="item"><div class="item-title">${escapeHtml(o.title || '')} <span class="badge ${o.cost > 0 ? 'gold' : 'green'}">${o.cost > 0 ? '花费' : '收入'} ${(o.cost || o.income || 0).toFixed(0)}</span></div><div class="item-meta">${escapeHtml(o.kind || '')} · 截止 ${escapeHtml(o.expires_at || '-')}</div><div class="item-body">${escapeHtml(o.description || '')}</div></div>`).join('');
    }
    const chEl = $('#worldChoices');
    if (chEl) {
      const list = (choices?.choices || []);
      if (!list.length) chEl.innerHTML = '<div class="empty">无待处理选择</div>';
      else chEl.innerHTML = list.map(c => `<div class="item important"><div class="item-title">${escapeHtml(c.title || '')}</div><div class="item-body">${escapeHtml(c.text || '')}</div></div>`).join('');
    }
  }

  function renderRag(rag) {
    const el = $('#worldRag');
    if (!el) return;
    const list = (rag?.entries || []);
    if (!list.length) { el.innerHTML = '<div class="empty">无叙事记忆</div>'; return; }
    el.innerHTML = list.map(r => `<div class="item"><div class="item-title">${escapeHtml(r.title || r.text || '').slice(0, 60)}</div><div class="item-meta">${escapeHtml(r.date || '')} · ${escapeHtml(r.kind || '')}</div><div class="item-body" style="font-size:11.5px">${escapeHtml(r.text || '').slice(0, 200)}</div></div>`).join('');
  }

  function renderUpdateLog(log) {
    const el = $('#worldUpdateLog');
    if (!el) return;
    const list = (log?.updates || log?.entries || []);
    if (!list.length) { el.innerHTML = '<div class="empty">无日志</div>'; return; }
    el.innerHTML = list.slice(0, 30).map(e => `<div class="item"><div class="item-title">${escapeHtml(e.title || e.text || '').slice(0, 60)}</div><div class="item-meta">${escapeHtml(e.date || '')} · ${escapeHtml(e.kind || '')}</div></div>`).join('');
  }

  function renderWorldEvents(data) {
    const el = $('#worldEventsList');
    if (!el) return;
    const list = data?.events || data?.items || [];
    if (!list.length) { el.innerHTML = '<div class="empty">无可见世界事件</div>'; return; }
    el.innerHTML = list.slice(0, 80).map(e => {
      const importance = Number(e.importance ?? 0);
      const tone = importance >= 0.75 ? 'danger' : importance >= 0.45 ? 'warn' : statusTone(e.sensitivity || e.source);
      return `<div class="item tone-${tone}">
      <div class="item-title">${escapeHtml(e.title || e.type || '')} <span class="badge">${escapeHtml(e.source || '')}</span></div>
      <div class="item-meta">${escapeHtml([e.date, e.time, e.sensitivity].filter(Boolean).join(' · '))} · importance ${escapeHtml(e.importance ?? '-')}</div>
      <div class="item-body">${escapeHtml(e.summary || '')}</div>
    </div>`;
    }).join('');
  }

  function renderTimeline(data) {
    const el = $('#worldTimelineList');
    if (!el) return;
    const list = data?.items || data?.timeline || [];
    if (!list.length) { el.innerHTML = '<div class="empty">无时间线条目</div>'; return; }
    el.innerHTML = list.slice(0, 80).map(t => `<div class="item tone-${statusTone(t.sensitivity || t.kind || t.source)}">
      <div class="item-title">${escapeHtml(t.title || t.kind || '')} <span class="badge gold">${escapeHtml(t.source || '')}</span></div>
      <div class="item-meta">${escapeHtml([t.date, t.start_time, t.end_time, t.sensitivity].filter(Boolean).join(' · '))}</div>
      <div class="item-body">${escapeHtml(t.summary || t.reply_hint || '')}</div>
    </div>`).join('');
  }

  // ════════════════════════════════════════
  //  控制台
  // ════════════════════════════════════════
  let _importantNpcList = [];

  async function renderControl() {
    const mySeq = nextSeq('control');
    const results = await Promise.allSettled([
      loadImportantNpcs(),
      renderImportantNpcList(),
      renderCalendarControl(),
      renderVarLibs(),
      renderControlOpps(),
      renderControlChoices(),
      renderNickname(),
      renderLibraryTemplates(),
      renderDiaryPrompts(),
      refreshThinkingStatus(true),
    ]);
    if (!isCurrentSeq('control', mySeq)) { _log('stale control discarded'); return; }
    results.filter(r => r.status === 'rejected').forEach((r, i) => _log('control subtask ' + i + ' failed: ' + (r.reason?.message || r.reason)));
    renderMapIntoControl();
  }

  async function loadImportantNpcs() {
    const r = await api('npc/important_list');
    _importantNpcList = r?.npcs || [];
    const opts = _importantNpcList.map(n => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.name)}</option>`).join('');
    ['outlineNpcSelect', 'evtLibNpc', 'npcDiaryGenSelect', 'searchNpcSelect', 'npcDiarySelect', 'promptNpcSelect'].forEach(id => {
      const el = $('#' + id);
      if (el) el.innerHTML = opts;
    });
  }

  function renderImportantNpcList() {
    const el = $('#impList');
    if (!el) return;
    if (!_importantNpcList.length) { el.innerHTML = '<div class="empty">无重要NPC</div>'; return; }
    el.innerHTML = _importantNpcList.map(n => `<div class="item important" data-imp-id="${escapeHtml(n.id)}">
      <div class="item-title">${escapeHtml(n.name)} <span class="badge ${n.active ? 'green' : 'gray'}">${n.active ? '启用' : '禁用'}</span></div>
      <div class="item-meta">${escapeHtml(n.role || '')} · 格子 ${escapeHtml(n.home_grid || '-')}</div>
      <div class="item-body">${escapeHtml(n.current_state || '').slice(0, 80)}</div>
      <div class="item-actions">
        <button class="btn small" data-action="imp-toggle" data-imp-id="${escapeHtml(n.id)}">${n.active ? '禁用' : '启用'}</button>
        <button class="btn small" data-action="imp-outline" data-imp-id="${escapeHtml(n.id)}">注入大纲</button>
        <button class="btn small" data-action="imp-profile" data-imp-id="${escapeHtml(n.id)}">档案</button>
      </div>
    </div>`).join('');
  }

  function initControl() {
    initNicknameControls();
    $('#btnAddImp')?.addEventListener('click', async () => {
      const body = {
        id: $('#impId')?.value.trim() || '',
        name: $('#impName')?.value.trim() || '',
        role: $('#impRole')?.value.trim() || '',
        home_grid: $('#impGrid')?.value.trim() || '',
        movement_type: $('#impMove')?.value || 'fixed',
      };
      if (!body.id || !body.name || !body.home_grid) { toast('请填写 ID/名称/格子', 'error'); return; }
      const r = await api('npc/important_add', { body });
      if (r.ok) { toast('已添加'); if ($('#impId')) $('#impId').value = ''; if ($('#impName')) $('#impName').value = ''; if ($('#impRole')) $('#impRole').value = ''; if ($('#impGrid')) $('#impGrid').value = ''; }
      else toast(r.error || '添加失败', 'error');
      await loadImportantNpcs();
      renderImportantNpcList();
    });
    $('#btnSetOutline')?.addEventListener('click', async () => {
      const r = await api('npc/outline_set', { body: { npc_id: $('#outlineNpcSelect')?.value, slot: $('#outlineSlot')?.value, text: $('#outlineText')?.value } });
      if (r.ok) { toast('大纲已注入'); if ($('#outlineText')) $('#outlineText').value = ''; }
      else toast(r.error || '注入失败', 'error');
    });
    $('#btnGetOutline')?.addEventListener('click', async () => {
      const r = await api('npc/outline_get', { query: { npc_id: $('#outlineNpcSelect')?.value } });
      if ($('#outlineView')) $('#outlineView').textContent = JSON.stringify(r, null, 2);
    });
    $('#btnClearOutline')?.addEventListener('click', async () => {
      const r = await api('npc/outline_clear', { body: { npc_id: $('#outlineNpcSelect')?.value, slot: 'all' } });
      if (r.ok) { toast('已清除'); if ($('#outlineView')) $('#outlineView').textContent = ''; }
      else toast(r.error || '清除失败', 'error');
    });
    $('#btnSetJoint')?.addEventListener('click', async () => {
      const targets = $('#jointTargets')?.value.trim() || '';
      const text = $('#jointText')?.value || '';
      if (!targets || !text) { toast('请填写目标与大纲', 'error'); return; }
      const r = await api('npc/outline_set_joint', { body: { targets, text } });
      if (r.ok) { toast(`已注入 ${(r.targets || []).length} NPC 联合大纲`); if ($('#jointTargets')) $('#jointTargets').value = ''; if ($('#jointText')) $('#jointText').value = ''; }
      else toast(r.error || '注入失败', 'error');
    });
    $('#btnReloadImp')?.addEventListener('click', async () => { await loadImportantNpcs(); renderImportantNpcList(); });

    $('#btnAddBld')?.addEventListener('click', async () => {
      const body = {
        coord: $('#addBldCoord')?.value.trim() || '',
        name: $('#addBldName')?.value.trim() || '',
        purpose: $('#addBldPurpose')?.value.trim() || '',
        description: $('#addBldDesc')?.value.trim() || '',
      };
      if (!body.coord || !body.name) { toast('请填写坐标和建筑名', 'error'); return; }
      const r = await api('npc/add_building', { body });
      if (r.ok) { toast('已添加建筑'); if ($('#addBldName')) $('#addBldName').value = ''; if ($('#addBldPurpose')) $('#addBldPurpose').value = ''; if ($('#addBldDesc')) $('#addBldDesc').value = ''; }
      else toast(r.error || '添加失败', 'error');
      renderMap();
      renderMapIntoControl();
    });
    $('#btnReloadMap')?.addEventListener('click', () => { renderMap(); renderMapIntoControl(); });

    $('#btnReloadEvtLib')?.addEventListener('click', loadEventLib);
    $('#evtLibNpc')?.addEventListener('change', loadEventLib);
    $('#evtLibCat')?.addEventListener('change', loadEventLib);
    $('#btnSaveEvtTpl')?.addEventListener('click', saveEventTemplate);
    $('#btnDeleteEvtTpl')?.addEventListener('click', () => deleteEventTemplate($('#evtTplId')?.value));
    $('#btnClearEvtTpl')?.addEventListener('click', () => {
      if ($('#evtTplId')) $('#evtTplId').value = '';
      if ($('#evtTplName')) $('#evtTplName').value = '';
      if ($('#evtTplJson')) $('#evtTplJson').value = '';
      if ($('#evtTplCat')) $('#evtTplCat').value = 'workday';
      if ($('#evtLibStatus')) $('#evtLibStatus').textContent = '已清空';
    });

    $('#btnReloadActLib')?.addEventListener('click', loadActivityLib);
    $('#actLibCat')?.addEventListener('change', loadActivityLib);
    $('#btnSaveActTpl')?.addEventListener('click', saveActivityTemplate);
    $('#btnDeleteActTpl')?.addEventListener('click', deleteActivityTemplate);
    $('#btnLoadPhrolovaPrompt')?.addEventListener('click', loadPhrolovaPrompt);
    $('#phrolovaPromptFile')?.addEventListener('change', loadPhrolovaPrompt);
    $('#btnSavePhrolovaPrompt')?.addEventListener('click', savePhrolovaPrompt);
    $('#btnLoadNpcPrompt')?.addEventListener('click', loadNpcPrompt);
    $('#promptNpcSelect')?.addEventListener('change', loadNpcPrompt);
    $('#btnSaveNpcPrompt')?.addEventListener('click', saveNpcPrompt);

    $('#btnGenNpcDiary')?.addEventListener('click', async () => {
      const body = {
        npc_id: $('#npcDiaryGenSelect')?.value,
        date: $('#npcDiaryGenDate')?.value || $('#worldDate')?.value,
      };
      const btn = $('#btnGenNpcDiary');
      const status = $('#npcDiaryGenStatus');
      if (status) status.textContent = '生成中，请稍候...';
      withLoading(btn, () => api('npc/diary_generate', { method: 'POST', body })).then(r => {
        if (!r) {
          if (status) status.textContent = '生成请求失败';
          toast('NPC 日记生成请求失败', 'error');
          return;
        }
        if (status) status.textContent = r.ok ? `已生成：${(r.preview || '').slice(0, 160)}` : (r.message || r.error || '生成失败');
        if (r.ok) {
          toast('NPC 日记生成完成');
          loadNpcDiaryNpcList();
          if (body.npc_id) selectNpcDiary(body.npc_id);
        } else {
          toast(r.message || r.error || 'NPC 日记生成失败', 'error');
        }
      });
    });
    $('#btnGenAllNpcDiaries')?.addEventListener('click', async () => {
      const btn = $('#btnGenAllNpcDiaries');
      const status = $('#batchDiaryStatus');
      if (status) status.textContent = '批量生成中，请稍候...';
      withLoading(btn, () => api('npc/diary_generate_all', { method: 'POST', body: { date: $('#worldDate')?.value } })).then(r => {
        if (!r) {
          if (status) status.textContent = '批量生成请求失败';
          toast('批量生成请求失败', 'error');
          return;
        }
        if (status) status.textContent = r.ok
          ? `已生成 ${r.generated || 0} 篇，跳过 ${r.skipped || 0} 篇，错误 ${r.errors || 0} 个`
          : (r.message || r.error || '失败');
        if (r.ok) {
          toast(`批量生成完成 ${r.generated || 0} 篇`);
          loadNpcDiaryNpcList();
        } else {
          toast(r.message || r.error || '批量生成失败', 'error');
        }
      });
    });

    $('#btnAddCal')?.addEventListener('click', async () => {
      const r = await api('calendar/manage', { body: { date: $('#calDate')?.value, name: $('#calName')?.value, type: $('#calType')?.value || 'custom', description: $('#calDesc')?.value, action: 'add' } });
      if (r.ok) { toast('已添加日历事件'); if ($('#calName')) $('#calName').value = ''; if ($('#calType')) $('#calType').value = ''; if ($('#calDesc')) $('#calDesc').value = ''; }
      else toast(r.error || '失败', 'error');
      renderCalendarControl();
    });
    $('#btnOpenCalendarDelete')?.addEventListener('click', () => openCalendarDeleteModal());

    $('#btnRunTick')?.addEventListener('click', () => {
      const btn = $('#btnRunTick');
      withLoading(btn, () => api('world/tick', { body: { date: $('#tickDate')?.value || $('#worldDate')?.value, mode: $('#tickMode')?.value, force: $('#tickForce')?.checked } })).then(r => {
        if (!r) return;
        if ($('#tickStatus')) {
          $('#tickStatus').textContent = r.ok
            ? `推进完成：${r.mode || 'non-llm'}，时间线 ${r.snapshot?.timeline_count ?? '-'} 段，事件 ${r.snapshot?.events_count ?? '-'} 条，流水 ${r.snapshot?.money_changes_count ?? '-'} 条`
            : errorMessage(r, '推进失败');
        }
        if (r.ok) toast('推进完成');
        else toast(errorMessage(r, '推进失败'), 'error');
      });
    });
    $('#btnRunMaintain')?.addEventListener('click', () => {
      const btn = $('#btnRunMaintain');
      withLoading(btn, () => api('world/maintain', { method: 'POST' })).then(r => {
        if (!r) return;
        if ($('#tickStatus')) $('#tickStatus').textContent = r.ok ? '维护完成' : (r.error || '失败');
      });
    });
    $('#btnAutoLlmOn')?.addEventListener('click', async () => {
      const r = await api('config/runtime', { method: 'POST', body: { automation: { auto_llm_world_tick: true } } });
      if ($('#autoLlmStatus')) $('#autoLlmStatus').textContent = r.ok ? '已开启' : (r.error || '失败');
    });
    $('#btnAutoLlmOff')?.addEventListener('click', async () => {
      const r = await api('config/runtime', { method: 'POST', body: { automation: { auto_llm_world_tick: false } } });
      if ($('#autoLlmStatus')) $('#autoLlmStatus').textContent = r.ok ? '已关闭' : (r.error || '失败');
    });
    $('#btnAutoLlmStatus')?.addEventListener('click', async () => {
      const r = await api('config/runtime');
      const flag = r?.config?.automation?.auto_llm_world_tick;
      if ($('#autoLlmStatus')) $('#autoLlmStatus').textContent = flag ? '当前：开启' : '当前：关闭';
    });
    $('#btnRegenDiary')?.addEventListener('click', () => generateDiaryFromUi($('#btnRegenDiary'), $('#regenDiaryStatus')));
    $('#btnRunThinking')?.addEventListener('click', () => runThinkingFromControl());
    $('#btnThinkingStatus')?.addEventListener('click', () => refreshThinkingStatus(false));

    $$('#controlOppTabs .seg').forEach(seg => {
      seg.addEventListener('click', () => {
        $$('#controlOppTabs .seg').forEach(x => x.classList.remove('active'));
        seg.classList.add('active');
        renderControlOpps(seg.dataset.status);
      });
    });
  }

  async function refreshThinkingStatus(silent) {
    const el = $('#thinkingStatus');
    if (!el) return;
    try {
      const r = await api('thinking/status');
      if (!r?.ok) {
        el.textContent = errorMessage(r, '思考状态读取失败');
        if (!silent) toast(el.textContent, 'error');
        return;
      }
      const state = r.running ? '运行中' : '空闲';
      const remain = Number(r.remaining_seconds || 0);
      const report = r.has_report ? '有待读报告' : '无待读报告';
      el.textContent = `当前：${state}${remain ? `，剩余约 ${remain} 秒` : ''}，${report}`;
    } catch (e) {
      el.textContent = '思考状态读取失败';
      if (!silent) toast('思考状态读取失败', 'error');
    }
  }

  async function runThinkingFromControl() {
    const btn = $('#btnRunThinking');
    const el = $('#thinkingStatus');
    if (el) el.textContent = '正在启动思考时间...';
    withLoading(btn, () => api('thinking/run', { method: 'POST' })).then(r => {
      if (!r) return;
      if (r.ok && r.started) {
        toast('思考时间已启动');
        refreshThinkingStatus(true);
      } else if (r.ok) {
        const text = r.reason === 'already_running' ? '已经在思考中' : (r.reason || '未启动');
        if (el) el.textContent = text;
        toast(text, r.reason === 'already_running' ? 'warn' : 'error');
      } else {
        const msg = errorMessage(r, '思考时间启动失败');
        if (el) el.textContent = msg;
        toast(msg, 'error');
      }
    });
  }

  async function loadEventLib() {
    const r = await api('npc/event_lib', { query: { npc_id: $('#evtLibNpc')?.value, category: $('#evtLibCat')?.value } });
    const list = r?.events || [];
    const el = $('#evtLibList');
    if (!el) return;
    if (!list.length) { el.innerHTML = '<div class="empty">该 NPC 无事件模板</div>'; return; }
    el.innerHTML = list.map(t => `<div class="item" data-tpl-id="${escapeHtml(t.id)}">
      <div class="item-title">${escapeHtml(t.name)} <span class="badge outline">${escapeHtml(t.category || '')}</span></div>
      <div class="item-actions">
        <button class="btn small" data-action="edit-evt-tpl" data-tpl-id="${escapeHtml(t.id)}">编辑</button>
        <button class="btn small danger" data-action="del-evt-tpl" data-tpl-id="${escapeHtml(t.id)}">删除</button>
      </div>
    </div>`).join('');
    $$('[data-action="edit-evt-tpl"]', el).forEach(b => b.addEventListener('click', () => loadEventTemplate(b.dataset.tplId)));
    $$('[data-action="del-evt-tpl"]', el).forEach(b => b.addEventListener('click', () => deleteEventTemplate(b.dataset.tplId)));
  }

  function loadEventTemplate(tplId) {
    api('npc/event_lib', { query: { npc_id: $('#evtLibNpc')?.value } }).then(r => {
      const t = (r.events || []).find(x => x.id === tplId);
      if (!t) return;
      if ($('#evtTplId')) $('#evtTplId').value = t.id;
      if ($('#evtTplCat')) $('#evtTplCat').value = t.category || 'workday';
      if ($('#evtTplName')) $('#evtTplName').value = t.name || '';
      if ($('#evtTplJson')) $('#evtTplJson').value = JSON.stringify(t, null, 2);
      $('#evtTplJson')?.focus();
    });
  }

  async function saveEventTemplate() {
    const id = $('#evtTplId')?.value;
    const cat = $('#evtTplCat')?.value;
    let body;
    try {
      const fullTpl = JSON.parse($('#evtTplJson')?.value);
      body = { npc_id: $('#evtLibNpc')?.value, category: cat, template: fullTpl };
      if (id) body.template.id = id;
    } catch (e) { toast('JSON 格式错误', 'error'); return; }
    const r = await api('npc/event_lib_save', { body });
    if (r.ok) { toast(id ? '已更新' : '已新增'); loadEventLib(); }
    else toast(r.error || '保存失败', 'error');
  }

  async function deleteEventTemplate(tplId) {
    if (!tplId) { toast('请先选择模板', 'error'); return; }
    if (!confirm('确定删除该事件模板？')) return;
    const r = await api('npc/event_lib_delete', { body: { npc_id: $('#evtLibNpc')?.value, tpl_id: tplId } });
    if (r.ok) { toast('已删除'); loadEventLib(); }
    else toast(r.error || '失败', 'error');
  }

  async function loadActivityLib() {
    const cat = $('#actLibCat')?.value;
    if ($('#actLibStatus')) $('#actLibStatus').textContent = '正在加载活动模板...';
    let r;
    try {
      r = await api('activity_lib', { query: { category: cat } });
    } catch (e) {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = e.message || '活动模板加载失败';
      if ($('#actLibList')) $('#actLibList').innerHTML = '<div class="empty">活动模板加载失败</div>';
      return;
    }
    if (r && r.ok === false) {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = r.error || '活动模板加载失败';
      if ($('#actLibList')) $('#actLibList').innerHTML = '<div class="empty">活动模板加载失败</div>';
      return;
    }
    const list = r?.templates || [];
    const el = $('#actLibList');
    if (!el) return;
    if (!list.length) {
      el.innerHTML = '<div class="empty">无模板</div>';
      if ($('#actLibStatus')) $('#actLibStatus').textContent = '当前分类没有活动模板';
      return;
    }
    el.innerHTML = list.map(t => `<div class="item">
      <div class="item-title">${escapeHtml(t.name)} <span class="badge outline">权重 ${escapeHtml(t.weight || 1)}</span></div>
      <div class="item-actions">
        <button class="btn small" data-action="edit-act-tpl" data-tpl-id="${escapeHtml(t.id)}">编辑</button>
        <button class="btn small danger" data-action="del-act-tpl" data-tpl-id="${escapeHtml(t.id)}">删除</button>
      </div>
    </div>`).join('');
    $$('[data-action="edit-act-tpl"]', el).forEach(b => b.addEventListener('click', () => {
      const t = list.find(x => x.id === b.dataset.tplId);
      if ($('#actTplId')) $('#actTplId').value = t.id;
      if ($('#actTplName')) $('#actTplName').value = t.name || '';
      if ($('#actTplWeight')) $('#actTplWeight').value = t.weight || 1;
      if ($('#actTplJson')) $('#actTplJson').value = JSON.stringify(t, null, 2);
      if ($('#actLibStatus')) $('#actLibStatus').textContent = `正在编辑：${t.name || t.id}`;
      $('#actTplJson')?.focus();
    }));
    $$('[data-action="del-act-tpl"]', el).forEach(b => b.addEventListener('click', async () => {
      if (!confirm('删除？')) return;
      if ($('#actLibStatus')) $('#actLibStatus').textContent = '正在删除活动模板...';
      const r = await api('activity_lib_delete', { body: { category: cat, tpl_id: b.dataset.tplId } });
      if (r.ok) { toast('已删除'); if ($('#actLibStatus')) $('#actLibStatus').textContent = '活动模板已删除'; loadActivityLib(); }
      else { if ($('#actLibStatus')) $('#actLibStatus').textContent = r.error || '删除失败'; toast(r.error || '失败', 'error'); }
    }));
    if ($('#actLibStatus')) $('#actLibStatus').textContent = `已加载 ${list.length} 个活动模板`;
  }

  async function saveActivityTemplate() {
    const id = $('#actTplId')?.value;
    const cat = $('#actLibCat')?.value;
    let body;
    try {
      const fullTpl = JSON.parse($('#actTplJson')?.value);
      body = { category: cat, template: fullTpl };
      if (id) body.template.id = id;
    } catch (e) {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = 'JSON 格式错误';
      toast('JSON 格式错误', 'error');
      return;
    }
    if ($('#actLibStatus')) $('#actLibStatus').textContent = '正在保存活动模板...';
    const r = await api('activity_lib_save', { body });
    if (r.ok) {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = id ? '活动模板已更新' : '活动模板已新增';
      toast(id ? '已更新' : '已新增');
      loadActivityLib();
    } else {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = r.error || '保存失败';
      toast(r.error || '失败', 'error');
    }
  }

  async function deleteActivityTemplate() {
    const id = $('#actTplId')?.value;
    const cat = $('#actLibCat')?.value;
    if (!id) { toast('请先选择模板', 'error'); return; }
    if (!confirm('删除？')) return;
    if ($('#actLibStatus')) $('#actLibStatus').textContent = '正在删除活动模板...';
    const r = await api('activity_lib_delete', { body: { category: cat, tpl_id: id } });
    if (r.ok) {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = '活动模板已删除';
      toast('已删除');
      loadActivityLib();
    } else {
      if ($('#actLibStatus')) $('#actLibStatus').textContent = r.error || '删除失败';
      toast(r.error || '失败', 'error');
    }
  }

  function renderCalendarControl() {
    api('calendar/view').then(d => {
      const el = $('#calendarView');
      if (!el) return;
      const dateMap = d?.events_by_date || {};
      const items = [];
      Object.keys(dateMap).sort().forEach(date => {
        (dateMap[date] || []).forEach((ev, idx) => {
          items.push({ ...ev, date, index: idx });
        });
      });
      if (!items.length) { el.innerHTML = '<div class="empty">本月无事件</div>'; return; }
      el.innerHTML = items.slice(0, 30).map(e => {
        var isSchedule = e.type === 'schedule';
        var badge = isSchedule
          ? '<span class="badge schedule">日程</span>'
          : '<span class="badge">' + escapeHtml(e.type || '事件') + '</span>';
        var meta = escapeHtml(e.date || '');
        if (isSchedule && e.day_number) {
          meta += ' · 第' + e.day_number + '/' + e.total_days + '天';
          if (e.phase) meta += ' · ' + escapeHtml(e.phase);
        }
        var extra = '';
        if (isSchedule && e.mood) extra += '<div class="item-foot">心情：' + escapeHtml(e.mood) + '</div>';
        if (isSchedule && e.encounter_hint) extra += '<div class="item-foot subtle">偶遇：' + escapeHtml(e.encounter_hint) + '</div>';
        return '<div class="item' + (isSchedule ? ' schedule-item' : '') + '">'
          + '<div class="item-title">' + badge + ' ' + escapeHtml(e.name || '') + '</div>'
          + '<div class="item-meta">' + meta + '</div>'
          + '<div class="item-body">' + escapeHtml(e.description || '') + '</div>'
          + extra
          + '<div class="item-actions"><button class="btn small danger" data-action="del-cal" data-date="' + escapeHtml(e.date) + '" data-idx="' + (e.index || 0) + '">删除</button></div>'
          + '</div>';
      }).join('');
      $$('[data-action="del-cal"]', el).forEach(b => b.addEventListener('click', async () => {
        const r = await api('calendar/manage', { body: { date: b.dataset.date, index: parseInt(b.dataset.idx), action: 'remove' } });
        if (r.ok) { toast('已删除'); renderCalendarControl(); }
      }));
    });
    api('schedule/list').then(d => {
      const el = $('#scheduleList');
      if (!el) return;
      const items = d?.schedules || d?.events || d?.items || d?.entries || [];
      if (!items.length) { el.innerHTML = '<div class="empty">无日程</div>'; return; }
      el.innerHTML = items.slice(0, 20).map(e => {
        var detailBtn = e.event_id
          ? '<button class="btn small" data-action="sched-detail" data-eid="' + escapeHtml(e.event_id) + '">详情</button>'
          : '';
        var delBtn = e.event_id
          ? '<button class="btn small danger" data-action="sched-delete" data-eid="' + escapeHtml(e.event_id) + '">删除</button>'
          : '';
        return '<div class="item">'
          + '<div class="item-title">' + escapeHtml(e.name || '') + '</div>'
          + '<div class="item-meta">' + escapeHtml(e.start_date || '') + ' | ' + escapeHtml(e.event_type || e.type || '') + ' | ' + (e.days || 0) + '天</div>'
          + '<div class="item-actions">' + detailBtn + ' ' + delBtn + '</div>'
          + '</div>';
      }).join('');
      $$('[data-action="sched-detail"]', el).forEach(b => b.addEventListener('click', () => {
        api('schedule/detail', { query: { event_id: b.dataset.eid } }).then(r => {
          if (!r?.ok) { toast(r?.error || '获取失败', 'error'); return; }
          var s = r?.schedule || r;
          var plans = (s?.daily_plans || []).map(function(p, i) {
            var phase = p.phase_label || p.phase || '';
            return '<div class="item"><div class="item-title">Day ' + (i + 1) + ': ' + escapeHtml(phase) + '</div><div class="item-body">' + escapeHtml(p.description || '') + '</div></div>';
          }).join('');
          var modal = $('#scheduleDetailModal');
          if (!modal) return;
          modal.querySelector('.schedule-detail-name').textContent = s.name || '';
          modal.querySelector('.schedule-detail-meta').textContent = (s.start_date || '') + ' | ' + (s.event_type || '') + ' | ' + (s.days || 0) + '天';
          modal.querySelector('.schedule-detail-plans').innerHTML = plans || '<div class="empty">无每日计划</div>';
          openModal('scheduleDetailModal');
        });
      }));
      $$('[data-action="sched-delete"]', el).forEach(b => b.addEventListener('click', async () => {
        if (!confirm('确定删除此日程？这会同时清除日历上的对应条目。')) return;
        withLoading(b, () => api('schedule/delete', { body: { event_id: b.dataset.eid } })).then(r => {
          if (!r) return;
          if (r.ok) { toast('已删除'); renderCalendarControl(); }
          else toast(r?.error || '失败', 'error');
        });
      }));
    });
  }

  function renderVarLibs() {
    api('varlibs').then(d => {
      const el = $('#varlibsList');
      if (!el) return;
      const items = d?.libs || d?.items || [];
      if (!items.length) { el.innerHTML = '<div class="empty">无变量库</div>'; return; }
      el.innerHTML = items.map(l => '<div class="item">'
        + '<div class="item-title">' + escapeHtml(l.name || l.id || '') + '</div>'
        + '<div class="item-body">' + (l.count ?? l.size ?? '') + ' 条</div>'
        + '<div class="item-actions"><button class="btn small" data-action="varlib-view" data-lib="' + escapeHtml(l.id || l.name || '') + '">查看内容</button></div>'
        + '</div>').join('');
      $$('[data-action="varlib-view"]', el).forEach(b => b.addEventListener('click', () => {
        api('varlibs/view', { query: { lib: b.dataset.lib } }).then(r => {
          var modal = $('#varlibDetailModal');
          if (!modal) return;
          var entries = r?.entries || r?.items || [];
          var html = '<h3 class="section-title">' + escapeHtml(b.dataset.lib) + '</h3>';
          if (!entries.length) { html += '<div class="empty">无数据</div>'; }
          else {
            html += entries.map(function(e, i) {
              var text = typeof e === 'string' ? e : (e.text || e.content || e.description || JSON.stringify(e));
              return '<div class="item"><div class="item-meta">#' + (i + 1) + '</div><div class="item-body">' + escapeHtml(text.slice(0, 300)) + '</div></div>';
            }).join('');
          }
          modal.querySelector('.varlib-detail-content').innerHTML = html;
          openModal('varlibDetailModal');
        });
      }));
    });
  }

  function renderControlOpps(status) {
    status = status || 'active';
    api('world/opportunities', { query: { status } }).then(d => {
      const el = $('#controlOpportunities');
      if (!el) return;
      const items = d?.opportunities || d?.items || [];
      if (!items.length) { el.innerHTML = '<div class="empty">无</div>'; return; }
      el.innerHTML = items.map(o => `<div class="item">
        <div class="item-title">${escapeHtml(o.title || '')}</div>
        <div class="item-body">${escapeHtml(o.description || '')}</div>
        ${status === 'active' ? `<div class="item-actions">
          <button class="btn small primary" data-action="accept-opp" data-id="${escapeHtml(o.id)}">接受</button>
          <button class="btn small danger" data-action="decline-opp" data-id="${escapeHtml(o.id)}">放弃</button>
        </div>` : ''}
      </div>`).join('');
      $$('[data-action="accept-opp"]', el).forEach(b => b.addEventListener('click', () => {
        withLoading(b, () => api('world/opportunity_action', { body: { opportunity_id: b.dataset.id, action: 'accept' } })).then(r => {
          if (!r) return;
          if (r.ok) { toast('已接受'); renderControlOpps(); } else toast(r.error || '失败', 'error');
        });
      }));
      $$('[data-action="decline-opp"]', el).forEach(b => b.addEventListener('click', () => {
        withLoading(b, () => api('world/opportunity_action', { body: { opportunity_id: b.dataset.id, action: 'decline' } })).then(r => {
          if (!r) return;
          if (r.ok) { toast('已放弃'); renderControlOpps(); } else toast(r.error || '失败', 'error');
        });
      }));
    });
  }

  function renderControlChoices() {
    api('world/choices').then(d => {
      const el = $('#controlChoices');
      if (!el) return;
      const items = d?.choices || [];
      if (!items.length) { el.innerHTML = '<div class="empty">无</div>'; return; }
      el.innerHTML = items.map(c => `<div class="item important">
        <div class="item-title">${escapeHtml(c.title || c.id || '')}</div>
        <div class="item-body">${escapeHtml(c.text || c.description || '')}</div>
        <div class="item-actions">${(c.options || []).map(o => `<button class="btn small" data-action="resolve-choice" data-choice="${escapeHtml(c.id)}" data-option="${escapeHtml(o.id)}">${escapeHtml(o.label || o.id)}</button>`).join('')}</div>
      </div>`).join('');
      $$('[data-action="resolve-choice"]', el).forEach(b => b.addEventListener('click', () => {
        withLoading(b, () => api('world/choice_resolve', { body: { choice_id: b.dataset.choice, option_id: b.dataset.option } })).then(r => {
          if (!r) return;
          if (r.ok) { toast('已选择'); renderControlChoices(); } else toast(r.error || '失败', 'error');
        });
      }));
    });
  }

  let _nicknameState = null;

  function renderNickname() {
    return api('nickname/status').then(d => {
      _nicknameState = d || {};
      fillNicknameControls(_nicknameState);
      renderNicknameCandidates(_nicknameState);
      renderNicknameHistory(_nicknameState);
    }).catch(e => {
      const st = $('#nicknameStatus');
      if (st) st.textContent = '群名片状态加载失败: ' + (e.message || e);
      const candidates = $('#nicknameCandidates');
      if (candidates) candidates.innerHTML = '<div class="empty">群名片候选加载失败</div>';
      const el = $('#nicknameList');
      if (el) el.innerHTML = '<div class="empty">群名片状态加载失败</div>';
    });
  }

  async function renderGoalLifecycle() {
    const el = $('#goalLifecycle');
    if (!el) return;
    try {
      const r = await api('world/goal_lifecycle', { query: { limit: 30 } });
      const list = r?.transitions || r?.lifecycle || [];
      if (!list.length) {
        el.innerHTML = '<div class="empty">暂无目标阶段变化</div>';
        return;
      }
      el.innerHTML = list.slice().reverse().map(row => {
        const title = row.name || row.goal_id || '目标';
        const from = row.from || row.from_status || '-';
        const to = row.to || row.to_status || '-';
        const meta = [row.date || '', `${from} -> ${to}`].filter(Boolean).join(' · ');
        const price = typeof row.price === 'number' ? `<div class="item-foot">价格 ${row.price.toFixed(0)} 元 · 克制 ${(row.restraint_level || 0).toFixed(2)}</div>` : '';
        return `<div class="item">
          <div class="item-title">${escapeHtml(title)}</div>
          <div class="item-meta">${escapeHtml(meta)}</div>
          <div class="item-body">${escapeHtml(row.note || '')}</div>
          ${price}
        </div>`;
      }).join('');
    } catch (e) {
      el.innerHTML = '<div class="empty">目标生命周期加载失败</div>';
    }
  }

  function fillNicknameControls(d) {
    const rec = d?.recommendation || {};
    const groupInput = $('#nicknameGroupId');
    const manualInput = $('#nicknameManual');
    const recommendedInput = $('#nicknameRecommended');
    const platformSelect = $('#nicknamePlatformId');
    if (groupInput && !groupInput.value) groupInput.value = d?.group_id || '';
    if (recommendedInput) recommendedInput.value = rec.nickname || '';
    if (manualInput && !manualInput.value) manualInput.value = rec.nickname || '';
    if (platformSelect) {
      const platforms = d?.platforms || [];
      const options = ['<option value="">自动选择 aiocqhttp/OneBot</option>'].concat(platforms.map(p => {
        const id = escapeHtml(p.id || p.name || '');
        const label = `${p.aiocqhttp ? 'OneBot · ' : ''}${p.name || p.id || p.class || '未知平台'}${p.id ? ' (' + p.id + ')' : ''}`;
        return `<option value="${id}">${escapeHtml(label)}</option>`;
      }));
      const old = platformSelect.value || d?.platform_id || '';
      platformSelect.innerHTML = options.join('');
      platformSelect.value = old;
    }
    const st = $('#nicknameStatus');
    if (st) {
      const last = d?.last;
      const platformCount = (d?.platforms || []).length;
      const onebotCount = (d?.platforms || []).filter(p => p.aiocqhttp).length;
      const lastText = last
        ? `最近: ${last.ok ? '成功' : '失败'} · ${last.nickname || '-'} · ${last.message || last.error || ''}`
        : '最近: 暂无尝试记录';
      st.textContent = `推荐: ${rec.nickname || '-'} (${rec.reason || '无'}) · 平台 ${onebotCount}/${platformCount} 个可用于 OneBot · ${lastText}`;
    }
  }

  function renderNicknameCandidates(d) {
    const el = $('#nicknameCandidates');
    if (!el) return;
    const rec = d?.recommendation || {};
    const items = d?.candidates || rec.candidates || [];
    if (!items.length) {
      el.innerHTML = '<div class="empty">暂无候选名片</div>';
      return;
    }
    el.innerHTML = items.slice(0, 20).map((n, idx) => {
      const nick = n.nickname || '';
      const tags = Array.isArray(n.tags) ? n.tags.join(' · ') : '';
      const meta = [n.reason || '', tags].filter(Boolean).join(' · ');
      return `<div class="item nickname-candidate ${idx === 0 ? 'selected' : ''}">
        <div class="item-title">${escapeHtml(nick)} ${idx === 0 ? '<span class="badge green">推荐</span>' : ''}</div>
        <div class="item-meta">${escapeHtml(meta || n.source || '')}</div>
        <div class="item-actions">
          <button class="btn ghost small" type="button" data-nickname-fill="${escapeHtml(nick)}">填入</button>
          <button class="btn small" type="button" data-nickname-apply="${escapeHtml(nick)}">应用</button>
        </div>
      </div>`;
    }).join('');
    $$('[data-nickname-fill]', el).forEach(btn => btn.addEventListener('click', () => {
      const value = btn.dataset.nicknameFill || '';
      const manual = $('#nicknameManual');
      if (manual) manual.value = value;
      toast('已填入手动名片');
    }));
    $$('[data-nickname-apply]', el).forEach(btn => btn.addEventListener('click', (e) => {
      applyNicknameValue(btn.dataset.nicknameApply || '', e.currentTarget);
    }));
  }

  function renderNicknameHistory(d) {
    const el = $('#nicknameList');
    if (!el) return;
    const items = d?.history || d?.entries || d?.items || [];
    if (!items.length) { el.innerHTML = '<div class="empty">无名片历史</div>'; return; }
    el.innerHTML = items.slice(0, 20).map(n => {
      const meta = [
        n.updated_at || n.date || '',
        n.group_id ? '群 ' + n.group_id : '',
        n.user_id ? '账号 ' + n.user_id : '',
        n.platform?.id || n.platform?.name || ''
      ].filter(Boolean).join(' · ');
      return `<div class="item ${n.ok ? '' : 'important'}">
        <div class="item-title">${escapeHtml(n.nickname || n.name || '')} <span class="badge ${n.ok ? 'green' : 'red'}">${n.ok ? '成功' : '失败'}</span></div>
        <div class="item-meta">${escapeHtml(meta)}</div>
        <div class="item-body">${escapeHtml(n.message || n.error || '')}${n.verify?.checked ? `<br>读回 card: ${escapeHtml(n.verify.card || '-')} · nickname: ${escapeHtml(n.verify.nickname || '-')}` : ''}</div>
      </div>`;
    }).join('');
  }

  function initNicknameControls() {
    $('#nicknameReloadBtn')?.addEventListener('click', () => renderNickname());
    $('#nicknameRefreshCandidatesBtn')?.addEventListener('click', (e) => {
      withLoading(e.currentTarget, () => api('nickname/candidates', { query: { limit: 20 } })).then(r => {
        if (r?.ok) {
          _nicknameState = { ...(_nicknameState || {}), candidates: r.candidates || [] };
          renderNicknameCandidates(_nicknameState);
          toast('候选已刷新');
        } else {
          toast(r?.message || r?.error || '候选刷新失败', 'error');
        }
      });
    });
    $('#nicknameApplyManualBtn')?.addEventListener('click', (e) => applyNicknameFromForm(false, e.currentTarget));
    $('#nicknameApplyRecommendedBtn')?.addEventListener('click', (e) => applyNicknameFromForm(true, e.currentTarget));
  }

  function applyNicknameFromForm(useRecommended, btn) {
    const raw = useRecommended ? $('#nicknameRecommended')?.value : $('#nicknameManual')?.value;
    const nickname = (raw || '').trim();
    return applyNicknameValue(nickname, btn);
  }

  function applyNicknameValue(nickname, btn) {
    const groupId = $('#nicknameGroupId')?.value.trim() || '';
    const platformId = $('#nicknamePlatformId')?.value.trim() || '';
    if (!nickname) { toast('请输入群名片', 'error'); return; }
    if (!groupId) { toast('请输入目标群号', 'error'); return; }
    return withLoading(btn, () => api('nickname/apply', {
      body: { nickname, group_id: groupId, platform_id: platformId }
    })).then(r => {
      if (!r) { toast('修改群名片请求失败', 'error'); renderNickname(); return; }
      toast(r.ok ? '群名片修改请求已成功' : (r.message || r.error || '群名片修改失败'), r.ok ? 'ok' : 'error');
      renderNickname();
    });
  }

  async function renderDiaryPrompts() {
    const phEditor = $('#phrolovaPromptEditor');
    const npcEditor = $('#npcPromptEditor');
    if (!phEditor && !npcEditor) return;
    try {
      const r = await api('diary_prompt/list');
      if (!r?.ok) {
        const msg = r?.error || 'Prompt 列表加载失败';
        if ($('#phrolovaPromptStatus')) $('#phrolovaPromptStatus').textContent = msg;
        if ($('#npcPromptStatus')) $('#npcPromptStatus').textContent = msg;
        return;
      }
      const phSelect = $('#phrolovaPromptFile');
      if (phSelect && Array.isArray(r.phrolova) && r.phrolova.length) {
        const current = phSelect.value || 'writer';
        phSelect.innerHTML = r.phrolova.map(p => `<option value="${escapeHtml(p.key)}">${escapeHtml(p.label || p.path || p.key)}</option>`).join('');
        phSelect.value = r.phrolova.some(p => p.key === current) ? current : 'writer';
      }
      const npcSelect = $('#promptNpcSelect');
      if (npcSelect && Array.isArray(r.npcs)) {
        const currentNpc = npcSelect.value;
        npcSelect.innerHTML = r.npcs.map(n => {
          const suffix = n.has_prompt ? '' : '（通用兜底）';
          return `<option value="${escapeHtml(n.id)}">${escapeHtml(n.name || n.id)}${suffix}</option>`;
        }).join('');
        if (currentNpc && r.npcs.some(n => n.id === currentNpc)) npcSelect.value = currentNpc;
      }
      if (phEditor && phEditor.dataset.loaded !== '1') loadPhrolovaPrompt();
      if (npcEditor && npcEditor.dataset.loaded !== '1') loadNpcPrompt();
    } catch (e) {
      if ($('#phrolovaPromptStatus')) $('#phrolovaPromptStatus').textContent = e.message || 'Prompt 列表加载失败';
      if ($('#npcPromptStatus')) $('#npcPromptStatus').textContent = e.message || 'Prompt 列表加载失败';
    }
  }

  async function loadPhrolovaPrompt() {
    const key = $('#phrolovaPromptFile')?.value || 'writer';
    const status = $('#phrolovaPromptStatus');
    if (status) status.textContent = '正在加载弗洛洛日记 Prompt...';
    try {
      const r = await api('diary_prompt/get', { query: { kind: 'phrolova', key } });
      if (!r?.ok) {
        if (status) status.textContent = r?.error || '加载失败';
        return;
      }
      const ed = $('#phrolovaPromptEditor');
      if (ed) {
        ed.value = r.content || '';
        ed.dataset.loaded = '1';
        ed.dataset.key = key;
      }
      if (status) status.textContent = `已加载 ${r.path || key}，${(r.content || '').length} 字`;
    } catch (e) {
      if (status) status.textContent = e.message || '加载失败';
    }
  }

  async function savePhrolovaPrompt() {
    const key = $('#phrolovaPromptFile')?.value || 'writer';
    const content = $('#phrolovaPromptEditor')?.value || '';
    const status = $('#phrolovaPromptStatus');
    if (status) status.textContent = '正在保存弗洛洛日记 Prompt...';
    try {
      const r = await api('diary_prompt/save', { body: { kind: 'phrolova', key, content } });
      if (r?.ok) {
        if (status) status.textContent = `已保存 ${r.path}，${r.length || 0} 字`;
        toast('弗洛洛日记 Prompt 已保存');
      } else {
        if (status) status.textContent = r?.error || '保存失败';
        toast(r?.error || '保存失败', 'error');
      }
    } catch (e) {
      if (status) status.textContent = e.message || '保存失败';
      toast(e.message || '保存失败', 'error');
    }
  }

  async function loadNpcPrompt() {
    const npcId = $('#promptNpcSelect')?.value || '';
    const status = $('#npcPromptStatus');
    if (!npcId) {
      if (status) status.textContent = '没有可编辑的重要 NPC';
      if ($('#npcPromptEditor')) $('#npcPromptEditor').value = '';
      return;
    }
    if (status) status.textContent = '正在加载 NPC 日记 Prompt...';
    try {
      const r = await api('diary_prompt/get', { query: { kind: 'npc', npc_id: npcId } });
      if (!r?.ok) {
        if (status) status.textContent = r?.error || '加载失败';
        return;
      }
      const ed = $('#npcPromptEditor');
      if (ed) {
        ed.value = r.content || '';
        ed.dataset.loaded = '1';
        ed.dataset.npcId = npcId;
      }
      if (status) {
        status.textContent = r.exists
          ? `已加载 ${r.path}，${(r.content || '').length} 字`
          : `该 NPC 还没有专属 Prompt；留空会使用通用兜底，保存后创建 ${r.path}`;
      }
    } catch (e) {
      if (status) status.textContent = e.message || '加载失败';
    }
  }

  async function saveNpcPrompt() {
    const npcId = $('#promptNpcSelect')?.value || '';
    const content = $('#npcPromptEditor')?.value || '';
    const status = $('#npcPromptStatus');
    if (!npcId) { toast('请选择 NPC', 'error'); return; }
    if (status) status.textContent = '正在保存 NPC 日记 Prompt...';
    try {
      const r = await api('diary_prompt/save', { body: { kind: 'npc', npc_id: npcId, content } });
      if (r?.ok) {
        if (status) status.textContent = `已保存 ${r.path}，${r.length || 0} 字`;
        toast('NPC 日记 Prompt 已保存');
        renderDiaryPrompts();
      } else {
        if (status) status.textContent = r?.error || '保存失败';
        toast(r?.error || '保存失败', 'error');
      }
    } catch (e) {
      if (status) status.textContent = e.message || '保存失败';
      toast(e.message || '保存失败', 'error');
    }
  }

  function renderLibraryTemplates() {
    const kinds = [
      { sel: '#dailyEventTemplates', kind: 'event', endpoint: 'world/event_templates' },
      { sel: '#workTemplates', kind: 'work', endpoint: 'world/work_templates' },
      { sel: '#goalTemplates', kind: 'goal', endpoint: 'world/goal_templates' },
    ];
    kinds.forEach(({ sel, kind, endpoint }) => {
      api(endpoint).then(d => {
        const el = $(sel);
        if (!el) return;
        const items = d?.templates || d?.items || [];
        if (!items.length) { el.innerHTML = '<div class="empty">无</div>'; return; }
        el.innerHTML = items.slice(0, 30).map(t => `<div class="item" data-tpl-id="${escapeHtml(t.id || t.template_id || '')}">
          <div class="item-title">${escapeHtml(t.name || t.id || '')}</div>
          <div class="item-meta">${escapeHtml(t.kind || t.type || '')} · ${escapeHtml(t.status || '')}</div>
          <div class="item-actions">
            <button class="btn small" data-action="edit-template" data-kind="${kind}" data-tpl-id="${escapeHtml(t.id || t.template_id || '')}">编辑</button>
          </div>
        </div>`).join('');
        $$('[data-action="edit-template"]', el).forEach(b => b.addEventListener('click', () => editLibraryTemplate(b.dataset.kind, b.dataset.tplId)));
      });
    });
  }

  function editLibraryTemplate(kind, tplId) {
    const endpoint = { event: 'world/event_templates', work: 'world/work_templates', goal: 'world/goal_templates' }[kind];
    api(endpoint).then(d => {
      const t = (d?.templates || d?.items || []).find(x => (x.id || x.template_id) === tplId);
      if (!t) return;
      if ($('#libraryEditor')) $('#libraryEditor').value = JSON.stringify(t, null, 2);
      if ($('#libraryEditorStatus')) $('#libraryEditorStatus').textContent = `正在编辑 ${kind}/${tplId} - 修改后点击保存`;
      if ($('#libraryEditor')) {
        $('#libraryEditor').dataset.kind = kind;
        $('#libraryEditor').dataset.tplId = tplId;
        $('#libraryEditor').focus();
      }
    });
  }

  function initLibraryEditor() {
    $('[data-action="save-template"]')?.addEventListener('click', async () => {
      const ed = $('#libraryEditor');
      if (!ed) return;
      const kind = ed.dataset.kind;
      const tplId = ed.dataset.tplId;
      if (!kind) { toast('请先选择或新建一条模板', 'error'); return; }
      try {
        const data = JSON.parse(ed.value);
        const saveEndpoint = { event: 'world/event_template_save', work: 'world/work_template_save', goal: 'world/goal_template_save' }[kind];
        const r = await api(saveEndpoint, { body: { template: data } });
        if (r.ok) {
          if (data.id || data.template_id) ed.dataset.tplId = data.id || data.template_id;
          toast(tplId ? '已保存' : '已新建');
          renderLibraryTemplates();
        } else toast(r.error || '失败', 'error');
      } catch (e) { toast('JSON 格式错误', 'error'); }
    });
    $$('[data-action="new-template"]').forEach(b => b.addEventListener('click', () => {
      const kind = b.dataset.kind;
      if ($('#libraryEditor')) $('#libraryEditor').value = JSON.stringify({ id: 'new_' + Date.now(), name: '新模板', kind }, null, 2);
      if ($('#libraryEditorStatus')) $('#libraryEditorStatus').textContent = `新建 ${kind} 模板，填好后保存`;
      if ($('#libraryEditor')) {
        $('#libraryEditor').dataset.kind = kind;
        delete $('#libraryEditor').dataset.tplId;
        $('#libraryEditor').focus();
      }
    }));
  }

  function initSearch() {
    $('#btnSearchDiaryRun')?.addEventListener('click', () => {
      const q = $('#searchDiaryQ')?.value.trim() || '';
      if (!q) return;
      api('diary/search', { query: { q } }).then(d => {
        const el = $('#searchDiaryResults');
        if (!el) return;
        const items = d?.results || d?.entries || [];
        if (!items.length) { el.innerHTML = '<div class="empty">无结果</div>'; return; }
        el.innerHTML = items.slice(0, 20).map(e => `<div class="item">
          <div class="item-title">${escapeHtml(e.date || '')}</div>
          <div class="item-body" style="font-size:11.5px">${escapeHtml((e.content || e.text || '').slice(0, 200))}</div>
        </div>`).join('');
      });
    });
    $('#btnSearchRagRun')?.addEventListener('click', () => {
      const q = $('#searchRagQ')?.value.trim() || '';
      if (!q) return;
      api('world/rag', { query: { q, limit: 30 } }).then(d => {
        const el = $('#searchRagResults');
        if (!el) return;
        const items = d?.entries || [];
        if (!items.length) { el.innerHTML = '<div class="empty">无结果</div>'; return; }
        el.innerHTML = items.map(e => `<div class="item">
          <div class="item-title">${escapeHtml(e.title || '').slice(0, 60)}</div>
          <div class="item-meta">${escapeHtml(e.date || '')} · ${escapeHtml(e.kind || '')}</div>
          <div class="item-body" style="font-size:11.5px">${escapeHtml((e.text || '').slice(0, 200))}</div>
        </div>`).join('');
      });
    });
    $('#btnSearchStoryline')?.addEventListener('click', () => {
      const id = $('#searchNpcSelect')?.value;
      api('world/npc_storylines', { query: { npc_id: id, limit: 50 } }).then(d => {
        const el = $('#searchStorylineResults');
        if (!el) return;
        const items = d?.storylines || d?.items || [];
        if (!items.length) { el.innerHTML = '<div class="empty">无</div>'; return; }
        el.innerHTML = items.map(s => `<div class="item">
          <div class="item-title">${escapeHtml(s.date || '')}</div>
          <div class="item-body" style="font-size:11.5px">${escapeHtml(s.story || s.state || '').slice(0, 150)}</div>
        </div>`).join('');
      });
    });
    $('#btnReloadSnapSearch')?.addEventListener('click', renderSearch);
    $('#btnSearchLedger')?.addEventListener('click', () => {
      const d = $('#searchLedgerDate')?.value;
      api('world/ledger', { query: { date: d } }).then(r => renderLedger(r, '#searchLedgerResults'));
    });
    $('#btnCompareSnap')?.addEventListener('click', () => {
      const a = $('#compareDateA')?.value;
      const b = $('#compareDateB')?.value;
      if (!a || !b) { toast('请输入两个日期', 'error'); return; }
      Promise.all([api('world/snapshot', { query: { date: a } }), api('world/snapshot', { query: { date: b } })]).then(([da, db]) => {
        const el = $('#compareSnapResult');
        if (!el) return;
        el.innerHTML = `<div class="grid grid-2"><div>${renderSnapshotDetail(da?.snapshot || da, a)}</div><div>${renderSnapshotDetail(db?.snapshot || db, b)}</div></div>`;
      });
    });
  }

  function fmtNum(v, digits = 2) {
    const n = Number(v);
    return Number.isFinite(n) ? n.toFixed(digits) : '-';
  }

  function renderSnapshotDetail(s, date) {
    if (!s || s.error) return `<div class="empty">无 ${escapeHtml(date || '')} 数据</div>`;
    const world = s.world_state || {};
    const mood = s.mood_state || {};
    const timeline = Array.isArray(s.timeline) ? s.timeline : [];
    const money = Array.isArray(s.money_changes) ? s.money_changes : [];
    const events = Array.isArray(s.events) ? s.events : [];
    const goals = Array.isArray(s.goals_in_focus) ? s.goals_in_focus : [];
    const npcImpacts = Array.isArray(s.npc_impacts) ? s.npc_impacts : [];
    const diarySeeds = Array.isArray(s.diary_seeds) ? s.diary_seeds : [];
    const titleDate = s.date || date || '';
    const timelineHtml = timeline.length ? timeline.map(block => `<div class="timeline-block">
      <h4>${escapeHtml([block.start, block.end].filter(Boolean).join(' - ') || '时间块')}</h4>
      <div class="item-body">${escapeHtml(block.activity || block.text || '-')}</div>
      <div class="item-meta">${escapeHtml([block.location, block.mood_delta].filter(Boolean).join(' · '))}</div>
    </div>`).join('') : '<div class="empty">无时间线</div>';
    const moneyHtml = money.length ? money.slice(-8).map(row => `<div class="item">
      <div class="item-title">${escapeHtml(row.title || row.reason || row.type || '流水')}</div>
      <div class="item-meta">${escapeHtml(row.category || '')} · ${fmtNum(row.amount ?? row.delta ?? row.money_delta, 2)} 元</div>
      <div class="item-body">${escapeHtml(row.description || row.note || '')}</div>
    </div>`).join('') : '<div class="empty">无流水</div>';
    const eventsHtml = events.length ? events.slice(0, 10).map(ev => `<div class="item">
      <div class="item-title">${escapeHtml(ev.title || ev.name || ev.type || '事件')}</div>
      <div class="item-meta">${escapeHtml([ev.kind, ev.source, ev.location].filter(Boolean).join(' · '))}</div>
      <div class="item-body">${escapeHtml(ev.description || ev.text || ev.summary || '')}</div>
    </div>`).join('') : '<div class="empty">无事件</div>';
    const goalsHtml = goals.length ? goals.slice(0, 6).map(g => `<div class="item">
      <div class="item-title">${escapeHtml(g.name || g.title || g.id || '目标')}</div>
      <div class="item-meta">${escapeHtml(g.status || '')}</div>
      <div class="item-body">${escapeHtml(g.reason || g.description || '')}</div>
    </div>`).join('') : '<div class="empty">无聚焦目标</div>';
    const npcHtml = npcImpacts.length ? npcImpacts.slice(0, 8).map(n => `<div class="item">
      <div class="item-title">${escapeHtml(n.name || n.npc_name || n.npc_id || 'NPC')}</div>
      <div class="item-meta">${escapeHtml([n.impact_type, n.location].filter(Boolean).join(' · '))}</div>
      <div class="item-body">${escapeHtml(n.text || n.summary || n.impact || '')}</div>
    </div>`).join('') : '<div class="empty">无 NPC 影响</div>';
    return `
      <h3 class="section-title">${escapeHtml(titleDate)}</h3>
      <div class="metric-strip">
        <div class="metric"><div class="metric-label">余额</div><div class="metric-value">${fmtNum(world.balance, 0)}</div></div>
        <div class="metric green"><div class="metric-label">能量</div><div class="metric-value">${fmtNum((world.energy ?? 0) * 100, 0)}%</div></div>
        <div class="metric gold"><div class="metric-label">疲劳</div><div class="metric-value">${fmtNum((world.work_fatigue ?? 0) * 100, 0)}%</div></div>
        <div class="metric blue"><div class="metric-label">情绪</div><div class="metric-value" style="font-size:16px">${escapeHtml(mood.base_mood || '-')}</div><div class="metric-detail">${escapeHtml(mood.surface_mood || '')}</div></div>
        <div class="metric"><div class="metric-label">时间线</div><div class="metric-value">${timeline.length}</div></div>
        <div class="metric"><div class="metric-label">事件/流水</div><div class="metric-value">${events.length}/${money.length}</div></div>
      </div>
      <div class="snapshot-detail">
        <section>
          <h3 class="section-title">时间线</h3>
          ${timelineHtml}
        </section>
        <section>
          <h3 class="section-title">事件</h3>
          <div class="item-grid compact">${eventsHtml}</div>
        </section>
        <section>
          <h3 class="section-title">财富流水</h3>
          <div class="item-grid compact">${moneyHtml}</div>
        </section>
        <section>
          <h3 class="section-title">目标</h3>
          <div class="item-grid compact">${goalsHtml}</div>
        </section>
        <section>
          <h3 class="section-title">NPC 影响</h3>
          <div class="item-grid compact">${npcHtml}</div>
        </section>
        <section>
          <h3 class="section-title">日记种子</h3>
          <div class="note compact-note">${escapeHtml(diarySeeds.slice(0, 10).join('\n') || '无')}</div>
        </section>
      </div>
    `;
  }

  async function renderDailySnapshots(selectedDate) {
    const listEl = $('#snapshotDates');
    const detailEl = $('#snapshotDetail');
    if (!listEl && !detailEl) return;
    const datesRes = await api('world/snapshot_dates');
    const dates = datesRes?.dates || datesRes?.items || [];
    if (!dates.length) {
      if (listEl) listEl.innerHTML = '<div class="empty">无每日快照</div>';
      if (detailEl) detailEl.innerHTML = '<div class="empty">世界推进后会生成每日快照</div>';
      return;
    }
    const chosen = selectedDate && dates.includes(selectedDate) ? selectedDate : dates[0];
    if (listEl) {
      listEl.innerHTML = dates.map(date => `<button type="button" class="item snapshot-date-item ${date === chosen ? 'selected' : ''}" data-snapshot-date="${escapeHtml(date)}">
        <span class="item-title">${escapeHtml(date)}</span>
        <span class="item-meta">点击查看快照</span>
      </button>`).join('');
      $$('#snapshotDates [data-snapshot-date]').forEach(btn => {
        btn.addEventListener('click', () => renderDailySnapshots(btn.dataset.snapshotDate));
      });
    }
    if ($('#snapshotTitle')) $('#snapshotTitle').textContent = `快照详情 · ${chosen}`;
    if ($('#snapshotMeta')) $('#snapshotMeta').textContent = `${dates.length} 个快照`;
    if (detailEl) detailEl.innerHTML = '<div class="empty">加载快照中...</div>';
    const snapshot = await api('world/snapshot', { query: { date: chosen } });
    if (detailEl) detailEl.innerHTML = renderSnapshotDetail(snapshot?.snapshot || snapshot, chosen);
  }

  function renderInterestingHighlightDetail(item) {
    if (!item) return '<div class="empty">选择左侧日期查看高亮</div>';
    const score = Number(item.score || 0);
    const threshold = Number(item.threshold || 0);
    const pass = !!item.pass_threshold;
    const rows = (item.highlights || []).map(h => `
      <div class="highlight-card ${Number(h.score || 0) >= threshold ? 'pass' : ''}">
        <div class="item-title">${escapeHtml(h.title || '-')}</div>
        <div class="item-meta">${escapeHtml(h.type || '')} · 分数 ${Number(h.score || 0).toFixed(2)}</div>
        <div class="item-body">${escapeHtml(h.detail || '')}</div>
        ${h.talk_angle ? `<div class="item-body talk-angle">话题方向：${escapeHtml(h.talk_angle)}</div>` : ''}
        ${h.evidence ? `<div class="item-meta">依据：${escapeHtml(h.evidence)}</div>` : ''}
      </div>
    `).join('');
    return `
      <div class="metric-strip">
        <div class="metric ${pass ? 'green' : 'gold'}"><div class="metric-label">总分</div><div class="metric-value">${score.toFixed(2)}</div></div>
        <div class="metric"><div class="metric-label">阈值</div><div class="metric-value">${threshold.toFixed(2)}</div></div>
        <div class="metric ${pass ? 'green' : ''}"><div class="metric-label">主动回复</div><div class="metric-value">${pass ? '传递' : '不传'}</div></div>
      </div>
      <div class="note compact-note">${escapeHtml(item.summary || '无摘要')}</div>
      ${item.talk_angle ? `<div class="note compact-note">话题方向：${escapeHtml(item.talk_angle)}</div>` : ''}
      <div class="highlight-list">${rows || '<div class="empty">无高亮条目</div>'}</div>
      ${item.error ? `<div class="note compact-note error-note">错误：${escapeHtml(item.error)}</div>` : ''}
    `;
  }

  async function renderInterestingHighlights(selectedDate) {
    const listEl = $('#highlightList');
    const detailEl = $('#highlightDetail');
    if (!listEl && !detailEl) return;
    const r = await api('interesting_highlights/list', { query: { limit: 80 } });
    const items = r?.items || [];
    if (!items.length) {
      if (listEl) listEl.innerHTML = '<div class="empty">暂无日记高亮历史</div>';
      if (detailEl) detailEl.innerHTML = '<div class="empty">生成日记后会自动出现高亮记录</div>';
      return;
    }
    const chosen = items.find(i => i.date === selectedDate) || items[0];
    if ($('#highlightTitle')) $('#highlightTitle').textContent = `高亮详情 · ${chosen.date || ''}`;
    if (listEl) {
      listEl.innerHTML = items.map(i => {
        const pass = !!i.pass_threshold;
        const cls = i.date === chosen.date ? ' selected' : '';
        return `<div class="item${cls}" data-highlight-date="${escapeHtml(i.date || '')}">
          <div class="item-title">${escapeHtml(i.date || '')} <span class="badge ${pass ? 'green' : 'gold'}">${pass ? '传递' : '不传'}</span></div>
          <div class="item-meta">分数 ${Number(i.score || 0).toFixed(2)} / 阈值 ${Number(i.threshold || 0).toFixed(2)}</div>
          <div class="item-body">${escapeHtml(i.summary || i.talk_angle || '').slice(0, 120)}</div>
        </div>`;
      }).join('');
      $$('#highlightList [data-highlight-date]').forEach(node => {
        node.addEventListener('click', () => renderInterestingHighlights(node.dataset.highlightDate));
      });
    }
    if (detailEl) detailEl.innerHTML = renderInterestingHighlightDetail(chosen);
    const genBtn = $('#btnGenerateHighlights');
    if (genBtn) genBtn.dataset.date = chosen.date || todayStr();
  }

  function renderSearch() {
    api('world/snapshot_dates').then(d => {
      const el = $('#snapSearchList');
      if (!el) return;
      const items = d?.dates || d?.items || [];
      if (!items.length) { el.innerHTML = '<div class="empty">无快照</div>'; return; }
      el.innerHTML = items.slice(0, 40).map(i => `<div class="item" data-date="${escapeHtml(i.date || i)}">
        <div class="item-title">${escapeHtml(i.date || i)}</div>
        <div class="item-meta">点击查看详情</div>
      </div>`).join('');
      $$('#snapSearchList .item').forEach(b => b.addEventListener('click', () => {
        $$('#snapSearchList .item').forEach(x => x.classList.remove('selected'));
        b.classList.add('selected');
        const date = b.dataset.date;
        api('world/snapshot', { query: { date } }).then(d => {
          if ($('#snapSearchMeta')) $('#snapSearchMeta').textContent = date;
          if ($('#snapSearchDetail')) $('#snapSearchDetail').innerHTML = renderSnapshotDetail(d?.snapshot || d, date);
        });
      }));
    });
  }

  function initTools() {
    $('#btnRunHealth')?.addEventListener('click', () => runHealth(false));
    $('#btnRepairHealth')?.addEventListener('click', () => runHealth(true));
    $('#btnCreateBackup')?.addEventListener('click', createBackup);
    $('#btnCreateBackup2')?.addEventListener('click', createBackup);
    $('#btnReloadBackups')?.addEventListener('click', listBackups);
    $('#btnReloadProactivity')?.addEventListener('click', renderProactivity);
    $('#btnReloadTokens')?.addEventListener('click', renderTokenUsage);
    $('#btnProactivityTick')?.addEventListener('click', (e) => {
      withLoading(e.currentTarget, () => api('proactivity/tick', { method: 'POST' })).then(r => {
        if (r?.ok) toast('主动性心跳已执行');
        else toast(r?.error || '主动性心跳执行失败', 'error');
        renderProactivity();
      });
    });
    $('#btnProactivityToggle')?.addEventListener('click', (e) => {
      api('proactivity/status').then(s => {
        const enabled = !s?.running;
        withLoading(e.currentTarget, () => api('proactivity/toggle', { method: 'POST', body: { enabled } })).then(r => {
          if (r?.ok) toast(enabled ? '主动性心跳已启动' : '主动性心跳已停止');
          else toast(r?.error || '切换失败', 'error');
          renderProactivity();
        });
      });
    });
    $('#btnSaveSettings')?.addEventListener('click', saveSettings);
    $('#btnCmdRun')?.addEventListener('click', runCommand);
    $('#cmdInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') runCommand(); });
    $('#btnCmdPanelRun')?.addEventListener('click', () => {
      const v = $('#cmdPanelInput')?.value.trim() || '';
      if (v) { runCommandFromPanel(v); if ($('#cmdPanelInput')) $('#cmdPanelInput').value = ''; }
    });
    $('#cmdPanelInput')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#btnCmdPanelRun').click(); });
    $('#cmdPanelHead')?.addEventListener('click', () => $('#cmdPanel')?.classList.toggle('collapsed'));
    $('#btnSubmitQuestionnaire')?.addEventListener('click', () => {
      const st = $('#questionnaireStatus');
      if (st) {
        st.style.display = '';
        st.textContent = '问卷结果请在上方问卷页内复制；控制台会读取已保存的日记风格数据。';
      }
    });
    $('#btnRetakeQuestionnaire')?.addEventListener('click', () => renderQuestionnaireTool(true));
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { const p = $('#cmdPanel'); if (p && !p.classList.contains('collapsed')) p.classList.add('collapsed'); }
    });
  }

  function renderTools() {
    runHealth(false, true);
    listBackups();
    renderProactivity();
    renderTokenUsage();
    loadSettings();
    loadDiag();
    renderMapIntoControl();
    renderQuestionnaireTool(false);
  }

  function renderQuestionnaireTool(forceReload) {
    const body = $('#questionnaireBody');
    if (!body) return;
    if (body.dataset.loaded === '1' && !forceReload) return;
    body.dataset.loaded = '1';
    body.innerHTML = `
      <iframe
        title="日记风格问卷"
        src="../questionnaire/index.html"
        style="width:100%;min-height:680px;border:1px solid var(--c-line);border-radius:var(--radius);background:var(--c-paper);"
      ></iframe>
    `;
    if ($('#btnSubmitQuestionnaire')) $('#btnSubmitQuestionnaire').style.display = '';
    if ($('#btnRetakeQuestionnaire')) $('#btnRetakeQuestionnaire').style.display = '';
    if ($('#questionnaireStatus')) {
      $('#questionnaireStatus').style.display = '';
      $('#questionnaireStatus').textContent = '问卷在内嵌页面中运行；完成后可用问卷页内复制按钮保存报告。';
    }
    if ($('#questionnaireResult')) {
      $('#questionnaireResult').style.display = '';
      $('#questionnaireResult').textContent = '这里显示问卷工具状态；具体报告由上方问卷页生成并复制。';
    }
  }

  async function renderProactivity() {
    const summary = $('#proactivitySummary');
    const drivesEl = $('#proactivityDrives');
    const notificationsEl = $('#proactivityNotifications');
    const candidatesEl = $('#proactivityCandidates');
    const auditEl = $('#proactivityAudit');
    if (!summary && !drivesEl && !notificationsEl && !candidatesEl && !auditEl) return;
    try {
      const r = await api('proactivity/status');
      const quota = r?.quota || {};
      const quiet = r?.quiet_hours || {};
      const pendingCount = (r?.pending_notifications || []).length;
      if (summary) {
        summary.innerHTML = `
          <div class="metric ${r?.running ? 'green' : ''}"><div class="metric-label">心跳</div><div class="metric-value">${r?.running ? '运行中' : '已停止'}</div></div>
          <div class="metric"><div class="metric-label">间隔</div><div class="metric-value">${escapeHtml(r?.interval_minutes || '-')} 分</div></div>
          <div class="metric"><div class="metric-label">上次心跳</div><div class="metric-value">${escapeHtml(r?.last_tick_at || '-')}</div></div>
          <div class="metric ${quiet.active ? '' : 'green'}"><div class="metric-label">静默</div><div class="metric-value">${quiet.active ? '是' : '否'}</div></div>
          <div class="metric"><div class="metric-label">LLM</div><div class="metric-value">${quota.llm_calls_today ?? 0}/${quota.max_llm_calls_per_day ?? '-'}</div></div>
          <div class="metric ${pendingCount ? '' : 'green'}"><div class="metric-label">待发</div><div class="metric-value">${pendingCount}</div></div>
        `;
      }
      const drives = r?.last_drives || r?.last_tick_result?.drives || [];
      if (drivesEl) {
        if (!drives.length) drivesEl.innerHTML = '<div class="empty">暂无驱动</div>';
        else drivesEl.innerHTML = drives.slice(0, 8).map(d => `<div class="item">
          <div class="item-title">${escapeHtml(d.name || '')} <span class="badge gold">${escapeHtml(d.action_type || '')}</span></div>
          <div class="item-meta">urgency ${escapeHtml(d.urgency ?? '-')}</div>
          <div class="item-body">${escapeHtml(d.reason || '')}</div>
        </div>`).join('');
      }
      const notifications = r?.notifications || [];
      if (notificationsEl) {
        if (!notifications.length) notificationsEl.innerHTML = '<div class="empty">暂无通知日志</div>';
        else notificationsEl.innerHTML = notifications.slice(0, 8).map(n => `<div class="item">
          <div class="item-title">${escapeHtml(n.title || n.type || '')}</div>
          <div class="item-meta">${escapeHtml([n.date, n.created_at].filter(Boolean).join(' · '))}</div>
          <div class="item-body">${escapeHtml(n.message || '')}</div>
        </div>`).join('');
      }
      renderProactivityCandidates(r?.candidates || []);
      renderProactivityAudit(r?.audit || []);
    } catch (e) {
      if (summary) summary.innerHTML = '<div class="empty">主动性状态加载失败</div>';
    }
  }

  function renderProactivityCandidates(candidates) {
    const el = $('#proactivityCandidates');
    if (!el) return;
    const list = candidates || [];
    if (!list.length) { el.innerHTML = '<div class="empty">暂无候选</div>'; return; }
    el.innerHTML = list.slice(0, 16).map(c => {
      const review = c.review || {};
      const tone = statusTone(c.status || c.privacy_risk || review.decision || review.status);
      return `<div class="item tone-${tone}">
        <div class="item-title">${escapeHtml(c.title || c.id || '')} <span class="badge">${escapeHtml(c.status || 'pending')}</span></div>
        <div class="item-meta">${escapeHtml(c.date || '')} · score ${escapeHtml(review.local_score ?? review.score ?? '-')} · risk ${escapeHtml(c.privacy_risk ?? '-')}</div>
        <div class="item-body">${escapeHtml(c.message_seed || '')}</div>
        <div class="item-actions">
          <button class="btn tiny" data-action="pc-review" data-id="${escapeHtml(c.id)}">复核</button>
          <button class="btn tiny" data-action="pc-defer" data-id="${escapeHtml(c.id)}">延后</button>
          <button class="btn tiny danger" data-action="pc-drop" data-id="${escapeHtml(c.id)}">丢弃</button>
        </div>
      </div>`;
    }).join('');
    $$('[data-action^="pc-"]', el).forEach(btn => {
      btn.addEventListener('click', () => {
        const action = btn.dataset.action.replace('pc-', '');
        withLoading(btn, () => api('world/proactive_candidate_action', {
          method: 'POST',
          body: { candidate_id: btn.dataset.id, action }
        })).then(r => {
          if (r?.ok) { toast('候选已更新'); renderProactivity(); }
          else toast(r?.error || '候选操作失败', 'error');
        });
      });
    });
  }

  function renderProactivityAudit(items) {
    const el = $('#proactivityAudit');
    if (!el) return;
    const list = items || [];
    if (!list.length) { el.innerHTML = '<div class="empty">暂无审计</div>'; return; }
    el.innerHTML = list.slice(0, 16).map(a => {
      const c = a.candidate || {};
      return `<div class="item tone-${statusTone(a.action || a.reason || c.status)}">
        <div class="item-title">${escapeHtml(a.action || '')}: ${escapeHtml(c.title || a.candidate_id || '')}</div>
        <div class="item-meta">${escapeHtml([a.date, a.time, a.reason].filter(Boolean).join(' · '))}</div>
        <div class="item-body">${escapeHtml(c.message_seed || '')}</div>
      </div>`;
    }).join('');
  }

  async function renderTokenUsage() {
    const summary = $('#tokenSummary');
    const byTaskEl = $('#tokenByTask');
    const recentEl = $('#tokenRecent');
    if (!summary && !byTaskEl && !recentEl) return;
    try {
      const r = await api('world/token_usage', { query: { days: 7 } });
      const totals = r?.totals || {};
      if (summary) {
        summary.innerHTML = `
          <div class="metric"><div class="metric-label">今日</div><div class="metric-value">${escapeHtml(r?.today_total ?? 0)}</div></div>
          <div class="metric"><div class="metric-label">总调用</div><div class="metric-value">${escapeHtml(totals.calls ?? 0)}</div></div>
          <div class="metric"><div class="metric-label">总 Token</div><div class="metric-value">${escapeHtml(totals.total_tokens ?? 0)}</div></div>
          <div class="metric"><div class="metric-label">错误</div><div class="metric-value">${escapeHtml(totals.errors ?? 0)}</div></div>
        `;
      }
      const byTask = Object.entries(r?.by_task || {}).sort((a, b) => (b[1]?.total_tokens || 0) - (a[1]?.total_tokens || 0));
      if (byTaskEl) {
        if (!byTask.length) byTaskEl.innerHTML = '<div class="empty">暂无任务消耗</div>';
        else byTaskEl.innerHTML = byTask.slice(0, 20).map(([task, b]) => `<div class="item">
          <div class="item-title">${escapeHtml(task)}</div>
          <div class="item-meta">${escapeHtml(b.calls ?? 0)} calls · ${escapeHtml(b.errors ?? 0)} errors</div>
          <div class="item-body">${escapeHtml(b.total_tokens ?? 0)} tokens</div>
        </div>`).join('');
      }
      const recent = r?.recent || [];
      if (recentEl) {
        if (!recent.length) recentEl.innerHTML = '<div class="empty">暂无调用记录</div>';
        else recentEl.innerHTML = recent.slice(0, 30).map(row => `<div class="item tone-${row.success ? 'success' : 'danger'}">
          <div class="item-title">${escapeHtml(row.task || '')} <span class="badge">${escapeHtml(row.provider_id || '')}</span></div>
          <div class="item-meta">${escapeHtml(row.time || '')} · ${escapeHtml(row.success ? 'ok' : 'fail')}</div>
          <div class="item-body">${escapeHtml(row.total_tokens ?? 0)} tokens ${row.error ? ' · ' + escapeHtml(row.error) : ''}</div>
        </div>`).join('');
      }
    } catch (e) {
      if (summary) summary.innerHTML = '<div class="empty">Token 统计加载失败</div>';
    }
  }

  async function runHealth(repair = false, silent = false) {
    const r = await api('world/health', { method: 'POST', body: { repair } });
    if (!r) { if (!silent) toast('健康检查失败', 'error'); return; }
    const sum = r.summary || {};
    const issues = r.issues || [];
    const counts = r.counts || {};
    if ($('#healthSummary')) {
      $('#healthSummary').innerHTML = `
        <div class="metric"><div class="metric-label">OK</div><div class="metric-value">${sum.ok ? '是' : '否'}</div></div>
        <div class="metric"><div class="metric-label">问题</div><div class="metric-value">${(issues || []).length}</div></div>
        <div class="metric"><div class="metric-label">快照</div><div class="metric-value">${counts.snapshots || 0}</div></div>
        <div class="metric"><div class="metric-label">事件</div><div class="metric-value">${counts.events || 0}</div></div>
        <div class="metric"><div class="metric-label">目标</div><div class="metric-value">${counts.goals || 0}</div></div>
      `;
    }
    if ($('#healthCounts')) {
      $('#healthCounts').innerHTML = Object.entries(counts).map(([k, v]) => `<div class="item"><div class="item-title">${escapeHtml(k)}</div><div class="item-body">${v}</div></div>`).join('');
    }
    if ($('#healthIssues')) {
      if (!issues.length) $('#healthIssues').innerHTML = '<div class="empty">无问题</div>';
      else $('#healthIssues').innerHTML = issues.map(i => `<div class="item important">
        <div class="item-title">${escapeHtml(i.label || i.code || '')}</div>
        <div class="item-meta">${escapeHtml(i.severity || '')}</div>
        <div class="item-body">${escapeHtml(i.message || '')}</div>
      </div>`).join('');
    }
    if ($('#healthRepairs') && r.repairs) {
      $('#healthRepairs').innerHTML = (r.reports || []).map(p => `<div class="item">${escapeHtml(JSON.stringify(p))}</div>`).join('');
    }
    listBackups();
    if (!silent) toast('健康检查完成');
  }

  async function listBackups() {
    const r = await api('world/backups', { query: { limit: 30 } });
    const items = r?.backups || r?.items || [];
    const el = $('#healthBackups') || $('#backupsList');
    if (!el) return;
    if (!items.length) { el.innerHTML = '<div class="empty">无备份</div>'; return; }
    el.innerHTML = items.map(b => `<div class="item">
      <div class="item-title">${escapeHtml(b.id || b.name || '')}</div>
      <div class="item-meta">${escapeHtml(b.created_at || b.date || '')}</div>
      <div class="item-body">${escapeHtml(b.note || '')}</div>
    </div>`).join('');
  }

  async function createBackup() {
    const note = prompt('备份备注（可选）：', '') || '';
    const r = await api('world/backups', { method: 'POST', body: { create: true, note } });
    if (r.ok) { toast('备份已创建'); listBackups(); } else toast(r.error || '失败', 'error');
  }

  async function loadSettings() {
    const r = await api('config/runtime');
    const form = $('#settingsForm');
    if (!form) return;
    const cfg = r?.config || r?.runtime_config || {};
    const fields = [
      { key: 'world_core.use_v3_diary_generation', type: 'bool', group: '世界核心', label: 'v3 日记生成', hint: '日记只能通过 v3 世界快照生成；旧随机日记生成器已删除。历史配置里即使关掉，后端也会继续使用 v3，以免日记无法生成。', example: '保持开启' },
      { key: 'world_core.enable_current_state_injection', type: 'bool', group: '世界核心', label: '注入当前状态', hint: '聊天和生成前注入当前时间、地点、心情、目标、疲劳等状态，让回复来自正在运行的小世界。', example: '推荐：开启' },
      { key: 'startup.startup_tick_days', type: 'int', group: '启动', label: '启动补推天数', hint: '启动时最多补推最近多少天的世界。太大可能导致启动变慢或触发较多任务。', example: '常用：0-3' },
      { key: 'startup.generate_yesterday_diary_on_startup', type: 'bool', group: '启动', label: '启动补昨日日记', hint: '启动时如果昨天缺少日记，会自动调用 LLM 生成。Provider 限流或新部署调试时建议关闭，改为手动生成。', example: '低压：关闭' },
      { key: 'startup.sync_livingmemory_on_startup', type: 'bool', group: '启动', label: '启动同步长期记忆', hint: '启动时把本地 RAG 同步到 LivingMemory 插件。没有配置 LivingMemory 或正在排查限流时建议关闭。', example: '低压：关闭' },
      { key: 'startup.livingmemory_sync_limit', type: 'int', group: '启动', label: '长期记忆同步上限', hint: '启动或日记后最多同步多少条本地 RAG 到 LivingMemory。0 表示不自动同步，能减少后置任务干扰。', example: '低压：0' },
      { key: 'automation.auto_llm_world_tick', type: 'bool', group: '自动化', label: '自动 LLM 推进世界', hint: '开启后系统会自动调用 LLM 生成世界变化。前期建议关闭，先手动推进几天观察稳定性。', example: '推荐前期：关闭' },
      { key: 'automation.send_casual_reply_after_diary', type: 'bool', group: '自动化', label: '日记后轻回复', hint: '生成日记后把上下文交给主动消息桥接。想先保证日记能稳定生成时建议关闭。', example: '低压：关闭' },
      { key: 'automation.interesting_highlights_enabled', type: 'bool', group: '自动化', label: '有趣片段提取', hint: '日记生成后会额外调用 LLM 提取高亮。Provider 限流时建议关闭。', example: '低压：关闭' },
      { key: 'automation.interesting_highlights_min_score', type: 'float', group: '自动化', label: '片段最低分', hint: '分数越高，保留下来的片段越少。0.62 是比较克制的默认值。', example: '常用：0.55-0.75' },
      { key: 'automation.interesting_highlights_max_items', type: 'int', group: '自动化', label: '片段最大数量', hint: '每天最多保留多少条有趣片段。太多会让前端和上下文变吵。', example: '常用：3-8' },
      { key: 'automation.daily_token_budget', type: 'int', group: '自动化', label: '每日 Token 预算', hint: '全局每日软预算参考值，用于提醒和限制高频自动任务。', example: '默认：50000' },
      { key: 'automation.npc_diary_llm_max_per_week', type: 'int', group: '自动化', label: 'NPC 周日记上限', hint: '每个 NPC 每周最多调用 LLM 生成多少次日记，控制成本和频率。', example: '默认：2' },
      { key: 'npc_soulmap.enabled', type: 'bool', group: 'NPC 画像', label: 'NPC 灵魂画像', hint: '开启后维护 NPC 长期画像，用于日记和对话中的个性一致性。', example: '推荐：开启' },
      { key: 'npc_soulmap.auto_capture_enabled', type: 'bool', group: 'NPC 画像', label: '自动捕捉画像', hint: '从互动和故事中自动提取 NPC 的长期特征。关闭后只能手动维护。', example: '推荐：开启' },
      { key: 'npc_soulmap.min_score', type: 'float', group: 'NPC 画像', label: '画像入库分数', hint: '提取内容达到这个分数才写入画像。越高越严格，越低越容易收进琐碎信息。', example: '常用：0.5-0.75' },
      { key: 'npc_soulmap.max_items_per_npc', type: 'int', group: 'NPC 画像', label: '单 NPC 画像上限', hint: '每个 NPC 最多保存多少条长期画像。过高会增加上下文噪音。', example: '常用：16-40' },
      { key: 'npc_soulmap.prompt_limit', type: 'int', group: 'NPC 画像', label: '注入画像条数', hint: '写日记或构造上下文时最多取多少条画像。不是存储上限，是使用上限。', example: '常用：4-8' },
      { key: 'nickname.enabled', type: 'bool', group: '群名片', label: '群名片功能', hint: '开启后允许生成/应用群名片候选。需要平台和群号配置正确；新部署建议确认后再开。', example: '低压：关闭' },
      { key: 'nickname.group_id', type: 'string', group: '群名片', label: '目标群号', hint: '需要应用群名片的群 ID。只影响群名片功能，不影响 RAG。', example: '例如：562065857' },
      { key: 'nickname.platform_id', type: 'string', group: '群名片', label: '平台账号', hint: '机器人所在平台账号或适配器 ID。留空时使用默认上下文。', example: '不确定可留空' },
      { key: 'nickname.candidate_count', type: 'int', group: '群名片', label: '候选数量', hint: '一次生成多少个群名片候选。数量越多，选择空间越大，但也更耗时。', example: '常用：5-12' },
      { key: 'nickname.max_length', type: 'int', group: '群名片', label: '名片最大长度', hint: '限制群名片长度，避免平台拒绝或显示拥挤。', example: '常用：16-30' },
      { key: 'nickname.avoid_repeat_days', type: 'int', group: '群名片', label: '避免重复天数', hint: '多少天内不重复使用相似名片。', example: '常用：7-30' },
      { key: 'proactivity.enable_heartbeat', type: 'bool', group: '主动性', label: '主动性心跳', hint: '后台定期扫描世界状态并生成主动候选，不等于直接发消息。新部署和 Provider 限流时建议关闭。', example: '低压：关闭' },
      { key: 'proactivity.interval_minutes', type: 'int', group: '主动性', label: '心跳间隔分钟', hint: '后台检查主动候选的间隔。太短会增加调用压力，太长会显得迟钝。', example: '常用：20-60' },
      { key: 'proactivity.auto_thinking_days', type: 'int', group: '主动性', label: '自动思考天数', hint: '主动性检查会回看最近多少天的世界事件。越大越容易联系旧事，也更耗上下文。', example: '常用：3-10' },
      { key: 'proactivity.daily_share', type: 'bool', group: '主动性', label: '每日分享候选', hint: '允许根据当天世界生成一条分享型主动候选。不会绕过审核和发送限制。', example: '推荐：开启' },
      { key: 'proactivity.event_notifications', type: 'bool', group: '主动性', label: '事件提醒候选', hint: '重要事件发生时生成提醒型候选，例如目标变化、日程、世界事件。', example: '推荐：开启' },
      { key: 'proactivity.max_llm_calls_per_day', type: 'int', group: '主动性', label: '每日主动 LLM 上限', hint: '限制主动性模块每天最多调用多少次 LLM，防止费用和频率失控。', example: '常用：1-5' },
      { key: 'proactivity.max_daily_candidates', type: 'int', group: '主动性', label: '每日主动候选上限', hint: '每天最多留下多少条主动候选。候选不是直接发送，但太多会让审核拥挤。', example: '常用：1-4' },
      { key: 'proactivity.min_interval_minutes', type: 'int', group: '主动性', label: '主动最小间隔', hint: '两次主动候选之间的最小间隔分钟数，用来避免频繁打扰。', example: '默认：180' },
      { key: 'proactivity.quiet_hours_start', type: 'int', group: '主动性', label: '静默开始小时', hint: '进入静默时段后主动候选会更克制。使用 0-23 的小时。', example: '例如：22' },
      { key: 'proactivity.quiet_hours_end', type: 'int', group: '主动性', label: '静默结束小时', hint: '静默时段结束小时。跨天静默可用开始 22、结束 8。', example: '例如：8' },
      { key: 'token_budget.daily_soft_limit', type: 'int', group: 'Token', label: '每日软上限', hint: '超过后前端和日志会提示谨慎，但不一定硬性阻断。', example: '默认：40000' },
      { key: 'token_budget.daily_hard_limit', type: 'int', group: 'Token', label: '每日硬上限', hint: '超过后高成本任务应停止或拒绝，避免费用失控。', example: '默认：50000' },
      { key: 'token_budget.single_task_max_tokens', type: 'int', group: 'Token', label: '单任务 Token 上限', hint: '限制单次任务最多使用多少 Token，防止一次生成拖垮预算。', example: '默认：12000' },
      { key: 'providers.default_provider_id', type: 'string', group: '模型', label: '默认 Provider ID', hint: '指定默认 LLM provider。留空时使用 AstrBot 当前默认 provider。', example: '不确定可留空' },
      { key: 'economy.base_balance', type: 'int', group: '经济', label: '初始余额', hint: '世界初始化或经济模型参考用的基础余额。', example: '默认：100000' },
      { key: 'economy.comfort_balance', type: 'int', group: '经济', label: '舒适余额线', hint: '余额高于此线时，消费压力较低，角色更容易选择舒适方案。', example: '默认：100000' },
      { key: 'economy.safety_reserve', type: 'int', group: '经济', label: '安全储备线', hint: '低于这条线时会更保守，目标和消费会受到压力影响。', example: '默认：60000' },
      { key: 'economy.wealthy_balance', type: 'int', group: '经济', label: '宽裕余额线', hint: '高于这条线时经济状态会更宽裕，高价值目标阻力会降低。', example: '默认：200000' },
      { key: 'simulation.enable_npc_daily_storylines', type: 'bool', group: '模拟', label: 'NPC 每日故事线', hint: '世界推进时为重要 NPC 生成每日故事片段，并写入对应 NPC 记忆 scope。', example: '推荐：开启' },
      { key: 'simulation.enable_goal_lifecycle', type: 'bool', group: '模拟', label: '目标生命周期', hint: '允许目标从想要、犹豫、预约到购买/放弃自然推进。', example: '推荐：开启' },
      { key: 'simulation.enable_auto_opportunity_choice', type: 'bool', group: '模拟', label: '自动机会选择', hint: '让系统根据财富、疲劳、欲望和压力自动接受或放弃机会。', example: '推荐观察后开启' },
      { key: 'simulation.enable_daily_random_events', type: 'bool', group: '模拟', label: '每日随机事件', hint: '开启后每天可能出现小事件，让世界不完全机械重复。', example: '推荐：开启' },
      { key: 'fatigue.rest_fatigue_threshold', type: 'float', group: '疲劳', label: '疲劳休息阈值', hint: '疲劳高于该值时更容易触发休息和恢复逻辑。', example: '默认：0.72' },
      { key: 'fatigue.rest_energy_threshold', type: 'float', group: '疲劳', label: '低精力阈值', hint: '精力低于该值时更容易安排低负担活动。', example: '默认：0.28' },
      { key: 'fatigue.rest_debt_threshold', type: 'float', group: '疲劳', label: '休息债阈值', hint: '长期透支超过该值时，系统会更强烈地推动恢复。', example: '默认：0.68' },
      { key: 'fatigue.max_work_streak', type: 'int', group: '疲劳', label: '连续工作上限', hint: '连续工作超过该天数后，疲劳逻辑会更倾向安排休息。', example: '默认：3' },
      { key: 'fatigue.natural_recovery_quality', type: 'float', group: '疲劳', label: '自然恢复质量', hint: '普通留白和轻休息带来的恢复强度。', example: '默认：0.08' },
      { key: 'fatigue.forced_recovery_quality', type: 'float', group: '疲劳', label: '强制恢复质量', hint: '疲劳触发强制休息时的恢复强度。', example: '默认：0.26' },
      { key: 'fatigue.deep_recovery_quality', type: 'float', group: '疲劳', label: '深度恢复质量', hint: '高质量休息或深度恢复事件的恢复强度。', example: '默认：0.34' },
      { key: 'rag.enable_rag_compaction', type: 'bool', group: 'RAG 记忆', label: 'RAG 自动压缩', hint: 'RAG 条目过多时压缩低价值旧记忆，保留近期和高重要度内容。建议开启。', example: '推荐：开启' },
      { key: 'rag.compact_max_entries', type: 'int', group: 'RAG 记忆', label: '压缩触发条数', hint: '单个 scope 超过多少条后触发压缩。太低会过早摘要，太高会让检索变慢。', example: '默认：260' },
      { key: 'rag.compact_keep_recent', type: 'int', group: 'RAG 记忆', label: '压缩保留近期数', hint: '压缩时无论重要度如何，保留最近多少条原文记忆。', example: '默认：140' },
      { key: 'rag.compact_min_importance', type: 'float', group: 'RAG 记忆', label: '重要记忆保留线', hint: '重要度高于该值的旧记忆会尽量保留原文。', example: '默认：0.78' },
      { key: 'rag.rag_max_results', type: 'int', group: 'RAG 记忆', label: '默认检索条数', hint: 'RAG 搜索默认返回多少条。过多会让上下文变吵。', example: '默认：6' },
      { key: 'rag.rag_entry_char_limit', type: 'int', group: 'RAG 记忆', label: '单条记忆长度', hint: '单条 RAG 记忆最大字符数，超出会截断，避免长文本污染检索。', example: '默认：900' },
      { key: 'rag_connection.enabled', type: 'bool', group: '数据库 RAG', label: '启用数据库 RAG', hint: '开启后尝试使用 MySQL 存元数据、Milvus 存向量。失败会回退 JSONL。', example: '没配数据库：关闭' },
      { key: 'rag_connection.mysql_host', type: 'string', group: '数据库 RAG', label: 'MySQL 主机', hint: 'MySQL 服务地址。本机通常填 localhost；Docker 或远程数据库填对应主机。', example: 'localhost' },
      { key: 'rag_connection.mysql_port', type: 'int', group: '数据库 RAG', label: 'MySQL 端口', hint: 'MySQL 默认端口。只有你改过数据库端口时才需要改。', example: '3306' },
      { key: 'rag_connection.mysql_user', type: 'string', group: '数据库 RAG', label: 'MySQL 用户', hint: '用于创建/访问 RAG 数据库的用户名。建议正式部署使用专用用户。', example: 'root 或专用用户' },
      { key: 'rag_connection.mysql_password', type: 'string', group: '数据库 RAG', label: 'MySQL 密码', hint: '可以留空，推荐通过 PHROLOVA_MYSQL_PASSWORD 环境变量设置，避免写进配置文件。', example: '推荐：环境变量' },
      { key: 'rag_connection.mysql_database', type: 'string', group: '数据库 RAG', label: 'MySQL 数据库名', hint: '插件会自动创建这个库和表。多人部署时每个实例建议用不同库名。', example: 'phrolova_rag' },
      { key: 'rag_connection.milvus_host', type: 'string', group: '数据库 RAG', label: 'Milvus 主机', hint: 'Milvus 向量数据库地址。本机 Docker standalone 通常是 localhost。', example: 'localhost' },
      { key: 'rag_connection.milvus_port', type: 'int', group: '数据库 RAG', label: 'Milvus 端口', hint: 'Milvus gRPC 默认端口。', example: '19530' },
      { key: 'rag_connection.milvus_user', type: 'string', group: '数据库 RAG', label: 'Milvus 用户', hint: '无认证的 Milvus 可以留空。开启认证后填写用户名。', example: '无认证可留空' },
      { key: 'rag_connection.milvus_password', type: 'string', group: '数据库 RAG', label: 'Milvus 密码', hint: '无认证可留空；有密码时推荐通过 PHROLOVA_MILVUS_PASSWORD 环境变量设置。', example: '推荐：环境变量' },
      { key: 'rag_connection.embedding_provider', type: 'string', group: 'Embedding', label: 'Embedding 提供方', hint: '可填 dashscope、siliconflow、openai、openai_compatible。SiliconFlow 属于 OpenAI-compatible 调用方式。', example: 'siliconflow' },
      { key: 'rag_connection.embedding_model', type: 'string', group: 'Embedding', label: 'Embedding 模型', hint: '用于向量化文本的模型名。模型要和提供方匹配。', example: 'Qwen/Qwen3-Embedding-8B' },
      { key: 'rag_connection.embedding_base_url', type: 'string', group: 'Embedding', label: 'API Base URL', hint: 'OpenAI-compatible 服务地址。DashScope 通常不用填；SiliconFlow 填官方 v1 地址。', example: 'https://api.siliconflow.cn/v1' },
      { key: 'rag_connection.embedding_api_key_env', type: 'string', group: 'Embedding', label: 'Key 环境变量名', hint: '这里填环境变量名，不填真实 key。程序会从这个环境变量读取 API Key。', example: 'SILICONFLOW_API_KEY' },
      { key: 'rag_connection.embedding_dim', type: 'int', group: 'Embedding', label: '向量维度', hint: '默认维度配置。OpenAI-compatible 首次写入会按实际向量长度创建 Milvus collection。', example: 'DashScope 1024；Qwen3 常见 4096' },
      { key: 'rag_connection.livingmemory_sync_enabled', type: 'bool', group: 'RAG 记忆', label: '同步 LivingMemory', hint: '写入 RAG 时额外推送到 LivingMemory 插件。没有安装或不想联动时关闭。', example: '默认：关闭' },
      { key: 'pages.allow_world_actions', type: 'bool', group: '前端', label: '允许前端写世界', hint: '关闭后前端只能查看，不能推进世界、接受机会或修改关键数据。', example: '调试期：开启' },
      { key: 'pages.default_rag_limit', type: 'int', group: '前端', label: 'RAG 显示数量', hint: '前端默认显示多少条 RAG 记忆。', example: '默认：16' },
      { key: 'pages.default_npc_story_limit', type: 'int', group: '前端', label: 'NPC 故事显示数', hint: '前端查看 NPC 故事线时默认显示多少条。', example: '默认：18' },
      { key: 'schedule.wake', type: 'string', group: '作息', label: '起床时间', hint: '日程生成和当前状态推断使用的默认起床时间。', example: '08:20' },
      { key: 'schedule.morning_start', type: 'string', group: '作息', label: '上午开始', hint: '上午活动开始时间，用于时间线和日程默认分段。', example: '09:00' },
      { key: 'schedule.noon', type: 'string', group: '作息', label: '中午时间', hint: '中午分段时间，用于安排午餐、休息等活动。', example: '12:00' },
      { key: 'schedule.afternoon', type: 'string', group: '作息', label: '下午开始', hint: '下午活动开始时间。', example: '14:00' },
      { key: 'schedule.evening', type: 'string', group: '作息', label: '傍晚时间', hint: '傍晚分段时间，用于晚饭、通勤、散步等事件。', example: '18:30' },
      { key: 'schedule.night', type: 'string', group: '作息', label: '夜间时间', hint: '夜间分段时间，影响日记和当前状态描述。', example: '22:30' },
      { key: 'limits.world_changes', type: 'int', group: '生成上限', label: '世界变化上限', hint: '一次 LLM 世界推进最多接受多少条世界变化。', example: '默认：5' },
      { key: 'limits.direct_impacts', type: 'int', group: '生成上限', label: '直接影响上限', hint: '一次世界推进最多接受多少条直接影响弗洛洛的事件。', example: '默认：3' },
      { key: 'limits.economic_events', type: 'int', group: '生成上限', label: '经济事件上限', hint: '一次世界推进最多接受多少条经济相关事件。', example: '默认：3' },
      { key: 'limits.opportunities', type: 'int', group: '生成上限', label: '机会数量上限', hint: '一次世界推进最多生成多少个机会。', example: '默认：3' },
      { key: 'limits.npc_updates', type: 'int', group: '生成上限', label: 'NPC 更新上限', hint: '一次世界推进最多接受多少条 NPC 状态更新。', example: '默认：4' },
    ];
    const get = (path, def) => {
      const parts = path.split('.');
      let v = cfg;
      for (const p of parts) v = v?.[p];
      return v === undefined ? def : v;
    };
    const groupNotes = {
      '世界核心': '控制聊天、日记和世界快照之间的基础连接。',
      '启动': '决定 AstrBot 启动或插件重载时会不会自动补数据。',
      '自动化': '控制自动生成、自动提取和自动调用 LLM 的频率。',
      'NPC 画像': '影响 NPC 长期个性、关系记忆和日记一致性。',
      '群名片': '只影响群名片候选和应用，不影响世界模拟。',
      '主动性': '生成“可能要主动说点什么”的候选，不等于直接发消息。',
      'Token': '用于约束自动任务成本，避免一次或一天内调用过多。',
      '模型': '让插件选择指定 LLM provider；不确定时留空。',
      '经济': '影响消费压力、目标阻力和机会选择。',
      '模拟': '控制世界推进时哪些子系统参与演化。',
      '疲劳': '影响休息、工作连续性和恢复质量。',
      'RAG 记忆': '控制叙事记忆的压缩、检索数量和外部同步。',
      '数据库 RAG': '配置 MySQL 和 Milvus。未启用或连接失败会回退 JSONL。',
      'Embedding': '配置文本向量化。只在使用 Milvus 语义检索时需要。',
      '前端': '控制 dashboard 默认显示数量和是否允许写入世界。',
      '作息': '影响时间线分段、当前状态和日记节奏。',
      '生成上限': '限制 LLM 世界推进一次最多接受多少变化，防止过载。',
    };
    const renderField = (f) => {
      const value = get(f.key, '');
      const control = f.type === 'bool'
        ? `<select class="text-input setting-control" data-key="${escapeHtml(f.key)}" data-type="bool">
            <option value="true" ${value ? 'selected' : ''}>开启</option>
            <option value="false" ${!value ? 'selected' : ''}>关闭</option>
          </select>`
        : `<input class="text-input setting-control" data-key="${escapeHtml(f.key)}" data-type="${escapeHtml(f.type)}" value="${escapeHtml(value)}">`;
      return `<div class="setting-row">
        <div class="setting-copy">
          <div class="setting-titleline">
            <span class="setting-name">${escapeHtml(f.label || f.key)}</span>
            <span class="setting-help" tabindex="0" aria-label="${escapeHtml(f.hint || '')}" data-title="${escapeHtml(f.label || f.key)}" data-hint="${escapeHtml(f.hint || '暂无说明')}" data-example="${escapeHtml(f.example || '')}">?</span>
          </div>
          <div class="setting-key">${escapeHtml(f.key)}</div>
        </div>
        ${control}
      </div>`;
    };
    const groups = [];
    fields.forEach(f => {
      let group = groups.find(item => item.name === f.group);
      if (!group) {
        group = { name: f.group || '配置', items: [] };
        groups.push(group);
      }
      group.items.push(f);
    });
    form.innerHTML = groups.map(group => `
      <section class="setting-section">
        <div class="setting-section-head">
          <h3>${escapeHtml(group.name)}</h3>
          <span>${escapeHtml(groupNotes[group.name] || '')}</span>
        </div>
        <div class="setting-section-grid">
          ${group.items.map(renderField).join('')}
        </div>
      </section>
    `).join('');
    bindSettingTooltips(form);
    if ($('#settingsStatus')) $('#settingsStatus').textContent = '配置已加载';
  }

  function bindSettingTooltips(root) {
    let layer = $('#settingTooltipLayer');
    if (!layer) {
      layer = document.createElement('div');
      layer.id = 'settingTooltipLayer';
      layer.className = 'setting-tooltip';
      document.body.appendChild(layer);
      window.addEventListener('scroll', () => { layer.style.display = 'none'; }, true);
      window.addEventListener('resize', () => { layer.style.display = 'none'; });
    }
    const show = (node) => {
      const title = node.dataset.title || '';
      const hint = node.dataset.hint || '暂无说明';
      const example = node.dataset.example || '';
      layer.innerHTML = `
        <b>${escapeHtml(title)}</b>
        <span>${escapeHtml(hint)}</span>
        ${example ? `<em>${escapeHtml(example)}</em>` : ''}
      `;
      layer.style.display = 'block';
      layer.style.left = '0px';
      layer.style.top = '0px';
      const rect = node.getBoundingClientRect();
      const margin = 10;
      const width = layer.offsetWidth;
      const height = layer.offsetHeight;
      let left = rect.left + rect.width / 2 - width / 2;
      left = Math.max(margin, Math.min(left, window.innerWidth - width - margin));
      let top = rect.top - height - 8;
      if (top < margin) top = rect.bottom + 8;
      top = Math.max(margin, Math.min(top, window.innerHeight - height - margin));
      layer.style.left = `${left}px`;
      layer.style.top = `${top}px`;
    };
    const hide = () => {
      layer.style.display = 'none';
    };
    $$('.setting-help', root).forEach(node => {
      node.addEventListener('mouseenter', () => show(node));
      node.addEventListener('focus', () => show(node));
      node.addEventListener('mouseleave', hide);
      node.addEventListener('blur', hide);
    });
  }

  async function saveSettings() {
    const form = $('#settingsForm');
    if (!form) return;
    const fields = $$('[data-key]', form);
    const cfg = {};
    for (const f of fields) {
      const key = f.dataset.key;
      const type = f.dataset.type;
      let v = f.value;
      if (type === 'bool') v = v === 'true';
      else if (type === 'int') {
        if (v === '') continue;
        v = parseInt(v);
      }
      else if (type === 'float') {
        if (v === '') continue;
        v = parseFloat(v);
      }
      const parts = key.split('.');
      let o = cfg;
      while (parts.length > 1) { const p = parts.shift(); o[p] = o[p] || {}; o = o[p]; }
      o[parts[0]] = v;
    }
    const r = await api('config/runtime', { method: 'POST', body: cfg });
    if (r.ok) toast('设置已保存'); else toast(r.error || '失败', 'error');
  }

  async function runCommand() {
    const cmd = $('#cmdInput')?.value.trim() || '';
    if (!cmd) return;
    const out = $('#cmdOutput');
    if (out) out.textContent = `> ${cmd}\n执行中...`;
    try {
      const r = await api('chat/cmd', { method: 'POST', body: { cmd } });
      if (out) out.textContent = `> ${cmd}\n${r.ok ? (r.output || r.text || '完成') : (r.error || '失败')}`;
    } catch (e) {
      if (out) out.textContent = `> ${cmd}\n错误: ${e.message}`;
    }
  }

  function runCommandFromPanel(cmd) {
    const h = $('#cmdHistory');
    if (!h) return;
    const in_ = document.createElement('div'); in_.className = 'cmd-line in'; in_.textContent = `> ${cmd}`;
    h.appendChild(in_);
    api('chat/cmd', { method: 'POST', body: { cmd } }).then(r => {
      const out = document.createElement('div');
      out.className = 'cmd-line ' + (r.ok ? 'out' : 'err');
      out.textContent = r.ok ? (r.output || r.text || '完成') : (r.error || '失败');
      h.appendChild(out);
      h.scrollTop = h.scrollHeight;
    });
  }

  async function loadDiag() {
    const el = $('#diagInfo');
    if (!el) return;
    try {
      const [state, settings, npcs, health, surface] = await Promise.all([
        api('world/state'),
        api('config/runtime'),
        api('world/npcs'),
        api('world/health', { method: 'POST' }),
        api('world/diagnostics'),
      ]);
      const surfaceCounts = surface?.counts || {};
      const surfaceIssues = surface?.issues || [];
      const ragBackend = surface?.rag_backend || health?.summary?.rag_backend || {};
      const ragEnabled = !!ragBackend.enabled;
      const ragBackendText = ragEnabled
        ? `${ragBackend.backend || 'jsonl'} · MySQL ${ragBackend.mysql_available ? 'OK' : '未连接'} · Milvus ${ragBackend.milvus_available ? 'OK' : '未连接'} · ${ragBackend.embedding_provider || '-'} / ${ragBackend.embedding_model || '-'}`
        : '未启用 · JSONL';
      const ragTone = ragEnabled
        ? (ragBackend.mysql_available ? (ragBackend.milvus_available ? 'success' : 'warn') : 'danger')
        : 'warn';
      const countRows = Object.entries(surfaceCounts).map(([k, v]) => `
        <div class="item tone-info"><div class="item-title">${escapeHtml(k)}</div><div class="item-body">${escapeHtml(v)}</div></div>
      `).join('');
      const issueRows = surfaceIssues.length
        ? surfaceIssues.map(i => `<div class="item tone-${statusTone(i.severity)}">
            <div class="item-title">${escapeHtml(i.label || i.code || '')} <span class="badge">${escapeHtml(i.severity || '')}</span></div>
            <div class="item-meta">${escapeHtml(i.path || '')}</div>
            <div class="item-body">${escapeHtml(i.message || '')}</div>
          </div>`).join('')
        : '<div class="empty">世界表层暂无诊断问题</div>';
      el.innerHTML = `
        <div class="item tone-info"><div class="item-title">当前日期</div><div class="item-body">${escapeHtml(state.current_date || '-')}</div></div>
        <div class="item tone-info"><div class="item-title">最后 tick</div><div class="item-body">${escapeHtml(state.last_world_tick || '-')}</div></div>
        <div class="item tone-info"><div class="item-title">NPC 总数</div><div class="item-body">${(npcs.npcs || []).length}</div></div>
        <div class="item tone-info"><div class="item-title">重要 NPC</div><div class="item-body">${(npcs.npcs || []).filter(n => n.sub_type === 'important').length}</div></div>
        <div class="item tone-${health.summary?.ok ? 'success' : 'danger'}"><div class="item-title">核心健康</div><div class="item-body">${health.summary?.ok ? 'OK' : '存在问题'}</div></div>
        <div class="item tone-${surface?.ok ? 'success' : 'warn'}"><div class="item-title">世界表层</div><div class="item-body">${surface?.ok ? 'OK' : '需要关注'} · ${escapeHtml(surface?.checked_at || '-')}</div></div>
        <div class="item tone-${ragTone}"><div class="item-title">RAG 后端</div><div class="item-body">${escapeHtml(ragBackendText)}</div></div>
        <div class="item tone-info"><div class="item-title">数据版本</div><div class="item-body">${escapeHtml(surface?.data_version || '-')}</div></div>
        <div class="item tone-${(settings?.config || settings?.runtime_config || {})?.automation?.auto_llm_world_tick ? 'success' : 'warn'}"><div class="item-title">自动 LLM</div><div class="item-body">${(settings?.config || settings?.runtime_config || {})?.automation?.auto_llm_world_tick ? '开' : '关'}</div></div>
        <div class="subpanel span-2"><div class="panel-head"><h2>世界表层计数</h2></div><div class="item-grid compact">${countRows || '<div class="empty">暂无计数</div>'}</div></div>
        <div class="subpanel span-2"><div class="panel-head"><h2>世界表层问题</h2></div><div class="item-grid compact">${issueRows}</div></div>
      `;
    } catch (e) { el.innerHTML = '<div class="empty">诊断信息加载失败</div>'; }
  }

  function generateDiaryFromUi(btn, statusEl, opts) {
    opts = opts || {};
    const date = opts.date || $('#worldDate')?.value || todayStr();
    const overwrite = opts.overwrite !== false;
    if (diaryGenerationInFlight) {
      const message = '已有日记生成请求正在进行，请稍候。';
      if (statusEl) {
        statusEl.style.display = '';
        statusEl.textContent = message;
      }
      toast(message, 'warn');
      return Promise.resolve({ ok: false, error: 'diary_generation_in_progress', message });
    }
    diaryGenerationInFlight = true;
    if (statusEl) {
      statusEl.style.display = '';
      statusEl.textContent = '日记生成中，请稍候...';
    }
    return withLoading(btn, () => api('diary/generate', { method: 'POST', body: { date, overwrite } })).then(r => {
      if (!r) {
        if (statusEl) statusEl.textContent = '生成请求失败';
        toast('日记生成请求失败', 'error');
        return null;
      }
      if (statusEl) {
        statusEl.textContent = r.ok
          ? `已生成 ${r.date || date}：${(r.content || '').slice(0, 160)}`
          : errorMessage(r, '日记生成失败');
      }
      if (r.ok) {
        toast('日记已生成');
        loadDiaryDateList();
        loadDiaryContent(r.date || date);
        renderDailySnapshots(r.date || date);
        renderInterestingHighlights(r.date || date);
      } else {
        toast(errorMessage(r, '日记生成失败'), 'error');
      }
      return r;
    }).finally(() => {
      diaryGenerationInFlight = false;
    });
  }

  let _renameNpcId = null;
  const _npcSoulMapCache = {};

  function setDeleteSummary(kind) {
    const rootId = kind === 'calendar' ? 'calendarDeleteDates' : 'diaryDeleteDates';
    const summaryId = kind === 'calendar' ? 'calendarDeletePreview' : 'deleteSelectionSummary';
    const selected = Array.from($$('#' + rootId + ' .date-chip.selected')).map(el => el.dataset.date);
    const summary = $('#' + summaryId);
    const diaryPreview = kind === 'diary' ? $('#diaryDeletePreview') : null;
    if (!summary) return;
    if (!selected.length) {
      summary.innerHTML = '<div class="subtle">尚未选择日期</div>';
      if (diaryPreview) diaryPreview.innerHTML = '<div class="empty">选择日期后显示待删除日记</div>';
      return;
    }
    summary.innerHTML = `<div class="item">
      <div class="item-title">已选择 ${selected.length} 个日期</div>
      <div class="item-body">${escapeHtml(selected.join('、'))}</div>
    </div>`;
    if (diaryPreview) {
      diaryPreview.innerHTML = selected.map(date => `<div class="item">
        <div class="item-title">${escapeHtml(date)}</div>
        <div class="item-body">提交后将删除这一天的日记文件和缓存视图。</div>
      </div>`).join('');
    }
  }

  function renderDeleteDateChips(containerId, dates, kind) {
    const el = $('#' + containerId);
    if (!el) return;
    if (!dates.length) {
      el.innerHTML = '<div class="empty">没有可删除日期</div>';
      setDeleteSummary(kind);
      return;
    }
    el.innerHTML = dates.map(date => `<button type="button" class="date-chip" data-date="${escapeHtml(date)}">${escapeHtml(date)}</button>`).join('');
    $$('#' + containerId + ' .date-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        chip.classList.toggle('selected');
        setDeleteSummary(kind);
      });
    });
    setDeleteSummary(kind);
  }

  function openDiaryDeleteModal(preselectDate) {
    if ($('#diaryDeleteError')) $('#diaryDeleteError').textContent = '';
    api('diary/dates').then(d => {
      const dates = d?.dates || [];
      renderDeleteDateChips('diaryDeleteDates', dates, 'diary');
      const selectedDate = preselectDate && dates.includes(preselectDate) ? preselectDate : '';
      if ($('#diaryDeletePicker')) $('#diaryDeletePicker').value = selectedDate;
      if (selectedDate) {
        const chip = $(`#diaryDeleteDates .date-chip[data-date="${selectedDate}"]`);
        if (chip) chip.classList.add('selected');
        setDeleteSummary('diary');
      }
      openModal('diaryDeleteModal');
    }).catch(e => {
      if ($('#diaryDeleteDates')) $('#diaryDeleteDates').innerHTML = '<div class="empty">日记日期加载失败</div>';
      if ($('#diaryDeleteError')) $('#diaryDeleteError').textContent = e.message || String(e);
      openModal('diaryDeleteModal');
    });
  }

  function openCalendarDeleteModal() {
    if ($('#calendarDeleteError')) $('#calendarDeleteError').textContent = '';
    api('calendar/view').then(d => {
      const map = d?.events_by_date || d?.dates || {};
      const dates = Object.keys(map).sort();
      renderDeleteDateChips('calendarDeleteDates', dates, 'calendar');
      if ($('#calendarDeletePicker')) {
        const first = dates[0] || todayStr();
        $('#calendarDeletePicker').value = first.slice(0, 7);
      }
      openModal('calendarDeleteModal');
    }).catch(e => {
      if ($('#calendarDeleteDates')) $('#calendarDeleteDates').innerHTML = '<div class="empty">日历日期加载失败</div>';
      if ($('#calendarDeleteError')) $('#calendarDeleteError').textContent = e.message || String(e);
      openModal('calendarDeleteModal');
    });
  }

  function initGlobals() {
    document.addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const action = btn.dataset.action;
      const npcId = btn.dataset.npcId || btn.dataset.impId;
      if (action === 'view-profile') openNpcProfile(npcId);
      else if (action === 'read-npc-diary') openNpcDiary(npcId);
      else if (action === 'soulmap-add') {
        const field = $('#soulmapFieldInput')?.value.trim() || '备注';
        const text = $('#soulmapTextInput')?.value.trim() || '';
        const score = parseFloat($('#soulmapScoreInput')?.value || '0.7');
        if (!npcId || !text) { toast('请填写画像内容', 'error'); return; }
        const btn = e.target.closest('button');
        withLoading(btn, () => api('npc/soulmap_save', { body: { npc_id: npcId, item: { field, text, score, source: 'manual' } } })).then(r => {
          if (!r) return;
          if (r.ok) { toast('画像已添加'); openNpcProfile(npcId); }
          else toast(r.error || '添加失败', 'error');
        });
      } else if (action === 'soulmap-edit') {
        const itemId = btn.dataset.itemId;
        const item = ((_npcSoulMapCache[npcId] || {}).items || []).find(x => x.id === itemId);
        if (!item) { toast('未找到画像条目', 'error'); return; }
        const field = prompt('字段/特征：', item.field || '备注');
        if (field === null) return;
        const text = prompt('画像内容：', item.text || '');
        if (text === null || !text.trim()) return;
        const scoreRaw = prompt('评分 0-1：', String(item.score ?? 0.7));
        if (scoreRaw === null) return;
        const score = Math.max(0, Math.min(1, parseFloat(scoreRaw) || 0));
        api('npc/soulmap_save', { body: { npc_id: npcId, item: { id: itemId, field, text, score, reason: item.reason || '', source: item.source || 'manual' } } }).then(r => {
          if (r.ok) { toast('画像已保存'); openNpcProfile(npcId); }
          else toast(r.error || '保存失败', 'error');
        });
      } else if (action === 'soulmap-delete') {
        const itemId = btn.dataset.itemId;
        if (!npcId || !itemId || !confirm('删除这条画像？')) return;
        api('npc/soulmap_delete', { body: { npc_id: npcId, item_id: itemId } }).then(r => {
          if (r.ok) { toast('画像已删除'); openNpcProfile(npcId); }
          else toast(r.error || '删除失败', 'error');
        });
      } else if (action === 'soulmap-clear') {
        if (!npcId || !confirm('清空该 NPC 的全部 SoulMap 画像？')) return;
        api('npc/soulmap_clear', { body: { npc_id: npcId } }).then(r => {
          if (r.ok) { toast('画像已清空'); openNpcProfile(npcId); }
          else toast(r.error || '清空失败', 'error');
        });
      } else if (action === 'soulmap-limit') {
        const value = parseInt($('#soulmapLimitInput')?.value || '24');
        if (!npcId || !value) { toast('请输入有效上限', 'error'); return; }
        api('npc/soulmap_limit', { body: { npc_id: npcId, max_items: value } }).then(r => {
          if (r.ok) { toast('上限已保存'); openNpcProfile(npcId); }
          else toast(r.error || '保存失败', 'error');
        });
      }
      else if (action === 'set-outline') {
        switchToControl('important-npc');
        setTimeout(() => {
          const sel = $('#outlineNpcSelect');
          if (sel) sel.value = npcId;
          if ($('#outlineSlot')) $('#outlineSlot').value = 'today';
          if ($('#outlineText')) $('#outlineText').focus();
        }, 100);
      } else if (action === 'imp-toggle') {
        const r = await api('npc/important_toggle', { body: { npc_id: npcId } });
        if (r.ok) { toast(r.sub_type === 'important' ? '已启用' : '已禁用'); loadImportantNpcs(); renderImportantNpcList(); }
      } else if (action === 'imp-outline' || action === 'imp-profile') {
        switchToControl('important-npc');
        if (action === 'imp-profile') setTimeout(() => openNpcProfile(npcId), 100);
      } else if (action === 'rename-npc') {
        _renameNpcId = npcId;
        if ($('#npcRenameInput')) $('#npcRenameInput').value = '';
        openModal('npcRenameModal');
        if ($('#npcRenameInput')) $('#npcRenameInput').focus();
      } else if (action === 'view-storyline') openNpcProfile(npcId);
      else if (action === 'close-npc-profile') { closeModal('npcProfileModal'); }
      else if (action === 'close-npc-rename') { closeModal('npcRenameModal'); }
      else if (action === 'submit-npc-rename') {
        const name = $('#npcRenameInput')?.value.trim() || '';
        if (!name) { if ($('#npcRenameError')) $('#npcRenameError').textContent = '请输入新名称'; return; }
        const btn = e.target.closest('button');
        withLoading(btn, () => api('world/npc_update', { body: { npc_id: _renameNpcId, name } })).then(r => {
          if (!r) return;
          if (r.ok) { toast('已改名'); closeModal('npcRenameModal'); renderMonitor(); }
          else if ($('#npcRenameError')) $('#npcRenameError').textContent = r.error || '失败';
        });
      } else if (action === 'select-all-delete-dates') {
        $$('#diaryDeleteDates .date-chip').forEach(chip => chip.classList.add('selected'));
        setDeleteSummary('diary');
      } else if (action === 'clear-delete-dates') {
        $$('#diaryDeleteDates .date-chip').forEach(chip => chip.classList.remove('selected'));
        setDeleteSummary('diary');
      } else if (action === 'submit-diary-delete') {
        const dates = Array.from($$('#diaryDeleteDates .date-chip.selected')).map(el => el.dataset.date);
        if (!dates.length) { if ($('#diaryDeleteError')) $('#diaryDeleteError').textContent = '请至少选择一个日期'; return; }
        const btn = e.target.closest('button');
        withLoading(btn, () => api('diary/delete_many', { body: { dates } })).then(r => {
          if (!r) return;
          if (r.ok) { toast(`已删除 ${r.deleted || (r.deleted_dates||[]).length} 篇日记`); closeModal('diaryDeleteModal'); loadDiaryDateList(); renderMonitor(); }
          else if ($('#diaryDeleteError')) $('#diaryDeleteError').textContent = r.error || '删除失败';
        });
      } else if (action === 'close-diary-delete') { closeModal('diaryDeleteModal'); }
      else if (action === 'submit-calendar-delete') {
        const dates = Array.from($$('#calendarDeleteDates .date-chip.selected')).map(el => el.dataset.date);
        if (!dates.length) { if ($('#calendarDeleteError')) $('#calendarDeleteError').textContent = '请至少选择一个日期'; return; }
        const btn = e.target.closest('button');
        withLoading(btn, () => api('calendar/delete_many', { body: { dates } })).then(r => {
          if (!r) return;
          if (r.ok) { toast(`已删除 ${(r.deleted_dates||[]).length} 个日历日期`); closeModal('calendarDeleteModal'); renderCalendarControl(); renderMonitor(); }
          else if ($('#calendarDeleteError')) $('#calendarDeleteError').textContent = r.error || '删除失败';
        });
      } else if (action === 'close-calendar-delete') { closeModal('calendarDeleteModal'); }
      else if (action === 'close-sched-detail') { closeModal('scheduleDetailModal'); }
      else if (action === 'close-varlib-detail') { closeModal('varlibDetailModal'); }
    });
    $$('.modal-backdrop').forEach(m => m.addEventListener('click', (e) => {
      if (e.target === m && !m.hidden && m.id) closeModal(m.id);
    }));
  }

  function switchToControl(sub) {
    document.querySelector('.primary-nav .nav-btn[data-section="control"]')?.click();
    setTimeout(() => {
      const btn = document.querySelector(`.sub-btn[data-control="${sub}"]`);
      if (btn) btn.click();
    }, 50);
  }

  function openNpcProfile(npcId) {
    Promise.all([
      api('world/npc_profile', { query: { npc_id: npcId, limit: 30 } }),
      requestApi('npc/soulmap_get', { query: { npc_id: npcId } }),
    ]).then(([d, soul]) => {
      const npc = d?.profile || {};
      const storylines = d?.storylines || [];
      const soulProfile = soul?.ok ? (soul.data?.profile || {}) : { npc_id: npcId, items: [] };
      const soulMinScore = soul?.ok ? Number(soul.data?.min_score || 0.55) : 0.55;
      _npcSoulMapCache[npcId] = soulProfile;
      if ($('#npcProfileContent')) {
        $('#npcProfileContent').innerHTML = `
          <div class="profile-section">
            <h3>${escapeHtml(npc.name || npcId)}</h3>
            <div class="profile-grid">
              <div class="k">ID</div><div class="v">${escapeHtml(npc.id)}</div>
              <div class="k">角色</div><div class="v">${escapeHtml(npc.role || '-')}</div>
              <div class="k">类型</div><div class="v">${escapeHtml(npc.sub_type || '-')}</div>
              <div class="k">移动</div><div class="v">${escapeHtml(npc.movement_type || '-')}</div>
              <div class="k">归属</div><div class="v">${escapeHtml(npc.home_grid || '-')}</div>
              <div class="k">关系</div><div class="v">${(npc.relationship || 0).toFixed(2)}</div>
              <div class="k">信任</div><div class="v">${(npc.trust || 0).toFixed(2)}</div>
              <div class="k">压力</div><div class="v">${(npc.pressure || 0).toFixed(2)}</div>
            </div>
          </div>
          <div class="profile-section">
            <h3>当前状态</h3>
            <p>${escapeHtml(npc.current_state || '-')}</p>
            <h3>近况</h3>
            <p>${escapeHtml(npc.recent_story || '-')}</p>
          </div>
          <div class="profile-section">
            <h3>故事线（最近 ${storylines.length} 条）</h3>
            ${storylines.length ? storylines.map(s => `<div class="item">
              <div class="item-meta">${escapeHtml(s.date || '')}</div>
              <div class="item-body">${escapeHtml(s.story || s.state || '')}</div>
            </div>`).join('') : '<div class="empty">无</div>'}
          </div>
          ${renderNpcSoulMapSection(npcId, soulProfile, soulMinScore)}
        `;
      }
      openModal('npcProfileModal');
    });
  }

  function renderNpcSoulMapSection(npcId, profile, minScore) {
    const items = profile?.items || [];
    const maxItems = profile?.max_items || 24;
    const mappedInfo = [
      profile?.user_id ? `账号 ${profile.user_id}` : '',
      (profile?.address_names || []).length ? `称呼 ${profile.address_names.join(' / ')}` : '',
    ].filter(Boolean).join(' · ');
    const rows = items.length ? items.map(item => {
      const score = Number(item.score || 0);
      const pass = score >= minScore;
      return `<div class="soulmap-card ${pass ? 'pass' : ''}">
        <div class="soulmap-card-head">
          <div>
            <div class="item-title">${escapeHtml(item.field || '备注')} <span class="badge ${pass ? 'green' : 'gold'}">${score.toFixed(2)}</span></div>
            <div class="item-meta">${escapeHtml(item.source || 'manual')} · ${escapeHtml(item.reason || '手动记录')} · 命中 ${Number(item.hits || 1)}</div>
          </div>
          <div class="item-actions">
            <button class="btn tiny" data-action="soulmap-edit" data-npc-id="${escapeHtml(npcId)}" data-item-id="${escapeHtml(item.id)}">编辑</button>
            <button class="btn tiny danger" data-action="soulmap-delete" data-npc-id="${escapeHtml(npcId)}" data-item-id="${escapeHtml(item.id)}">删除</button>
          </div>
        </div>
        <div class="item-body">${escapeHtml(item.text || '')}</div>
      </div>`;
    }).join('') : '<div class="empty">暂无有趣画像。自动捕获会筛掉无聊内容，也可以在这里手动添加。</div>';
    return `
      <div class="profile-section soulmap-section">
        <div class="soulmap-title-row">
          <h3>聊天对象画像 / NPCSoulMap</h3>
          <span class="subtle">${escapeHtml(mappedInfo || '未绑定真实账号或称呼')}</span>
        </div>
        <div class="soulmap-toolbar">
          <label class="field-label inline-field"><span>每人上限</span><input id="soulmapLimitInput" class="text-input" type="number" min="1" max="200" value="${Number(maxItems || 24)}"></label>
          <span class="subtle">自动保存阈值 ${Number(minScore || 0).toFixed(2)}；低于阈值不会注入 prompt。</span>
          <button class="btn small" data-action="soulmap-limit" data-npc-id="${escapeHtml(npcId)}">保存上限</button>
          <button class="btn small danger" data-action="soulmap-clear" data-npc-id="${escapeHtml(npcId)}">清空</button>
        </div>
        <div class="soulmap-list">${rows}</div>
        <div class="soulmap-editor">
          <label class="field-label"><span>信息/特征</span><input id="soulmapFieldInput" class="text-input" value="重要互动" placeholder="重要互动 / 长期状态 / 喜好 / 关系记忆"></label>
          <label class="field-label"><span>评分</span><input id="soulmapScoreInput" class="text-input" type="number" min="0" max="1" step="0.01" value="0.70"></label>
          <label class="field-label soulmap-editor-text"><span>画像内容</span><input id="soulmapTextInput" class="text-input" placeholder="只记录有趣、可延展、会影响对话的内容"></label>
          <button class="btn primary small" data-action="soulmap-add" data-npc-id="${escapeHtml(npcId)}">添加画像</button>
        </div>
      </div>
    `;
  }

  // ────────── 弗洛洛日记浏览 ──────────
  var _allDiaryDates = [];
  function loadDiaryDateList() {
    api('diary/dates').then(d => {
      _allDiaryDates = d?.dates || [];
      const el = $('#diaryDateList');
      if (!el) return;
      if (!_allDiaryDates.length) { el.innerHTML = '<div class="empty">暂无日记</div>'; return; }
      el.innerHTML = _allDiaryDates.map(dd => {
        const d = new Date(dd + 'T12:00:00');
        const label = `${d.getMonth()+1}/${d.getDate()}`;
        return `<div class="diary-date-chip has-diary" data-date="${dd}" title="${dd}">${label}</div>`;
      }).join('');
      $$('#diaryDateList .diary-date-chip').forEach(chip => {
        chip.addEventListener('click', () => loadDiaryContent(chip.dataset.date));
      });
      loadDiaryContent(_allDiaryDates[0]);
    });
  }

  function loadDiaryContent(date) {
    if (!date) return;
    api('diary/read', { query: { date } }).then(d => {
      const el = $('#diaryContent');
      if (!el) return;
      if ($('#diaryCurrentDate')) $('#diaryCurrentDate').textContent = date;
      $$('#diaryDateList .diary-date-chip').forEach(c => c.classList.toggle('active', c.dataset.date === date));
      if (!d?.content) { el.innerHTML = `<div class="empty">${date} 无日记</div>`; hd('btnDiaryEdit btnDiaryDelete'); return; }
      el.innerHTML = `<div class="note diary-body" id="diaryBody">${escapeHtml(d.content)}</div>`;
      show('btnDiaryEdit btnDiaryDelete');
    });
  }

  function findNeighborDiary(date, dir) {
    const idx = _allDiaryDates.indexOf(date);
    if (idx < 0) return null;
    const next = idx + dir;
    return (next >= 0 && next < _allDiaryDates.length) ? _allDiaryDates[next] : null;
  }

  function diaryGo(dir) {
    const cur = ($('#diaryCurrentDate')?.textContent || '').trim();
    const next = findNeighborDiary(cur, dir);
    if (next) loadDiaryContent(next);
  }

  // ────────── NPC 日记浏览 ──────────
  var _selectedNpcId = '';
  var _allNpcDiaryDates = [];
  function loadNpcDiaryNpcList() {
    api('world/npcs').then(d => {
      const npcs = d?.npcs || [];
      const important = npcs.filter(n => n.sub_type === 'important');
      const el = $('#npcDiaryNpcList');
      if (!el) return;
      if (!important.length) { el.innerHTML = '<div class="empty">无重要 NPC</div>'; return; }
      el.innerHTML = important.map(n => `<div class="diary-npc-chip" data-npc-id="${escapeHtml(n.id)}">
        ${escapeHtml(n.name || n.id)}
        <span class="npc-last-date">加载中…</span>
      </div>`).join('');
      // 拉取每个 NPC 最近日记日期
      important.forEach(n => {
        api('npc/diary_dates', { query: { npc_id: n.id } }).then(d2 => {
          const last = (d2?.dates || [])[0] || '暂无';
          const chip = $(`#npcDiaryNpcList [data-npc-id="${n.id}"] .npc-last-date`);
          if (chip) chip.textContent = `最近: ${last}`;
        });
      });
      $$('#npcDiaryNpcList .diary-npc-chip').forEach(chip => {
        chip.addEventListener('click', () => selectNpcDiary(chip.dataset.npcId));
      });
    });
  }

  function selectNpcDiary(npcId) {
    _selectedNpcId = npcId;
    $$('#npcDiaryNpcList .diary-npc-chip').forEach(c => c.classList.toggle('active', c.dataset.npcId === npcId));
    api('npc/diary_dates', { query: { npc_id: npcId } }).then(d => {
      _allNpcDiaryDates = d?.dates || [];
      const mini = $('#npcDiaryDateList');
      if (mini) {
        if (!_allNpcDiaryDates.length) { mini.innerHTML = '<span class="empty" style="font-size:11px">该 NPC 无日记</span>'; }
        else {
          mini.innerHTML = _allNpcDiaryDates.slice(0, 20).map(dd => {
            const dt = new Date(dd + 'T12:00:00');
            return `<span class="diary-date-chip" data-date="${dd}" title="${dd}">${dt.getMonth()+1}/${dt.getDate()}</span>`;
          }).join('');
          $$('#npcDiaryDateList .diary-date-chip').forEach(chip => {
            chip.addEventListener('click', () => loadNpcDiaryContent(npcId, chip.dataset.date));
          });
        }
      }
      if (_allNpcDiaryDates.length) loadNpcDiaryContent(npcId, _allNpcDiaryDates[0]);
      else { if ($('#npcDiaryContent')) $('#npcDiaryContent').innerHTML = '<div class="empty">该 NPC 暂无日记</div>'; }
    });
  }

  function loadNpcDiaryContent(npcId, date) {
    if (!npcId || !date) return;
    api('npc/diary_read', { query: { npc_id: npcId, date } }).then(d => {
      const el = $('#npcDiaryContent');
      if (!el) return;
      if ($('#npcDiaryCurrentDate')) $('#npcDiaryCurrentDate').textContent = date;
      $$('#npcDiaryDateList .diary-date-chip').forEach(c => c.classList.toggle('active', c.dataset.date === date));
      if (!d?.content) { el.innerHTML = `<div class="empty">${npcId} 在 ${date} 无日记</div>`; hd('btnNpcDiaryEdit btnNpcDiaryDelete'); return; }
      el.innerHTML = `<div class="note diary-body" id="npcDiaryBody">${escapeHtml(d.content)}</div>`;
      show('btnNpcDiaryEdit btnNpcDiaryDelete');
    });
  }

  function findNeighborNpcDiary(npcId, date, dir) {
    const idx = _allNpcDiaryDates.indexOf(date);
    if (idx < 0) return null;
    const next = idx + dir;
    return (next >= 0 && next < _allNpcDiaryDates.length) ? _allNpcDiaryDates[next] : null;
  }

  function npcDiaryGo(dir) {
    const cur = ($('#npcDiaryCurrentDate')?.textContent || '').trim();
    const next = findNeighborNpcDiary(_selectedNpcId, cur, dir);
    if (next) loadNpcDiaryContent(_selectedNpcId, next);
  }

  // 从 NPC 档案卡片调用的快捷入口
  function openNpcDiary(npcId) {
    _selectedNpcId = npcId;
    // scroll to diary section
    const el = $('#npcDiaryNpcList');
    if (el) {
      $$('#npcDiaryNpcList .diary-npc-chip').forEach(c => c.classList.toggle('active', c.dataset.npcId === npcId));
    }
    selectNpcDiary(npcId);
  }

  function initMonitor() {
    // ── 弗洛洛日记 ──
    $('#btnDiaryToday')?.addEventListener('click', () => { const d = todayStr(); loadDiaryContent(d); });
    $('#btnDiaryGenerateToday')?.addEventListener('click', () => {
      generateDiaryFromUi($('#btnDiaryGenerateToday'), $('#diaryGenerateStatus'));
    });
    $('#btnDiarySearch')?.addEventListener('click', () => {
      const q = prompt('搜索关键词：'); if (!q) return;
      api('diary/search', { query: { q } }).then(d => {
        const el = $('#diaryContent');
        if (!el) return;
        const items = d?.results || d?.entries || [];
        if (!items.length) { el.innerHTML = '<div class="empty">无结果</div>'; return; }
        el.innerHTML = items.slice(0, 10).map(e => `<div class="item" style="cursor:pointer" data-date="${escapeHtml(e.date||'')}">
          <div class="item-title">${escapeHtml(e.date || '')}</div>
          <div class="item-body" style="font-size:11.5px">${escapeHtml((e.content||'').slice(0, 200))}</div>
        </div>`).join('');
        $$('#diaryContent .item').forEach(it => it.addEventListener('click', () => loadDiaryContent(it.dataset.date)));
      });
    });
    $('#btnDiaryPrev')?.addEventListener('click', () => diaryGo(-1));
    $('#btnDiaryNext')?.addEventListener('click', () => diaryGo(1));
    loadDiaryDateList();

    // ── NPC 日记 ──
    $('#btnNpcDiaryToday')?.addEventListener('click', () => { if (_selectedNpcId) loadNpcDiaryContent(_selectedNpcId, todayStr()); });
    $('#btnNpcDiaryPrev')?.addEventListener('click', () => npcDiaryGo(-1));
    $('#btnNpcDiaryNext')?.addEventListener('click', () => npcDiaryGo(1));
    loadNpcDiaryNpcList();

    // ── 编辑 / 删除 ──
    $('#btnDiaryEdit')?.addEventListener('click', () => {
      const date = ($('#diaryCurrentDate')?.textContent || '').trim();
      const body = $('#diaryBody')?.textContent || '';
      if ($('#diaryEditText')) $('#diaryEditText').value = body;
      hd('diaryContent btnDiaryEdit btnDiaryDelete');
      show('diaryEditArea');
      $('#diaryEditText')?.focus();
    });
    $('#btnDiaryCancelEdit')?.addEventListener('click', () => {
      show('diaryContent btnDiaryEdit btnDiaryDelete');
      hd('diaryEditArea');
    });
    $('#btnDiarySave')?.addEventListener('click', () => {
      const date = ($('#diaryCurrentDate')?.textContent || '').trim();
      const content = $('#diaryEditText')?.value || '';
      if (!date) return;
      api('diary/save', { method:'POST', body:{date, content} }).then(r => {
        if (r.ok) { toast('已保存'); show('diaryContent btnDiaryEdit btnDiaryDelete'); hd('diaryEditArea'); loadDiaryContent(date); loadDiaryDateList(); }
        else toast(r.error || '保存失败', 'error');
      });
    });
    $('#btnDiaryDelete')?.addEventListener('click', () => {
      const date = ($('#diaryCurrentDate')?.textContent || '').trim();
      if (!date) { toast('请先选择一篇日记', 'error'); return; }
      openDiaryDeleteModal(date);
    });

    $('#btnNpcDiaryEdit')?.addEventListener('click', () => {
      const date = ($('#npcDiaryCurrentDate')?.textContent || '').trim();
      const body = $('#npcDiaryBody')?.textContent || '';
      if ($('#npcDiaryEditText')) $('#npcDiaryEditText').value = body;
      hd('npcDiaryContent btnNpcDiaryEdit btnNpcDiaryDelete');
      show('npcDiaryEditArea');
      $('#npcDiaryEditText')?.focus();
    });
    $('#btnNpcDiaryCancelEdit')?.addEventListener('click', () => {
      show('npcDiaryContent btnNpcDiaryEdit btnNpcDiaryDelete');
      hd('npcDiaryEditArea');
    });
    $('#btnNpcDiarySave')?.addEventListener('click', () => {
      const date = ($('#npcDiaryCurrentDate')?.textContent || '').trim();
      const content = $('#npcDiaryEditText')?.value || '';
      if (!_selectedNpcId || !date) return;
      api('npc/diary_save', { method:'POST', body:{npc_id:_selectedNpcId, date, content} }).then(r => {
        if (r.ok) { toast('已保存'); show('npcDiaryContent btnNpcDiaryEdit btnNpcDiaryDelete'); hd('npcDiaryEditArea'); loadNpcDiaryContent(_selectedNpcId, date); }
        else toast(r.error || '保存失败', 'error');
      });
    });
    $('#btnNpcDiaryDelete')?.addEventListener('click', () => {
      const date = ($('#npcDiaryCurrentDate')?.textContent || '').trim();
      if (!_selectedNpcId || !date || !confirm(`确定删除该 NPC 在 ${date} 的日记？`)) return;
      api('npc/diary_delete', { method:'POST', body:{npc_id:_selectedNpcId, date} }).then(r => {
        if (r.ok) { toast('已删除'); hd('btnNpcDiaryEdit btnNpcDiaryDelete'); selectNpcDiary(_selectedNpcId); }
        else toast(r.error || '删除失败', 'error');
      });
    });

    $('#btnReloadNpcs')?.addEventListener('click', renderMonitor);
    $('#npcSearchInput')?.addEventListener('input', (e) => {
      const q = e.target.value.trim().toLowerCase();
      $$('#importantNpcList .item, #normalNpcList .item').forEach(it => {
        it.style.display = it.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });
    $('#btnReloadSnapshots')?.addEventListener('click', () => renderDailySnapshots());
    $('#btnReloadHighlights')?.addEventListener('click', () => renderInterestingHighlights());
    $('#btnGenerateHighlights')?.addEventListener('click', () => {
      const btn = $('#btnGenerateHighlights');
      const date = btn?.dataset.date || $('#worldDate')?.value || todayStr();
      withLoading(btn, () => api('interesting_highlights/generate', { method: 'POST', body: { date } })).then(r => {
        if (!r) return;
        toast(r.ok ? `已生成 ${date} 高亮` : (r.error || '生成失败'), r.ok ? 'ok' : 'error');
        renderInterestingHighlights(date);
      });
    });
    $('#btnRagSearch')?.addEventListener('click', () => {
      const q = $('#ragQuery')?.value.trim() || '';
      api('world/rag', { query: { q, limit: 30 } }).then(renderRag);
    });
    $$('#opportunityTabs .seg').forEach(seg => {
      seg.addEventListener('click', () => {
        $$('#opportunityTabs .seg').forEach(x => x.classList.remove('active'));
        seg.classList.add('active');
        api('world/opportunities', { query: { status: seg.dataset.status } }).then(d => {
          const el = $('#worldOpportunities');
          if (!el) return;
          const items = d?.opportunities || d?.items || [];
          if (!items.length) { el.innerHTML = '<div class="empty">无</div>'; return; }
          el.innerHTML = items.map(o => `<div class="item">
            <div class="item-title">${escapeHtml(o.title || '')}</div>
            <div class="item-body">${escapeHtml(o.description || '')}</div>
          </div>`).join('');
        });
      });
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    _log('DOM ready, starting init...');
    try {
      initTopbar();
      initNavigation();
      initControl();
      initLibraryEditor();
      initSearch();
      initTools();
      initMonitor();
      initGlobals();
      _log('init done, calling renderMonitor');
      if ($('#headerStatus')) $('#headerStatus').textContent = '初始化完成, 正在加载...';
    } catch (e) {
      _log('INIT ERROR: ' + (e && e.message));
      console.error('[app] init error:', e);
      var st = $('#headerStatus');
      if (st) st.textContent = '初始化错误: ' + (e && e.message);
    }
    renderMonitor().then(function() { _log('renderMonitor done'); }).catch(function(e) { _log('renderMonitor ERR: ' + e.message); });
  });
})();
