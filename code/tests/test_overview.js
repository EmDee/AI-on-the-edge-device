// Run with node --test code/tests/test_overview.js. Exercise the actual embedded UI.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const test = require('node:test');
const script = fs.readFileSync(path.join(__dirname, '../../sd-card/html/overview.html'), 'utf8')
    .split('<script>')[1].split('</script>')[0];

function meter() {
    const node = () => ({
        children: [], textContent: '', checked: false,
        append(child) { this.children.push(child); },
        replaceChildren() { this.children = []; }
    });
    const fields = {};
    const document = {
        createElement: node, addEventListener() {},
        getElementById(id) { return fields[id] ??= node(); }
    };
    const info = {uptime_seconds: 90061, rounds_total: 3, rssi_dbm: -45, cpu_temperature_celsius: 54};
    const readings = {main: {raw: '1.000', pre: '1', value: '', error: '<b>check</b>'},
                      office: {raw: '0', pre: '0', value: '0', error: ''}};
    const snapshot = {readings, status: 'Flow finished', date: '2027-01-01 15:06:07', ...info};
    const replies = {
        '/overview.json': JSON.stringify(snapshot), '/json': JSON.stringify(readings),
        '/statusflow': snapshot.status, '/date': snapshot.date,
        '/metrics': Object.entries(info).map(([k,v]) => 'ai_on_the_edge_device_'+k+' '+v).join('\n')
    };
    const calls = [];
    async function fetch(url) {
        calls.push(url);
        const body = replies[url];
        return {ok: typeof body === 'string', status: body, text: async () => body};
    }
    const context = vm.createContext({document, fetch, setInterval() {}, setTimeout, clearTimeout, AbortController});
    return {calls, fields, replies, start: () => vm.runInContext(script, context),
            refresh: () => fields.refresh.onclick()};
}

test('one fetch renders multiple sequences and all metadata, with no automatic image', async () => {
    const m = meter();
    const ready = m.start();
    await m.refresh(); // ignored while busy
    await ready;
    const f = m.fields;
    assert.deepEqual(m.calls, ['/overview.json']);
    assert.equal(f.value.children[0].children[1].textContent,'—');
    assert.equal(f.value.children[1].children[1].textContent,'0');
    assert.equal(f.error.children[0].children[1].textContent,'<b>check</b>');
    assert.equal(f.uptime.textContent,'1 d 1 h 1 min');
    assert.equal(f.round.textContent,3);
    assert.equal(f.rssi.textContent,'-45 dBm');
    assert.equal(f.cputemp.textContent,'54 °C');
    assert.equal(f.sntp_date.textContent,'2027-01-01 15:06:07');
    assert.equal(f.statusflow.textContent,'Flow finished');
    assert.equal(f.notice.textContent,'');
    await m.refresh();
    assert.deepEqual(m.calls, ['/overview.json','/overview.json']);
});

test('missing route selects legacy firmware once per page', async () => {
    const m = meter();
    m.replies['/overview.json'] = 404;
    await m.start();
    await m.refresh();
    const legacy = ['/json','/statusflow','/metrics','/date'];
    assert.deepEqual(m.calls, ['/overview.json',...legacy,...legacy]);
    assert.equal(m.fields.notice.textContent,'');
    assert.equal(m.fields.round.textContent,3);
});

test('errors preserve previous readings and do not multiply requests', async () => {
    const m = meter();
    await m.start();
    for (const response of [403,503,'{','{}']) {
        m.replies['/overview.json'] = response;
        await m.refresh();
        assert.match(m.fields.notice.textContent,/stale/);
        assert.equal(m.fields.refresh.disabled,false);
        assert.equal(m.fields.raw.children[0].children[1].textContent,'1.000');
    }
    assert.deepEqual(m.calls, Array(5).fill('/overview.json'));
});
