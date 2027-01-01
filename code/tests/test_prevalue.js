const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const html = fs.readFileSync(path.join(__dirname, '../../sd-card/html/prevalue_set.html'), 'utf8');
const script = html.split('<script>')[1].split('</script>')[0];

async function fixture(legacy = false) {
    const fields = {};
    const document = {getElementById(id) {
        return fields[id] ??= {
            value: '', reportValidity() { return !!this.value; },
            replaceChildren(...options) { this.value = options[0].value; }
        };
    }};
    const calls = [];
    const readings = {main:{pre:'137.938',raw:'038.342'}, upstairs:{pre:'1.230',raw:'01.N'}};
    let confirmation = '138.125';
    const fetch = async path => {
        calls.push(path);
        if (path === '/overview.json?view=prevalue' && legacy) return {ok:false,status:404};
        return {ok:true,text:async () => path.startsWith('/setPreValue?') ? confirmation :
            JSON.stringify(path==='/json' ? readings : {readings})};
    };
    class Option { constructor(label,value) { this.value = value; } }
    await vm.runInNewContext(script,{document,fetch,Option,setTimeout,clearTimeout,AbortController});
    return {fields, calls, fail() { confirmation = 'E93: Update request rejected'; }};
}

test('load and sequence switches never write or download the config',async () => {
    const {fields:f,calls}=await fixture();
    assert.equal(f.prevalue.textContent,'137.938');
    assert.equal(f.myInput.value,'038.342');
    f.Numbers_value1.value='upstairs';
    f.Numbers_value1.onchange();
    assert.equal(f.myInput.value,'');
    assert.equal(f.prevalue.textContent,'1.230');
    await f.update.onclick();
    assert.deepEqual(calls,['/overview.json?view=prevalue']);
});

test('one explicit update per click, errors require readback before retry',async () => {
    const {fields:f,calls,fail}=await fixture();
    f.myInput.value='138.125';
    await Promise.all([f.update.onclick(),f.update.onclick()]);
    assert.equal(calls.length,2);
    assert.equal(calls[1],'/setPreValue?value=138.125&numbers=main');
    assert.equal(f.prevalue.textContent,'138.125');
    f.myInput.value='-2';
    await f.update.onclick();
    assert.equal(calls.length,2);
    fail();
    f.myInput.value='1';
    await f.update.onclick();
    assert.match(f.notice.textContent,/unconfirmed/);
    assert.equal(f.update.disabled,true);
    await f.refresh.onclick();
    assert.equal(f.update.disabled,false);
    assert.equal(f.prevalue.textContent,'137.938');
});

test('older firmware can provide readings via JSON', async () => {
    const {fields:f,calls}=await fixture(true);
    assert.deepEqual(calls,['/overview.json?view=prevalue','/json']);
    assert.equal(f.prevalue.textContent,'137.938');
});
