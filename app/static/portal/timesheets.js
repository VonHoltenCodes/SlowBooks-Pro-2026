/* Employee portal: use DOM text nodes, never interpolate employee/customer input. */
(() => {
    const $ = id => document.getElementById(id);
    const week = $('ts-week'), grid = $('ts-grid'), body = grid.tBodies[0], foot = grid.tFoot;
    const buttons = ['ts-add', 'ts-save', 'ts-submit'].map($);
    let state, busy = false, dirty = false;
    const shift = (value, n) => {
        const day = new Date(value + 'T12:00:00Z');
        day.setUTCDate(day.getUTCDate() + n);
        return day.toISOString().slice(0, 10);
    };
    const message = s => { $('ts-message').textContent = s; };
    const control = (tag, properties) => Object.assign(document.createElement(tag), properties);
    function cell(tr, child) {
        const td = tr.insertCell();
        const offset = tr.parentElement === foot && td.cellIndex > 0 ? 4 : 0;
        td.dataset.label = grid.tHead.rows[0].cells[td.cellIndex + offset].textContent;
        if (typeof child === 'string') td.textContent = child;
        else td.append(child);
        return td;
    }
    function select(options, value, blank, label, archivedName) {
        const el = control('select', {disabled: !state.editable});
        el.setAttribute('aria-label', label);
        if (blank !== null) el.add(new Option(blank, ''));
        for (const item of options) el.add(new Option(item.name, String(item.id)));
        if (value != null && !options.some(o => o.id === value)) el.add(new Option(archivedName ? `${archivedName} (archived)` : `Archived (${value})`, String(value)));
        el.value = value == null ? '' : String(value);
        return el;
    }
    function add(row = {}) {
        const tr = body.insertRow();
        const customer = select(state.customers, row.customer_id, 'Internal', 'Customer', row.customer_name);
        const job = select(state.jobs.filter(j => j.customer_id === row.customer_id), row.job_id, 'No job', 'Job', row.job_name);
        const work = select(state.work_types, row.work_type_id, 'Choose work type', 'Work type', row.work_type_name);
        const billable = control('input', {type: 'checkbox', checked: !!row.billable, disabled: !state.editable || !customer.value});
        billable.setAttribute('aria-label', 'Billable');
        const notes = control('input', {value: row.notes || '', maxLength: 2000, disabled: !state.editable});
        notes.setAttribute('aria-label', 'Description');
        customer.addEventListener('change', () => {
            job.replaceChildren(new Option('No job', ''));
            for (const j of state.jobs.filter(j => j.customer_id === Number(customer.value))) job.add(new Option(j.name, String(j.id)));
            billable.disabled = !customer.value;
            if (!customer.value) billable.checked = false;
        });
        [customer, job, work, billable, notes].forEach(el => cell(tr, el));
        const hours = Array.from({length: 7}, (_, i) => {
            const el = control('input', {type: 'number', min: '0', max: '24', step: '0.01', value: row.hours?.[i] || '', disabled: !state.editable});
            el.setAttribute('aria-label', `Hours ${shift(state.week, i)}`); cell(tr, el); return el;
        });
        const sum = cell(tr, '0.00');
        const remove = control('button', {type: 'button', className: 'btn btn-small', textContent: 'Remove', disabled: !state.editable});
        remove.onclick = () => { tr.remove(); dirty = true; totals(); };
        cell(tr, remove);
        tr.readRow = () => ({customer_id: Number(customer.value) || null, job_id: Number(job.value) || null, work_type_id: Number(work.value) || null, billable: billable.checked, notes: notes.value, hours: hours.map(h => h.value || '0')});
        tr.renderTotal = () => { sum.textContent = hours.reduce((n, h) => n + Number(h.value || 0), 0).toFixed(2); };
        tr.addEventListener('input', () => { dirty = true; totals(); });
        tr.addEventListener('change', () => { dirty = true; totals(); });
    }
    function totals() {
        const values = Array(7).fill(0);
        for (const e of state.entries) if (!e.portal_entered && !e.historical && e.status !== 'rejected') values[Math.round((Date.parse(e.date) - Date.parse(state.week)) / 86400000)] += Number(e.hours);
        for (const tr of body.rows) { tr.renderTotal(); tr.readRow().hours.forEach((h, i) => values[i] += Number(h)); }
        foot.replaceChildren(); const tr = foot.insertRow(); const total = cell(tr, 'Daily totals (including other native time)'); total.colSpan = 5;
        values.forEach(v => cell(tr, v.toFixed(2))); cell(tr, values.reduce((n, v) => n + v, 0).toFixed(2)); cell(tr, '');
    }
    function setBusy(value) {
        busy = value;
        grid.inert = value;
        week.disabled = value;
        $('ts-prev').disabled = $('ts-next').disabled = value;
        buttons.forEach(b => b.disabled = value || !state?.editable);
    }
    async function load(value) {
        if (busy) return;
        setBusy(true);
        try {
            const response = await fetch('/portal/timesheets/data?week=' + encodeURIComponent(value), {cache: 'no-store'});
            const data = await response.json(); if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Unable to load week');
            render(data);
        } catch (e) {
            week.value = state?.week || week.defaultValue;
            message(e.message);
        } finally {
            setBusy(false);
        }
    }
    function render(data) {
        dirty = false;
        state = data; week.value = data.week; body.replaceChildren(); $('ts-history').replaceChildren();
        const grouped = new Map();
        for (const e of data.entries) {
            if (e.portal_entered) {
                const key = JSON.stringify([e.customer_id, e.job_id, e.work_type_id, e.billable, e.notes]);
                if (!grouped.has(key)) grouped.set(key, {...e, hours: Array(7).fill('')});
                grouped.get(key).hours[Math.round((Date.parse(e.date) - Date.parse(data.week)) / 86400000)] = e.hours;
            }
            if (!e.portal_entered || e.return_reason) $('ts-history').append(control('li', {textContent: `${e.date} · ${e.customer_name || 'Internal'} · ${e.work_type_name || ''} · ${e.hours} h · ${e.status}${e.historical ? ' (imported history)' : ''}${e.return_reason ? ': ' + e.return_reason : ''}`}));
        }
        grouped.forEach(add); if (!grouped.size && data.editable) add(); totals();
        const statuses = [...new Set(data.entries.filter(e => e.portal_entered).map(e => e.status))];
        message((statuses.length ? statuses.join(', ') : 'New week') + (data.editable ? '' : ' — read only'));
    }
    function navigate(value) { if (dirty && !window.confirm('Discard unsaved changes?')) { week.value = state.week; return; } load(value); }
    async function save(submit) {
        if (busy || !state?.editable) return;
        const rows = Array.from(body.rows, tr => tr.readRow()).filter(row => row.hours.some(h => Number(h) !== 0));
        if (rows.some(r => r.work_type_id == null)) { message('Choose a work type for every row with hours.'); return; }
        if (Array.from(body.querySelectorAll('input')).some(el => !el.checkValidity())) { message('Enter valid hours, from 0 to 24 with at most two decimals.'); return; }
        setBusy(true);
        try {
            const response = await fetch('/portal/timesheets/data', {method: 'POST', headers: {'Content-Type':'application/json', 'X-Timesheet-Request':'1'}, body: JSON.stringify({week: state.week, version: state.version, rows, submit})});
            const data = await response.json(); if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Check the hours and selections.');
            render({...state, ...data});
            message(submit ? 'Week submitted for review.' : 'Draft saved.');
        } catch (e) { message(e.message); } finally { setBusy(false); }
    }
    $('ts-prev').onclick = () => navigate(shift(state?.week || week.value, -7));
    $('ts-next').onclick = () => navigate(shift(state?.week || week.value, 7));
    week.onchange = () => {
        if (!week.value) { week.value = state?.week || week.defaultValue; return; }
        const d = new Date(week.value + 'T12:00:00Z'); if (!Number.isNaN(d.valueOf())) navigate(shift(week.value, -((d.getUTCDay()+6)%7)));
    };
    $('ts-add').onclick = () => { add(); dirty = true; totals(); };
    $('ts-save').onclick = () => save(false);
    $('ts-submit').onclick = () => save(true);
    window.addEventListener('beforeunload', e => {if (dirty) {e.preventDefault(); e.returnValue = '';}});
    load(week.value);
})();
