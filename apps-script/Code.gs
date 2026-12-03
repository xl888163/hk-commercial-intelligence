/** @OnlyCurrentDoc */
/**
 * HK Commercial Intelligence - shared priority / PIC / status / comments store.
 *
 * Paste this whole file into Extensions > Apps Script of the team Google Sheet,
 * set PASSCODE below, then Deploy > Manage deployments > Edit > Version: New version > Deploy.
 * Run testEmail() once from the editor to allow assignment emails.
 *
 * Team tab: put each salesperson's email next to their name. Those addresses stay
 * in this sheet; they are never sent to the website.
 */
const PASSCODE = 'CHANGE-ME';   // <-- set your team passcode here

const PICS = ['Magnum', 'Hin', 'Alan', 'Joyce', 'Ken', 'Peter', 'Jonathan'];
const LEVELS = ['HIGH', 'MEDIUM', 'LOW'];
const NOTIFY_KINDS = ['event', 'property'];   // item types that can send an assignment email (the page asks first)
const DASHBOARD_URL = 'https://xl888163.github.io/hk-commercial-intelligence/';
// New columns are only ever added at the end, so existing sheets keep working.
const TRACKER_HEAD = ['id', 'pic', 'status', 'title', 'kind', 'url', 'itemDate', 'createdAt', 'updatedAt', 'updatedBy', 'priority', 'systemLevel', 'features', 'plan', 'party'];
const LOG_HEAD = ['at', 'itemId', 'title', 'kind', 'field', 'from', 'to', 'by'];
const COMMENT_HEAD = ['at', 'itemId', 'title', 'kind', 'by', 'text', 'cid', 'editedAt', 'editedBy', 'deleted'];
const SOURCES_HEAD = ['id', 'url', 'domain', 'note', 'addedBy', 'addedAt', 'removed'];
const FIELD_MAX = { pic: 120, status: 40, priority: 10, plan: 4000, party: 150 };
const TEAM_HEAD = ['Name', 'Email'];

function doGet() {
  return out_({ ok: true, service: 'hk-commercial-intelligence' });
}

