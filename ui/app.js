const API = '/api';
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pill = s => `<span class="pill ${esc(s)}">${esc(s)}</span>`;
const inr = n => '₹' + Number(n || 0).toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
const today = () => new Date().toISOString().slice(0, 10);
const period = () => today().slice(0, 7);
let CUST = localStorage.getItem('cust') || 'CUST-1001';
let VIEW = 'customer';

async function api(method, path, body) {
  const r = await fetch(API + path, {method, headers: {'content-type': 'application/json'}, body: body ? JSON.stringify(body) : undefined});
  const t = await r.text(); let j; try { j = JSON.parse(t) } catch { j = t }
  if (!r.ok) { toast('Error: ' + (j.detail || t)); throw new Error(t) }
  return j;
}
const get = p => api('GET', p), post = (p, b) => api('POST', p, b || {});
function toast(m) { const t = $('#toast'); t.textContent = m; t.style.display = 'block'; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = 'none', 4500) }
async function act(fn, msg) { try { await fn(); if (msg) toast(msg) } catch (e) { console.error(e) } render() }

document.querySelectorAll('nav button').forEach(b => b.onclick = () => {
  document.querySelectorAll('nav button').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('main section').forEach(s => s.hidden = s.id !== b.dataset.v);
  VIEW = b.dataset.v; render();
});
function render() { ({customer: renderCustomer, ops: renderOps, agents: renderAgents, events: renderEvents})[VIEW]() }

