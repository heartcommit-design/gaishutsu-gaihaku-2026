"""3.1.0 の移行の確かめに使う「3.0.0 で作った記録」（tests/data/v300_kiroku.json）を作り直す道具（suite には入れない）。

3.0.0（main 08d474c）の index.html と tests/demo_data.js を git から取り出して tests/out/v300app/ に置き、
3.0.0 のアプリそのものを動かして記録を作り、IndexedDB（gaishutsu_kanri_honban）の中身をすべて JSON に書き出す。
- 時計は 2026/11/30(月) 10:00（日本時間）
- 利用者が登録した看護師名2人、3.0.0 のテスト用デモ（すべて架空：患者54人・外出・外泊中7人・予定19件・帰院済み10件・職員30人）
- 3.0.0 の画面で「帰院登録」を1件（帰院時の確認は 3.0.0 の形：確認済のチェックとメモ）
- 3.0.0 の画面で「新規登録」を1件（テスト 太郎・P0001・タグ T-04・服装写真つき → 外出中）
本番の iPad にはデモが無いので、書き出す時に demo の印と settings.demoNurses は取り除く（3.0.0 の利用者の記録と同じ形にする）。
写真は base64 で持つ（photos のキーと中身の型も）。公開リポジトリを重くしないよう、中身は小さな単色の PNG（60×80）に置き換える（キーと枚数はそのまま）。
"""
import os, json, base64, subprocess, http.server, threading, functools, struct, zlib
from playwright.sync_api import sync_playwright
from v200_util import jst

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'out'); V300 = os.path.join(OUT, 'v300app'); os.makedirs(V300, exist_ok=True)
DST = os.path.join(HERE, 'data', 'v300_kiroku.json')
REV = '08d474c'   # 3.0.0 の main
PORT = 8796


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def png(path, w=60, h=80):
    raw = b''.join(b'\x00' + b'\x30\x60\xa0' * w for _ in range(h))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw)) + ch(b'IEND', b''))


DUMP = """async()=>{const d=await new Promise(r=>{const q=indexedDB.open('gaishutsu_kanri_honban');q.onsuccess=()=>r(q.result);});
  const all=s=>new Promise(r=>{const q=d.transaction(s).objectStore(s).getAll();q.onsuccess=()=>r(q.result);});
  const keys=s=>new Promise(r=>{const q=d.transaction(s).objectStore(s).getAllKeys();q.onsuccess=()=>r(q.result);});
  const out={db:'gaishutsu_kanri_honban',version:d.version,appVersion:APP_VERSION};
  for(const s of ['outings','tags','patients'])out[s]=await all(s);
  out.settings=(await all('settings'))[0];out.settingsKey=(await keys('settings'))[0];
  const pk=await keys('photos'),pv=await all('photos');out.photos=[];
  for(let i=0;i<pk.length;i++){const b=pv[i];const u=new Uint8Array(await b.arrayBuffer());let s='';for(let j=0;j<u.length;j+=8192)s+=String.fromCharCode(...u.subarray(j,j+8192));
    out.photos.push({key:pk[i],type:b.type,b64:btoa(s)});}
  d.close();return out;}"""


def strip_demo(x):
    if isinstance(x, dict):
        return {k: strip_demo(v) for k, v in x.items() if k not in ('demo', 'demoNurses')}
    if isinstance(x, list):
        return [strip_demo(v) for v in x]
    return x


def main():
    for src, dst in (('index.html', 'index.html'), ('tests/demo_data.js', 'demo_data.js')):
        txt = subprocess.check_output(['git', '-C', APP, 'show', f'{REV}:{src}'])
        open(os.path.join(V300, dst), 'wb').write(txt)
    png(os.path.join(OUT, 'v300k.png'))
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=V300))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1180, 'height': 820}, timezone_id='Asia/Tokyo', service_workers='block', has_touch=True)
        pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.clock.install(time=jst(2026, 11, 30, 10, 0))
        pg.goto(f'http://localhost:{PORT}/index.html'); pg.wait_for_timeout(600); pg.click('#startOv'); pg.wait_for_timeout(200)
        pg.evaluate("window.tone=function(){}")
        assert pg.evaluate('APP_VERSION') == '3.0.0'
        pg.click('nav button[data-tab=settings]')
        pg.fill('#nurseBulk', '見本 看護師A\n見本 看護師B'); pg.click('#nurseBulkBtn'); pg.wait_for_timeout(200)
        pg.add_script_tag(path=os.path.join(V300, 'demo_data.js')); pg.evaluate('demoIn()'); pg.wait_for_timeout(500)
        # 3.0.0 の帰院登録（帰院時の確認は「確認済」とメモ）
        pg.click('nav button[data-tab=active]'); pg.wait_for_timeout(400)
        name = pg.evaluate("outings.find(o=>o.pid==='D1002').name")
        pg.locator('#activeList .card', has_text=name).locator('[data-act=return]').click(); pg.wait_for_timeout(300)
        pg.fill('#dlgForm input[name=nurse]', '見本 看護師A')
        pg.check('#dlgBody input[name=rc_belong]'); pg.check('#dlgBody input[name=rc_med]')
        pg.fill('#dlgBody input[name=rcm_state]', '落ち着いている'); pg.fill('#dlgBody textarea[name=rc_other]', '見本の特記')
        pg.click('#dlgActions button.ok'); pg.wait_for_timeout(1000)
        assert pg.evaluate("outings.find(o=>o.pid==='D1002').status") == 'returned'
        # 3.0.0 の新規登録（タグ T-04・写真つき）
        pg.click('nav button[data-tab=new]'); pg.wait_for_timeout(300)
        pg.fill('input[name=name]', 'テスト 太郎'); pg.fill('input[name=pid]', 'P0001')
        pg.click('#wardRadios label:has-text("東1")')
        pg.click('#depQuick [data-m="0"]'); pg.click('#dueQuick [data-h="2"]')
        pg.select_option('#tagSelect', 'T-04'); pg.wait_for_timeout(100)
        if pg.locator('#consentBox input[name=consent]').count():
            pg.check('#consentBox input[name=consent]')
        pg.fill('input[name=departNurse]', '見本 看護師B')
        pg.set_input_files('#photoInput', os.path.join(OUT, 'v300k.png')); pg.wait_for_timeout(600)
        pg.evaluate('document.activeElement&&document.activeElement.blur()'); pg.wait_for_timeout(400)
        pg.click('#submitBtn'); pg.wait_for_timeout(1200)
        o = pg.evaluate("(()=>{const o=outings.find(x=>x.pid==='P0001');return o&&[o.status,o.tagId,o.hasPhoto]})()")
        assert o == ['out', 'T-04', True], o
        data = strip_demo(pg.evaluate(DUMP))
        ctx.close(); b.close()
    srv.shutdown()
    assert not errs, errs
    small = base64.b64encode(open(os.path.join(OUT, 'v300k.png'), 'rb').read()).decode()
    for ph in data['photos']:
        ph['type'], ph['b64'] = 'image/png', small
    s = json.dumps(data, ensure_ascii=False)
    assert 'demo' not in s.replace('demoIn', ''), 'demo の印が残っている'
    os.makedirs(os.path.dirname(DST), exist_ok=True)
    open(DST, 'w', encoding='utf-8').write(s)
    print('書き出し', DST, len(s), 'bytes', {k: len(data[k]) for k in ('outings', 'tags', 'patients', 'photos')})


if __name__ == '__main__':
    main()