function doPost(e) {
  let req;
  try { req = JSON.parse(e.postData.contents); } catch (err) { return out_({ ok: false, error: 'bad_request' }); }
  if (!req || PASSCODE === 'CHANGE-ME' || req.passcode !== PASSCODE) return out_({ ok: false, error: 'bad_passcode' });
  if (req.action === 'read') return state_({});

  if (req.action === 'source_add') {
    const url = String(req.url || '').trim();
    if (!/^https?:\/\/[^\s"<>]{4,490}$/.test(url)) return out_({ ok: false, error: 'bad_url' });
    const domain = url.replace(/^https?:\/\//, '').split('/')[0].replace(/^www\./, '').toLowerCase();
    sheet_('Sources', SOURCES_HEAD).appendRow([Utilities.getUuid().slice(0, 12), clean_(url, 500), clean_(domain, 200),
      clean_(req.note, 200), clean_(req.by, 60), new Date().toISOString(), '']);
    return state_({});
  }
  if (req.action === 'source_remove') {
    const sh = sheet_('Sources', SOURCES_HEAD), data = sh.getDataRange().getValues();
    for (let i = 1; i < data.length; i++) if (String(data[i][0]) === String(req.sid)) sh.getRange(i + 1, 7).setValue('removed by ' + clean_(req.by, 60));
    return state_({});
  }
  if (req.action === 'comment_edit' || req.action === 'comment_delete') {
    const sh = sheet_('Comments', COMMENT_HEAD), data = sh.getDataRange().getValues();
    const cidCol = COMMENT_HEAD.indexOf('cid');
    for (let i = 1; i < data.length; i++) {
      if (String(data[i][cidCol]) !== String(req.cid)) continue;
      const now = new Date().toISOString();
      if (req.action === 'comment_edit') {
        const text = String(req.text || '').trim();
        if (!text || text.length > 2000) return out_({ ok: false, error: 'bad_value' });
        sh.getRange(i + 1, COMMENT_HEAD.indexOf('text') + 1).setValue(clean_(text, 2000));
        sh.getRange(i + 1, COMMENT_HEAD.indexOf('editedAt') + 1, 1, 2).setValues([[now, clean_(req.by, 60)]]);
      } else {
        sh.getRange(i + 1, COMMENT_HEAD.indexOf('deleted') + 1).setValue('deleted by ' + clean_(req.by, 60));
      }
      sheet_('Log', LOG_HEAD).appendRow([now, String(data[i][1]), String(data[i][2]), String(data[i][3]),
        req.action === 'comment_edit' ? 'comment edited' : 'comment deleted', clean_(String(data[i][5]).slice(0, 120), 120),
        req.action === 'comment_edit' ? clean_(String(req.text).slice(0, 120), 120) : '', clean_(req.by, 60)]);
      return state_({});
    }
    return out_({ ok: false, error: 'not_found' });
  }
  if (!/^[A-Za-z0-9_-]{6,40}$/.test(String(req.id || ''))) return out_({ ok: false, error: 'bad_id' });

  if (req.action === 'comment') {
    const text = String(req.text || '').trim();
    if (!text || text.length > 2000) return out_({ ok: false, error: 'bad_value' });
    const now = new Date().toISOString();
    sheet_('Comments', COMMENT_HEAD).appendRow([now, req.id, clean_(req.title, 300), clean_(req.kind, 20), clean_(req.by, 60), clean_(text, 2000), Utilities.getUuid().slice(0, 12), '', '', '']);
    sheet_('Log', LOG_HEAD).appendRow([now, req.id, clean_(req.title, 300), clean_(req.kind, 20), 'comment', '', clean_(text.slice(0, 120), 120), clean_(req.by, 60)]);
    return state_({});
  }

  if (req.action === 'set') {
    const field = req.field, value = String(req.value || '');
    if (!FIELD_MAX[field]) return out_({ ok: false, error: 'bad_field' });
    if (value.length > FIELD_MAX[field]) return out_({ ok: false, error: 'bad_value' });
    if (value && field === 'priority' && LEVELS.indexOf(value) < 0) return out_({ ok: false, error: 'bad_value' });
    if (value && field === 'pic' && value.split(/\s*,\s*/).some(function (p) { return PICS.indexOf(p) < 0; })) return out_({ ok: false, error: 'bad_value' });
    if (value && field === 'status' && !/^[A-Za-z][A-Za-z /&\-]{1,39}$/.test(value)) return out_({ ok: false, error: 'bad_value' });

    let prev = {}, rec = {};
    const lock = LockService.getScriptLock();
    lock.waitLock(20000);
    try {
      const sh = sheet_('Tracker', TRACKER_HEAD);
      const data = sh.getDataRange().getValues();
      let row = -1;
      for (let i = 1; i < data.length; i++) if (String(data[i][0]) === req.id) { row = i; break; }
      const now = new Date().toISOString();
      prev = row > 0 ? rowObj_(TRACKER_HEAD, data[row]) : {};
      rec = {
        id: req.id,
        pic: prev.pic || '', status: prev.status || '', priority: prev.priority || '', plan: prev.plan || '', party: prev.party || '',
        systemLevel: field === 'priority' ? clean_(req.systemLevel, 10) : (prev.systemLevel || ''),
        features: field === 'priority' ? clean_(req.features, 2000) : (prev.features || ''),
        title: clean_(req.title || prev.title, 300), kind: clean_(req.kind || prev.kind, 20),
        url: clean_(req.url || prev.url, 1000), itemDate: clean_(req.itemDate || prev.itemDate, 20),
        createdAt: prev.createdAt || now, updatedAt: now, updatedBy: clean_(req.by, 60),
      };
      rec[field] = (field === 'plan' || field === 'party') ? clean_(value, FIELD_MAX[field]) : value;
      const vals = TRACKER_HEAD.map(function (k) { return rec[k]; });
      if (row > 0) sh.getRange(row + 1, 1, 1, vals.length).setValues([vals]);
      else sh.appendRow(vals);
      sheet_('Log', LOG_HEAD).appendRow([now, req.id, rec.title, rec.kind, field, clean_(String(prev[field] || '').slice(0, 200), 200), clean_(value.slice(0, 200), 200), rec.updatedBy]);
    } finally {
      lock.releaseLock();
    }
    let email = null;
    if (field === 'pic' && value && req.send_email === true && NOTIFY_KINDS.indexOf(rec.kind) >= 0) {
      email = notify_(value.split(/\s*,\s*/), rec, req.notify || {}, req.by);
    }
    return state_({ email: email });
  }
  return out_({ ok: false, error: 'bad_action' });
}

// ---------- email on assignment ----------
function notify_(pics, rec, n, by) {
  const to = [], missing = [];
  pics.forEach(function (p) { const e = teamEmail_(p); if (e) to.push(e); else missing.push(p); });
  const named = pics.filter(function (p) { return missing.indexOf(p) < 0; });
  if (!to.length) return { sent: [], missing: missing };
  const esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  const safeUrl = function (u) { return /^https:\/\//.test(String(u || '')) ? esc(u) : ''; };
  const row = function (k, v) { return v ? '<tr><td style="padding:4px 12px 4px 0;color:#555"><b>' + k + '</b></td><td style="padding:4px 0">' + esc(v) + '</td></tr>' : ''; };
  const button = function (href, label, color) {
    return href ? '<a href="' + href + '" style="display:inline-block;margin:4px 8px 4px 0;padding:10px 16px;background:' + color +
      ';color:#fff;text-decoration:none;border-radius:6px;font-weight:bold">' + label + '</a>' : '';
  };
  const steps = (n.actions || []).slice(0, 8).map(function (a) { return '<li style="margin-bottom:4px">' + esc(a) + '</li>'; }).join('');
  const isEvent = rec.kind === 'event';
  const heading = isEvent ? 'assigned you to an industry event' : 'assigned you to an office move-in lead';
  const facts = isEvent
    ? row('Event', rec.title) + row('Date', n.when) + row('Venue', n.venue) + row('Access', n.access) + row('Organiser', n.organiser) + row('PICs', pics.join(', '))
    : row('Company', n.company) + row('Move', n.move) + row('Building / area', n.place) + row('Size', n.size) + row('Headline', n.headline) + row('PIC', pics.join(', '));
  const html =
    '<div style="font-family:Arial,sans-serif;font-size:14px;color:#222;max-width:640px">' +
    '<p>Hi ' + esc(named.join(', ')) + ',</p>' +
    '<p>' + esc(by || 'A teammate') + ' ' + heading + ' on HK Commercial Intelligence.</p>' +
    '<table style="border-collapse:collapse">' + facts + '</table>' +
    (steps ? '<p style="margin-top:16px"><b>Action plan</b></p><ol>' + steps + '</ol>' : '') +
    '<p style="margin-top:16px">' +
    button(isEvent ? safeUrl(n.calendar_url) : '', 'Add to my Office 365 calendar', '#0f6cbd') +
    button(safeUrl(rec.url), isEvent ? 'Event listing' : 'Read the source', '#444') +
    button(DASHBOARD_URL, 'Open the dashboard', '#444') + '</p>' +
    '<p style="color:#777;font-size:12px">Update the status and add comments on the dashboard so the team can follow progress.</p></div>';
  const subject = 'Assigned: ' + (isEvent ? rec.title + (n.when ? ' (' + n.when + ')' : '') : (n.company ? n.company + ' - office move-in' : rec.title));
  try {
    MailApp.sendEmail({ to: to.join(','), subject: subject.slice(0, 240), htmlBody: html, name: 'HK Commercial Intelligence' });
    return { sent: named, missing: missing };
  } catch (err) {
    return { sent: [], missing: missing, failed: named };
  }
}

function teamEmail_(name) {
  const data = sheet_('Team', TEAM_HEAD).getDataRange().getValues();
  if (data.length < 2) PICS.forEach(function (p) { sheet_('Team', TEAM_HEAD).appendRow([p, '']); });
  for (let i = 1; i < data.length; i++) {
    if (String(data[i][0]).trim().toLowerCase() === name.toLowerCase()) {
      const e = String(data[i][1]).trim();
      return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e) ? e : '';
    }
  }
  return '';
}

// Run once from the editor (select testEmail, click Run) to allow sending email; it sends a test to you.
function testEmail() {
  const team = sheet_('Team', TEAM_HEAD);
  if (team.getLastRow() < 2) PICS.forEach(function (p) { team.appendRow([p, '']); });
  const me = Session.getEffectiveUser().getEmail();
  MailApp.sendEmail(me, 'HK Commercial Intelligence: assignment emails are on', 'This confirms the dashboard can send assignment emails. Fill in the Team tab with each salesperson\'s email.');
}

// ---------- reads ----------
function state_(extra) {
  return out_(Object.assign({ ok: true, tracker: readTracker_(), log: readLog_(300), comments: readComments_(1500), team: teamNames_(), sources: readSources_() }, extra));
}

function readSources_() {
  const data = sheet_('Sources', SOURCES_HEAD).getDataRange().getValues();
  const out = [];
  for (let i = 1; i < data.length; i++) { const o = rowObj_(SOURCES_HEAD, data[i]); if (o.url && !o.removed) out.push(o); }
  return out;
}

function teamNames_() {
  // only which names have an email set (never the addresses themselves)
  const data = sheet_('Team', TEAM_HEAD).getDataRange().getValues();
  const out = {};
  for (let i = 1; i < data.length; i++) out[String(data[i][0]).trim()] = /@/.test(String(data[i][1]));
  return out;
}

function readTracker_() {
  const data = sheet_('Tracker', TRACKER_HEAD).getDataRange().getValues();
  const out = {};
  for (let i = 1; i < data.length; i++) {
    const o = rowObj_(TRACKER_HEAD, data[i]);
    if (o.id) out[o.id] = o;
  }
  return out;
}

function readLog_(n) {
  const sh = sheet_('Log', LOG_HEAD);
  const last = sh.getLastRow();
  if (last < 2) return [];
  const start = Math.max(2, last - n + 1);
  const rows = sh.getRange(start, 1, last - start + 1, LOG_HEAD.length).getValues();
  return rows.map(function (r) { return rowObj_(LOG_HEAD, r); }).reverse();
}

function readComments_(n) {
  const sh = sheet_('Comments', COMMENT_HEAD);
  const last = sh.getLastRow();
  if (last < 2) return {};
  const start = Math.max(2, last - n + 1);
  const rng = sh.getRange(start, 1, last - start + 1, COMMENT_HEAD.length), rows = rng.getValues();
  const cidCol = COMMENT_HEAD.indexOf('cid');
  let changed = false;
  rows.forEach(function (r) { if (!r[cidCol]) { r[cidCol] = Utilities.getUuid().slice(0, 12); changed = true; } });   // give older comments an id
  if (changed) rng.setValues(rows);
  const out = {};
  rows.slice().reverse().forEach(function (r) {
    const o = rowObj_(COMMENT_HEAD, r);
    if (o.deleted) return;
    (out[o.itemId] = out[o.itemId] || []).push({ cid: o.cid, at: o.at, by: o.by, text: o.text, editedAt: o.editedAt, editedBy: o.editedBy });
  });
  return out;
}

// ---------- helpers ----------
function sheet_(name, head) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(head);
    sh.setFrozenRows(1);
    return sh;
  }
  const have = sh.getLastColumn();
  if (have < head.length) sh.getRange(1, have + 1, 1, head.length - have).setValues([head.slice(have)]);
  return sh;
}

function rowObj_(head, row) {
  const o = {};
  head.forEach(function (k, i) { o[k] = row[i] instanceof Date ? row[i].toISOString() : String(row[i] == null ? '' : row[i]); });
  return o;
}

// Stops text from being treated as a spreadsheet formula.
function clean_(v, max) {
  let s = String(v == null ? '' : v).slice(0, max);
  if (/^[=+\-@]/.test(s)) s = "'" + s;
  return s;
}

function out_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