/* ---------------- Customer portal ---------------- */
async function renderCustomer() {
  const [customers, plans, orders, products, bills, tickets, notes] = await Promise.all([
    get('/party/customer'), get('/catalog/productOffering'), get(`/ordering/productOrder?customerId=${CUST}`),
    get(`/fulfillment/product?customerId=${CUST}`), get(`/billing/customerBill?customerId=${CUST}`),
    get(`/trouble/troubleTicket?customerId=${CUST}`), get(`/interaction/notification?customerId=${CUST}`)]);
  const me = customers.find(c => c.id === CUST) || customers[0]; CUST = me.id;
  const usage = await Promise.all(products.filter(p => p.category !== 'addon').map(p => get(`/usage/usageSummary?productId=${p.id}&period=${period()}`)));
  $('#customer').innerHTML = `
  <div class="card row"><b>Signed in as</b>
    <select id="custSel">${customers.map(c => `<option value="${c.id}" ${c.id === CUST ? 'selected' : ''}>${esc(c.name)} (${c.id}, ${esc(c.address.pincode)})</option>`).join('')}</select>
    <span class="mute">Account ${me.billingAccountId} · credit score ${me.creditScore}</span>
    <span style="margin-left:auto" class="row"><input id="nName" placeholder="New customer name" size="16"><input id="nPin" placeholder="Pincode" size="7"><input id="nScore" placeholder="Credit score" size="9" value="720"><button class="b s" id="btnReg">Register</button></span>
  </div>
  <div class="card"><h3>Plans</h3><div class="plans">${plans.map(p => {
    const rc = p.productOfferingPrice.filter(x => x.priceType === 'recurring').reduce((a, x) => a + x.amount, 0);
    const otc = p.productOfferingPrice.filter(x => x.priceType === 'oneTime').reduce((a, x) => a + x.amount, 0);
    return `<div class="plan"><div class="mute">${esc(p.category)}</div><b>${esc(p.name)}</b>
      <div class="p">${rc ? inr(rc).replace('.00', '') + '<span class="mute">/month</span>' : inr(otc).replace('.00', '')}</div>
      <div class="mute">${esc(p.description)}</div><div class="mute">One-time: ${inr(otc)}${p.discount ? ' · ' + esc(p.discount.name) + ' ' + p.discount.value + '% x' + p.discount.months + 'm' : ''}</div>
      <button class="b" onclick="buy('${p.id}')">Buy</button></div>`}).join('')}</div>
    <label class="mute"><input type="checkbox" id="simFail"> demo: make the resource test fail (order fallout)</label></div>
  <div class="grid">
  <div class="card"><h3>My orders</h3>${orders.length ? orders.map(o => `
    <div style="margin-bottom:10px"><div class="row"><b>${o.id}</b> ${pill(o.state)} <span class="mute">${o.items.map(i => esc(i.name)).join(', ')}</span>
      ${o.state === 'pendingPayment' ? `<button class="b" onclick="payBill('${o.initialBillId}')">Pay initial invoice</button>` : ''}</div>
      ${o.fallout ? `<div class="mute" style="color:var(--warn)">${esc(o.fallout.step)}: ${esc(o.fallout.reason)}</div>` : ''}
      <details><summary class="mute">Order journey (${o.milestones.length + (o.fulfillmentSteps || []).length} steps)</summary><div class="tl">
      ${[...o.milestones, ...(o.fulfillmentSteps || [])].sort((a, b) => a.time.localeCompare(b.time)).map(m => `<div>${m.status === 'failed' ? '✗' : '✓'} ${esc(m.step)} <span class="lane">${esc(m.lane)}</span> <span class="mute">${esc(m.detail)}</span></div>`).join('')}
      </div></details></div>`).join('') : '<div class="mute">No orders yet - pick a plan above.</div>'}</div>
  <div class="card"><h3>My services</h3>${products.length ? `<table><tr><th>Product</th><th>Status</th><th>Details</th><th>Usage ${period()}</th></tr>
    ${products.map(p => { const u = usage.find(x => x.productId === p.id); return `<tr><td>${esc(p.name)}<div class="mute">${p.id}</div></td><td>${pill(p.status)}</td>
    <td class="mute">${Object.entries(p.characteristics).map(([k, v]) => `${k}: ${esc(v)}`).join('<br>')}</td>
    <td class="mute">${u ? Object.entries(u.totals).map(([k, v]) => `${k}: ${v.toFixed(1)}`).join('<br>') || '-' : '-'}</td></tr>`}).join('')}</table>` : '<div class="mute">No active services.</div>'}</div>
  </div>
  <div class="card"><h3>My bills</h3>${bills.length ? `<table><tr><th>Bill</th><th>Type</th><th>One-time</th><th>Recurring</th><th>Usage</th><th>Disc./Adj.</th><th>GST</th><th>Total</th><th>Due</th><th>State</th><th></th></tr>
    ${bills.map(b => `<tr><td><details><summary>${b.id}</summary><table>${b.billLines.map(l => `<tr><td>${esc(l.name)}</td><td>${l.chargeType}</td><td>${inr(l.amount)}</td></tr>`).join('')}</table></details></td>
      <td>${b.billType}${b.period ? ' ' + b.period : ''}</td><td>${inr(b.chargeSummary.oneTime)}</td><td>${inr(b.chargeSummary.recurring)}</td><td>${inr(b.chargeSummary.usage)}</td>
      <td>${inr(b.chargeSummary.discount + b.chargeSummary.adjustment)}</td><td>${inr(b.taxAmount)}</td><td><b>${inr(b.totalAmount)}</b><div class="mute">due ${inr(b.amountDue)}</div></td>
      <td>${b.paymentDueDate}</td><td>${pill(b.state)}</td>
      <td>${['sent', 'partiallyPaid'].includes(b.state) ? `<button class="b" onclick="payBill('${b.id}')">Pay</button>` : ''}
          ${b.billType === 'cycle' ? `<button class="b s" onclick="dispute('${b.id}')">Query</button>` : ''}</td></tr>`).join('')}</table>` : '<div class="mute">No bills yet.</div>'}</div>
  <div class="grid">
  <div class="card"><h3>Support</h3><div class="row">
    <select id="tProd">${products.map(p => `<option value="${p.id}">${esc(p.name)} (${p.id})</option>`).join('')}</select>
    <select id="tCat"><option value="noService">No service</option><option value="slowSpeed">Slow speed</option><option value="other">Other</option></select>
    <input id="tDesc" placeholder="Describe the problem" value="Internet not working since morning"><button class="b" id="btnTicket">Raise ticket</button></div>
    <h4>My tickets</h4>${tickets.length ? tickets.map(t => `<div style="margin-bottom:8px"><b>${t.id}</b> ${pill(t.state)} <span class="mute">${esc(t.category)} · ${esc(t.description)}</span>
      ${t.resolution ? `<div class="mute">✔ ${esc(t.resolution)}</div>` : ''}
      ${t.state === 'resolved' ? `<button class="b s" onclick="act(()=>post('/trouble/troubleTicket/${t.id}/close',{rating:5}),'Thanks for confirming')">Confirm fixed</button>` : ''}
      <details><summary class="mute">Workflow</summary><div class="tl">${t.workflow.map(w => `<div>${esc(w.step)} <span class="lane">${esc(w.lane)}</span> <span class="mute">${esc(w.detail)}</span></div>`).join('')}</div></details></div>`).join('') : '<div class="mute">No tickets.</div>'}</div>
  <div class="card"><h3>Inbox</h3>${notes.slice(0, 15).map(n => `<div style="margin-bottom:8px"><b>${esc(n.subject)}</b> <span class="pill">${n.channel}</span><div class="mute">${esc(n.message)}</div><div class="mute">${n.createdDate.replace('T', ' ').slice(0, 16)}</div></div>`).join('') || '<div class="mute">No messages.</div>'}</div>
  </div>`;
  $('#custSel').onchange = e => { CUST = e.target.value; localStorage.setItem('cust', CUST); render() };
  $('#btnReg').onclick = () => act(async () => { const c = await post('/party/customer', {name: $('#nName').value || 'New Customer', email: 'new@example.com', phone: '+91-9000000009', pincode: $('#nPin').value || '560034', creditScore: +$('#nScore').value || 700}); CUST = c.id; localStorage.setItem('cust', CUST) }, 'Customer registered');
  const btn = $('#btnTicket'); if (btn) btn.onclick = () => act(() => post('/trouble/troubleTicket', {customerId: CUST, productId: $('#tProd').value, category: $('#tCat').value, description: $('#tDesc').value}), 'Ticket raised');
}
window.buy = id => act(async () => { const o = await post('/ordering/productOrder', {customerId: CUST, items: [{productOfferingId: id}], simulateFailure: $('#simFail').checked ? 'resourceTest' : null}); toast(`Order ${o.id}: ${o.state}${o.fallout ? ' - ' + o.fallout.reason : ''}`) });
window.payBill = id => act(() => post('/payment/payment', {billId: id, method: 'UPI'}), 'Payment successful');
window.dispute = id => { const amt = prompt('Amount you dispute (INR, incl. GST)?', '200'); if (amt) act(() => post('/trouble/troubleTicket', {customerId: CUST, category: 'billing', billId: id, description: 'I dispute usage charges on my bill', disputedAmount: +amt}), 'Bill query raised') };

/* ---------------- Operations console ---------------- */
async function renderOps() {
  const [orders, bills, inq, cases, ledger, tickets, alarms, problems, changes, products, runs] = await Promise.all([
    get('/ordering/productOrder'), get('/billing/customerBill'), get('/billing/billInquiry'), get('/payment/collectionCase'), get('/payment/ledger'),
    get('/trouble/troubleTicket'), get('/trouble/alarm'), get('/trouble/problem'), get('/trouble/changeRequest'), get('/fulfillment/product'), get('/billing/billRun')]);
  const due = bills.filter(b => ['sent', 'partiallyPaid'].includes(b.state));
  const cash = ledger.filter(l => l.entryType === 'payment').reduce((a, l) => a + l.amount, 0);
  const bad = ledger.filter(l => l.entryType === 'badDebt').reduce((a, l) => a + l.amount, 0);
  $('#ops').innerHTML = `
  <div class="card kpis"><div><div class="mute">Orders</div><div class="kpi">${orders.length}</div><div class="mute">${orders.filter(o => o.state === 'held').length} held</div></div>
   <div><div class="mute">Active products</div><div class="kpi">${products.filter(p => p.status === 'active').length}</div></div>
   <div><div class="mute">Billed</div><div class="kpi">${inr(bills.reduce((a, b) => a + b.totalAmount, 0))}</div></div>
   <div><div class="mute">Cash collected</div><div class="kpi">${inr(cash)}</div></div>
   <div><div class="mute">Receivables</div><div class="kpi">${inr(due.reduce((a, b) => a + b.amountDue, 0))}</div></div>
   <div><div class="mute">Bad debt</div><div class="kpi" style="color:var(--bad)">${inr(bad)}</div></div>
   <div><div class="mute">Open tickets</div><div class="kpi">${tickets.filter(t => !['closed', 'resolved'].includes(t.state)).length}</div></div></div>
  <div class="card"><h3>Fulfillment · orders</h3><table><tr><th>Order</th><th>Customer</th><th>Items</th><th>State</th><th>Fallout</th><th></th></tr>
   ${orders.slice(0, 25).map(o => `<tr><td>${o.id}</td><td>${esc(o.customerName)}</td><td>${o.items.map(i => esc(i.name)).join(', ')}</td><td>${pill(o.state)}</td>
   <td class="mute">${o.fallout ? esc(o.fallout.step + ': ' + o.fallout.reason) : ''}</td>
   <td>${o.state === 'held' && o.serviceOrderId ? `<button class="b" onclick="act(()=>post('/ordering/productOrder/${o.id}/retry'),'Retried')">Fix &amp; retry</button>` : ''}</td></tr>`).join('')}</table></div>
  <div class="card"><h3>Billing · bill cycle</h3><div class="row">Period <input id="bPer" value="${period()}" size="8">
    Usage profile <select id="bProf"><option>normal</option><option>light</option><option>heavy</option></select>
    <button class="b s" id="btnUsage">Generate usage (all active)</button>
    <label class="mute"><input type="checkbox" id="bExc"> inject invoice exception</label>
    <button class="b" id="btnRun">Run bill cycle</button>
    <span class="mute">${runs[0] ? `last run ${runs[0].period}: ${runs[0].bills.length} bills, ${runs[0].exceptions.length} exceptions` : ''}</span></div>
   <h4>Bills</h4><table><tr><th>Bill</th><th>Customer</th><th>Type</th><th>Total</th><th>Due</th><th>Due date</th><th>State</th><th></th></tr>
   ${bills.slice(0, 30).map(b => `<tr><td>${b.id}</td><td>${b.customerId}</td><td>${b.billType} ${b.period || ''}</td><td>${inr(b.totalAmount)}</td><td>${inr(b.amountDue)}</td><td>${b.paymentDueDate}</td><td>${pill(b.state)}
    ${b.validationErrors && b.validationErrors.length ? `<div class="mute" style="color:var(--bad)">${esc(b.validationErrors.join('; '))}</div>` : ''}</td>
    <td>${b.state === 'onHold' ? `<button class="b" onclick="act(()=>post('/billing/customerBill/${b.id}/reissue'),'Reissued')">Reissue</button>` : ''}</td></tr>`).join('')}</table>
   <h4>Bill inquiries</h4><table><tr><th>Inquiry</th><th>Bill</th><th>Disputed</th><th>State</th><th>Resolution</th><th></th></tr>
   ${inq.map(q => `<tr><td>${q.id}</td><td>${q.billId}</td><td>${inr(q.disputedAmount)}</td><td>${pill(q.state)}</td><td class="mute">${esc(q.resolution || '')}</td>
   <td>${q.state === 'acknowledged' ? `<button class="b" onclick="act(()=>post('/billing/billInquiry/${q.id}/assess',{adjustmentAmount:${q.disputedAmount},reason:'ops review',actor:'ops-user'}))">Grant</button><button class="b s" onclick="act(()=>post('/billing/billInquiry/${q.id}/assess',{adjustmentAmount:0,reason:'charges correct',actor:'ops-user'}))">Reject</button>` : ''}
   ${q.state === 'pendingApproval' ? `<button class="b" onclick="act(()=>post('/billing/billInquiry/${q.id}/approve?approver=supervisor'),'Approved')">Approve (supervisor)</button>` : ''}</td></tr>`).join('') || '<tr><td colspan=6 class="mute">none</td></tr>'}</table></div>
  <div class="card"><h3>Payments &amp; collections (dunning → suspension → bad debt)</h3><div class="row">Business date <input id="cDate" type="date" value="${today()}">
    <button class="b s" id="btnPrev">Preview</button><button class="b" id="btnColl">Run collections</button><span class="mute">policy: 1-14 days reminder · 15-44 suspend · 45+ write-off</span></div>
    <div id="collOut"></div>
    <h4>Collection cases</h4><table><tr><th>Case</th><th>Bill</th><th>Customer</th><th>Level</th><th>State</th><th>History</th></tr>
    ${cases.map(c => `<tr><td>${c.id}</td><td>${c.billId}</td><td>${c.customerId}</td><td>${c.dunningLevel}</td><td>${pill(c.state)} ${c.outcome || ''}</td><td class="mute">${c.history.map(h => h.date + ' ' + h.action).join('<br>')}</td></tr>`).join('') || '<tr><td colspan=6 class="mute">none</td></tr>'}</table></div>
  <div class="card"><h3>Assurance · trouble to resolve</h3><div class="row">Inject network fault on
    <select id="aProd">${products.filter(p => p.status === 'active').map(p => `<option value="${p.id}">${p.id} ${esc(p.name)} (${p.customerId})</option>`).join('')}</select>
    <button class="b s" id="btnAlarm">Raise alarm</button><span class="mute">${alarms.filter(a => a.state === 'raised').length} active alarms</span></div>
   <h4>Tickets</h4><table><tr><th>Ticket</th><th>Customer</th><th>Type</th><th>State</th><th>Diagnosis / resolution</th><th></th></tr>
   ${tickets.slice(0, 25).map(t => `<tr><td>${t.id}</td><td>${t.customerId}</td><td>${t.category}<div class="mute">${t.ticketType}</div></td><td>${pill(t.state)}</td>
   <td class="mute">${t.diagnosis ? esc(t.diagnosis.rootCause.type + ': ' + t.diagnosis.rootCause.summary) : ''}${t.resolution ? '<br>✔ ' + esc(t.resolution) : ''}</td>
   <td>${['acknowledged', 'inProgress'].includes(t.state) && t.category !== 'billing' ? `<button class="b s" onclick="act(()=>post('/trouble/troubleTicket/${t.id}/diagnose'))">Diagnose</button><button class="b" onclick="act(()=>post('/trouble/troubleTicket/${t.id}/resolve'))">Resolve</button>` : ''}
   ${t.state === 'resolved' ? `<button class="b s" onclick="act(()=>post('/trouble/troubleTicket/${t.id}/close',{}))">Close</button>` : ''}</td></tr>`).join('')}</table>
   <h4>Problem to solution (P2S) · change requests need a human</h4><table><tr><th>Change</th><th>Problem</th><th>Description</th><th>Risk / window</th><th>State</th><th></th></tr>
   ${changes.map(c => { const p = problems.find(x => x.id === c.problemId) || {}; return `<tr><td>${c.id}</td><td>${p.id || ''}<div class="mute">${esc(p.rootCause || '')} (${p.occurrences || 0}x)</div></td><td>${esc(c.description)}</td><td class="mute">${c.risk} · ${esc(c.window)}<br>rollback: ${esc(c.rollbackPlan)}</td><td>${pill(c.state)}</td>
   <td>${c.state === 'pendingApproval' ? `<button class="b" onclick="act(()=>post('/trouble/changeRequest/${c.id}/decision',{approver:'change-manager',approve:true}),'Change approved and implemented')">Approve</button><button class="b s" onclick="act(()=>post('/trouble/changeRequest/${c.id}/decision',{approver:'change-manager',approve:false}))">Reject</button>` : ''}</td></tr>`}).join('') || '<tr><td colspan=6 class="mute">none yet - fix the same resource twice to trigger one</td></tr>'}</table></div>`;
  $('#btnUsage').onclick = () => act(async () => { for (const p of products.filter(p => p.status === 'active' && p.category !== 'addon')) await post('/usage/usage/simulate', {productId: p.id, period: $('#bPer').value, profile: $('#bProf').value}) }, 'Usage generated');
  $('#btnRun').onclick = () => act(async () => { const r = await post('/billing/billRun', {period: $('#bPer').value, simulateException: $('#bExc').checked}); toast(`Bill run: ${r.bills.length} bills, ${r.exceptions.length} exceptions, ${r.skipped.length} skipped`) });
  const coll = dry => async () => { const r = await post('/payment/collections/run', {asOf: $('#cDate').value, dryRun: dry}); const out = `<table>${r.actions.map(a => `<tr><td>${a.billId}</td><td>${a.customerId}</td><td>${a.daysOverdue} days</td><td>${inr(a.amountDue)}</td><td>${esc(a.action)}</td></tr>`).join('') || '<tr><td class="mute">No overdue bills</td></tr>'}</table>`; if (dry) $('#collOut').innerHTML = out; else { await render(); $('#collOut').innerHTML = out } };
  $('#btnPrev').onclick = coll(true); $('#btnColl').onclick = coll(false);
  const ba = $('#btnAlarm'); if (ba) ba.onclick = () => act(() => post('/trouble/alarm/simulate', {productId: $('#aProd').value}), 'Alarm raised - service is down');
}

/* ---------------- Agents ---------------- */
const AG = {fulfillment: 'Order-to-Activate: finds held orders, retries technical fallouts, flags business fallouts.',
  assurance: 'Trouble-to-Resolve: diagnoses and fixes open tickets, closes them, lists P2S changes awaiting approval.',
  billing: 'Bill-to-Cash: reissues invalid invoices, handles bill disputes, runs collections, reports revenue at risk.'};
function renderAgents() {
  if ($('#agents').dataset.done) return; $('#agents').dataset.done = 1;
  $('#agents').innerHTML = `<div class="card"><h3>Domain agents over MCP</h3><div class="mute">Each agent is an MCP client of <code>mcp_server/server.py</code> and sees only its allow-listed tools.
   Mode <b>claude</b> lets Claude plan the tool calls (needs <code>ant auth login</code> or ANTHROPIC_API_KEY on the server); <b>rules</b> runs a deterministic playbook offline; <b>auto</b> picks.</div>
   <div class="row" style="margin-top:8px">Mode <select id="agMode"><option>auto</option><option>claude</option><option>rules</option></select></div></div>
   <div class="grid">${Object.entries(AG).map(([k, d]) => `<div class="card"><h3>${k[0].toUpperCase() + k.slice(1)} agent</h3><div class="mute">${d}</div>
   <button class="b" onclick="runAgent('${k}', this)">Run</button><pre id="ag-${k}">idle</pre></div>`).join('')}</div>`;
}
window.runAgent = async (k, btn) => { btn.disabled = true; $('#ag-' + k).textContent = 'running...';
  try { const r = await post('/agents/run', {agent: k, mode: $('#agMode').value}); $('#ag-' + k).textContent = r.log } finally { btn.disabled = false } };

/* ---------------- Events ---------------- */
async function renderEvents() {
  const [h, ev] = await Promise.all([get('/health'), get('/interaction/events?limit=150')]);
  $('#events').innerHTML = `<div class="card"><h3>Microservices</h3><div class="row">${Object.entries(h).map(([k, v]) => `<span>${k} ${pill(v === 'up' ? 'active' : 'failed')}</span>`).join(' ')}</div>
   <div class="mute">Swagger for each service: http://localhost:81xx/docs</div></div>
   <div class="card"><h3>Event hub (latest 150)</h3><table><tr><th>Time</th><th>Event</th><th>Source</th><th>Payload</th></tr>
   ${ev.map(e => `<tr><td class="mute">${e.createdDate.slice(11, 19)}</td><td>${e.eventType}</td><td>${e.source}</td><td class="mute">${esc(JSON.stringify(e.event))}</td></tr>`).join('')}</table></div>`;
}
const h = location.hash.slice(1); const nb = document.querySelector(`nav button[data-v="${h}"]`); nb ? nb.click() : render();
