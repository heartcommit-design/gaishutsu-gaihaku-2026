"""3.1.0：試作（短時間外出の版）0.5.2 までの機能を本番用に入れた。assert で確かめる。
(a) 版の2か所が 3.1.0 でそろう。内部名は本番用のまま（DB gaishutsu_kanri_honban・キャッシュ gaishutsu-honban-v3.1.0・PREFIX・localStorage のキー・バックアップの variant）。
(b) index.html・sw.js・manifest に tanjikan・shisaku・「試作」・「ハートコミット」・「デモデータ」が無い。デモを作るコードも無い。
    manifest の名前・色・アイコン（3.0.0 と同じ画像）は本番のまま。
(c) 3.0.0 で作った記録（tests/data/v300_kiroku.json。3.0.0 のアプリそのもので作った。tests/make_v300_kiroku.py）を
    IndexedDB に入れておき、3.1.0 で開くと、記録・台帳・タグ・設定・写真がそのまま読める（数・中身）。
    3.0.0 の形の帰院時の確認は 3.0.0 と同じ文字で出る。設定の一度だけの移行（行き先の追加）が重ねて動かない。
(d) 3.0.0 の記録のまま新しい機能が動く：
    - 3.0.0 で出発した人をふつうの帰院登録で帰院（5項目の確認・初めは問題なし／タグ「回収した」）→ 写真は消え、タグは空く
    - 3.0.0 で入れた予定に「📷 写真を撮る」で出発の前に写真 → GO の画面で写真と見比べる
    - 3.0.0 の台帳の人を「いつもの外出」に入れ、専用タグを持たせて出発・帰院（写真は帰院で消える。専用タグは本人が所持）
    - 台帳の「＋ 新しい患者を登録」・新規登録の帰院の「11:30・16:00」がある
(e) 旧版（gaishutsu_kanri）・試す用（gaishutsu_kanri_shisaku）・試作（gaishutsu_kanri_tanjikan）の DB・キャッシュ・localStorage に触れない。
    本番用の古いキャッシュ（gaishutsu-honban-v3.0.0）だけが消える。
テストの中の shisaku・tanjikan は、ほかのアプリのデータに触れないことを確かめるためだけに使う（アプリ本体には無い）。
時計は 2026/11/30(月) 10:30（日本時間）から（3.0.0 の記録を作った30分後）。
"""
import os, re, json, hashlib, struct, zlib, http.server, threading, functools
from playwright.sync_api import sync_playwright
from v200_util import jst

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'out'); os.makedirs(OUT, exist_ok=True)
FIX = os.path.join(HERE, 'data', 'v300_kiroku.json')
PORT = 8794
OTHER_DBS = ['gaishutsu_kanri', 'gaishutsu_kanri_shisaku', 'gaishutsu_kanri_tanjikan']   # 旧版・試す用・試作
OTHER_CACHES = ['gaishutsu-v1.12.0', 'gaishutsu-shisaku-v2.4.1', 'gaishutsu-tanjikan-v0.5.2']
OTHER_LS = {'gaishutsu_shisaku_theme': '{"mode":"dark"}', 'gaishutsu_tanjikan_theme': '{"mode":"dark"}', 'gaishutsu_theme_mihon': 'kyu'}
N = [0]


def ok(cond, msg=''):
    N[0] += 1
    assert cond, msg


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def png(path, col, w=60, h=80):
    raw = b''.join(b'\x00' + bytes(col) * w for _ in range(h))
    ch = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw)) + ch(b'IEND', b''))


MAKE_DBS = """async(names)=>{for(const name of names){await new Promise((res,rej)=>{const r=indexedDB.open(name,2);
  r.onupgradeneeded=()=>{const d=r.result;['outings','tags','patients'].forEach(n=>d.createObjectStore(n,{keyPath:'id'}));['photos','settings'].forEach(n=>d.createObjectStore(n));};
  r.onsuccess=()=>{const d=r.result;const t=d.transaction(['outings','tags','patients','settings'],'readwrite');
    t.objectStore('outings').put({id:'o-'+name,name:'見本 '+name,pid:'P0009',status:'out',kind:'外出',departAt:1,dueAt:2,dueAtOriginal:2,log:[]});
    t.objectStore('tags').put({id:'T-99',status:'inuse',outingId:'o-'+name});
    t.objectStore('patients').put({id:'p-'+name,name:'見本 '+name,pid:'P0009',itsumo:{on:true,dest:'喫煙'}});
    t.objectStore('settings').put({nurses:['見本 看護師 '+name]},'main');
    t.oncomplete=()=>{d.close();res();};};r.onerror=()=>rej(r.error);});}}"""
DUMP_DBS = """async(names)=>{const have=(await indexedDB.databases()).map(x=>x.name);const out={};
  for(const name of names){if(!have.includes(name)){out[name]=null;continue;}
    out[name]=await new Promise(res=>{const r=indexedDB.open(name);r.onsuccess=async()=>{const d=r.result;const o={version:d.version};
      for(const s of [...d.objectStoreNames]){o[s]=await new Promise(rr=>{const q=d.transaction(s).objectStore(s).getAll();q.onsuccess=()=>rr(q.result);});}
      d.close();res(o);};});}
  return JSON.stringify(out);}"""
# 3.0.0 の記録を本番用の DB に入れる（3.0.0 と同じ版 2・同じストア）
LOAD_FIX = """async(fx)=>{await new Promise((res,rej)=>{const r=indexedDB.open(fx.db,fx.version);
  r.onupgradeneeded=()=>{const d=r.result;['outings','tags','patients'].forEach(n=>d.createObjectStore(n,{keyPath:'id'}));['photos','settings'].forEach(n=>d.createObjectStore(n));};
  r.onsuccess=()=>{const d=r.result;const t=d.transaction(['outings','tags','patients','settings','photos'],'readwrite');
    for(const s of ['outings','tags','patients'])for(const x of fx[s])t.objectStore(s).put(x);
    t.objectStore('settings').put(fx.settings,fx.settingsKey);
    for(const p of fx.photos){const a=atob(p.b64),u=new Uint8Array(a.length);for(let i=0;i<a.length;i++)u[i]=a.charCodeAt(i);t.objectStore('photos').put(new Blob([u],{type:p.type}),p.key);}
    t.oncomplete=()=>{d.close();res();};};r.onerror=()=>rej(r.error);});}"""


def main():
    html = open(os.path.join(APP, 'index.html'), encoding='utf-8').read()
    sw = open(os.path.join(APP, 'sw.js'), encoding='utf-8').read()
    man_txt = open(os.path.join(APP, 'manifest.webmanifest'), encoding='utf-8').read()
    man = json.loads(man_txt)
    fx = json.load(open(FIX, encoding='utf-8'))
    ok(fx['appVersion'] == '3.0.0' and fx['db'] == 'gaishutsu_kanri_honban', '3.0.0 の記録ではない')

    # ================= (a) 版・内部名 =================
    ok(re.search(r"APP_VERSION='([\d.]+)'", html).group(1) == '3.1.0')
    ok(re.search(r"const CACHE = '([^']+)'", sw).group(1) == 'gaishutsu-honban-v3.1.0')
    ok(re.search(r"const PREFIX = '([^']+)'", sw).group(1) == 'gaishutsu-honban-')
    ok("const DB_NAME='gaishutsu_kanri_honban'" in html)
    ok(html.count('indexedDB.open(') == 1 and 'indexedDB.open(DB_NAME' in html, '本番用の DB 以外を開いている')
    ok('deleteDatabase' not in html and 'caches.' not in html, 'アプリ本体が DB・キャッシュを消している')
    ok("variant:'honban'" in html and "app:'gaishutsu_kanri'" in html)
    for k in re.findall(r"(?:localStorage|sessionStorage)\.(?:getItem|setItem|removeItem)\('([^']+)'", html):
        ok('honban' in k, k)
    # ================= (b) 持ち込まない名前・デモ =================
    for txt, nm in ((html, 'index.html'), (sw, 'sw.js'), (man_txt, 'manifest')):
        for w in ['tanjikan', 'shisaku', '試作', 'ハートコミット', 'デモデータ', 'gaihakuA', "'gaishutsu-v", 'gaishutsu_kanri_shisaku', 'gaishutsu_kanri_tanjikan']:
            ok(w not in txt, (nm, w))
    for w in ['demoIn', 'demoOut', 'demoItsumo', 'demoNurses', 'DEMO_', 'demoClothesBlob', '(デモ)', 'デモ', '.demo']:
        ok(w not in html, ('index.html にデモの名残', w))
    ok('demo_data' not in html and 'demo_data' not in sw)
    ok(man['name'] == '外出・外泊管理' and man['short_name'] == '外出管理' and man['start_url'] == './' and man['scope'] == './', man)
    ok(man['background_color'] == '#132f49' and man['theme_color'] == '#132f49', man)   # 本番の色のまま
    icons = {f: hashlib.sha256(open(os.path.join(APP, f), 'rb').read()).hexdigest()[:16] for f in ('icon-180.png', 'icon-192.png', 'icon-512.png')}   # 3.0.0（main 08d474c）のアイコンのまま
    ok(icons == {'icon-180.png': '73f0a31ddacd3f36', 'icon-192.png': '0d6307c78a945bac', 'icon-512.png': '6a9089ea23356a5e'}, ('アイコンが 3.0.0 と違う', icons))

    png(OUT + '/v310_a.png', (0x80, 0x20, 0x20)); png(OUT + '/v310_b.png', (0x20, 0x80, 0x20))
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=APP))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f'http://localhost:{PORT}/'
    errs = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={'width': 1180, 'height': 820}, timezone_id='Asia/Tokyo', service_workers='allow', has_touch=True, device_scale_factor=1)
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: m.type == 'error' and errs.append(m.text))
        pg.clock.install(time=jst(2026, 11, 30, 10, 30))
        # ---- 同じオリジンに、ほかの3つの DB・キャッシュ・localStorage と、本番用 3.0.0 のキャッシュ・記録を先に作る
        pg.goto(base + 'manifest.webmanifest')
        pg.evaluate(MAKE_DBS, OTHER_DBS)
        pg.evaluate("""async(names)=>{for(const k of names)await (await caches.open(k)).put('/x-'+k,new Response(k));
          await (await caches.open('gaishutsu-honban-v3.0.0')).put('/x-old',new Response('old'));}""", OTHER_CACHES)
        pg.evaluate("ls=>{for(const [k,v] of Object.entries(ls))localStorage.setItem(k,v);localStorage.setItem('gaishutsu_honban_theme',JSON.stringify({mode:'auto',from:19,to:7,glassOff:false}));}", OTHER_LS)
        pg.evaluate(LOAD_FIX, fx)
        before = pg.evaluate(DUMP_DBS, OTHER_DBS)
        ok(all(json.loads(before)[n] for n in OTHER_DBS), before)

        # ================= (c) 3.1.0 で開く：3.0.0 の記録が読める =================
        pg.goto(base); pg.wait_for_timeout(600)
        pg.evaluate("navigator.serviceWorker.ready.then(()=>true)")
        pg.reload(); pg.wait_for_timeout(900)
        ok(pg.evaluate('!!navigator.serviceWorker.controller'), 'SW が動いていない')
        pg.click('#startOv'); pg.wait_for_timeout(500)
        pg.evaluate("window.tone=function(){}")
        ok(pg.evaluate('APP_VERSION') == '3.1.0')
        cnt = pg.evaluate("({o:outings.length,p:patients.length,t:tags.length,out:outings.filter(o=>o.status==='out').length,pl:outings.filter(o=>o.status==='planned').length,ret:outings.filter(o=>o.status==='returned').length})")
        fo = fx['outings']
        ok(cnt == {'o': len(fo), 'p': len(fx['patients']), 't': len(fx['tags']), 'out': sum(o['status'] == 'out' for o in fo),
                   'pl': sum(o['status'] == 'planned' for o in fo), 'ret': sum(o['status'] == 'returned' for o in fo)}, cnt)
        ok(cnt['out'] == 7 and cnt['pl'] == 19 and cnt['ret'] == 11, cnt)
        ok(sorted(pg.evaluate("dbKeys('photos')")) == sorted(x['key'] for x in fx['photos']))
        ok(pg.evaluate('settings.nurses') == fx['settings']['nurses'])
        ok(pg.evaluate('settings.destPresets') == fx['settings']['destPresets'], '行き先の一度だけの移行が重ねて動いた')
        ok(pg.evaluate('[settings.destAdded1110,settings.destAdded241]') == [True, True])
        # 記録の中身は 3.0.0 のまま（開いただけでは書き換わらない）
        same = pg.evaluate("ids=>ids.map(([id,st,due])=>{const o=outings.find(x=>x.id===id);return o&&o.status===st&&o.dueAt===due;}).every(Boolean)",
                           [[o['id'], o['status'], o['dueAt']] for o in fo])
        ok(same)
        # 外出・外泊中に 3.0.0 で出発した人（写真つき）
        pg.click('nav button[data-tab=active]'); pg.wait_for_timeout(500)
        ok(pg.locator('#activeList .card', has_text='テスト 太郎').count() == 1)
        # 3.0.0 の形の帰院時の確認
        ok(pg.evaluate("rcText(outings.find(o=>o.pid==='D1002'))") == '持ち物確認✓／帰院時の様子：落ち着いている／服薬✓／特記：見本の特記',
           pg.evaluate("rcText(outings.find(o=>o.pid==='D1002'))"))
        ok(pg.evaluate("COLS.find(c=>c[0]==='タグ回収')[1](outings.find(o=>o.pid==='D1002'))") == '回収')
        pg.click('nav button[data-tab=history]'); pg.wait_for_timeout(500)
        ok('見本の特記' in pg.inner_text('body'))
        # いつもの外出は、まだ誰もいない（3.0.0 の台帳に印は無い）
        pg.click('nav button[data-tab=itsumo]'); pg.wait_for_timeout(500)
        ok(pg.locator('#itGrid .it-t').count() == 0 and pg.inner_text('#cntItsumo') in ('', '0'), pg.inner_text('#cntItsumo'))

        # ================= (d) 新しい機能 =================
        # ふつうの帰院登録（3.0.0 で出発した テスト 太郎・タグ T-04・写真あり）
        oid = pg.evaluate("outings.find(o=>o.pid==='P0001').id")
        ok(oid in pg.evaluate("dbKeys('photos')"))
        pg.click('nav button[data-tab=active]'); pg.wait_for_timeout(400)
        pg.locator('#activeList .card', has_text='テスト 太郎').locator('[data-act=return]').click(); pg.wait_for_timeout(400)
        body = pg.inner_text('#dlgBody')
        ok(all(w in body for w in ['持ち物確認', '帰院時の精神状態', '服薬', '飲酒の疑い', 'その他の問題', '回収した', 'タグを紛失した']), [w for w in ['持ち物確認', '帰院時の精神状態', '服薬', '飲酒の疑い', 'その他の問題', '回収した', 'タグを紛失した'] if w not in body])
        ok('T-04' in pg.inner_text('#dlgBody .tagret') and pg.is_checked('#dlgBody input[name=tagBack]') and not pg.is_checked('#dlgBody input[name=tagLost]'))
        pg.fill('#dlgBody input[name=nurse]', '見本 看護師A')
        pg.locator('#dlgActions button', has_text='帰院を登録').click(); pg.wait_for_timeout(1000)
        r = pg.evaluate("id=>{const o=outings.find(x=>x.id===id);return {st:o.status,hp:o.hasPhoto,del:!!o.photoDeletedAt,rc:rcText(o),tag:tags.find(t=>t.id==='T-04').status}}", oid)
        ok(r == {'st': 'returned', 'hp': False, 'del': True, 'rc': 'すべて問題なし', 'tag': 'available'}, r)
        ok(oid not in pg.evaluate("dbKeys('photos')"), '帰院後も写真が残っている')

        # 3.0.0 で入れた予定（写真なし）に、出発の前に写真を撮る → GO の画面で見比べる
        pid_plan = pg.evaluate("""(()=>{const l=outings.filter(o=>o.status==='planned'&&!o.hasPhoto).sort((a,b)=>a.departAt-b.departAt);return l[0].id;})()""")
        pg.click('nav button[data-tab=plan]'); pg.wait_for_timeout(800)
        row = f'#planList .card[data-id="{pid_plan}"]'
        ok('服装写真なし' in pg.inner_text(row), pg.inner_text(row))
        with pg.expect_file_chooser() as fc:
            pg.click(f'{row} [data-pact=snap]')
        fc.value.set_files(OUT + '/v310_a.png')
        pg.wait_for_function("id=>{const o=outings.find(x=>x.id===id);return o.hasPhoto&&o.photoAt}", arg=pid_plan, timeout=8000)
        pg.wait_for_timeout(400)
        ok('✓ 服装写真 10:30' in pg.inner_text(row), pg.inner_text(row))
        ok(pid_plan in pg.evaluate("dbKeys('photos')"))
        pg.click(f'{row} [data-pact=go]'); pg.wait_for_timeout(600)
        ok(pg.locator('#goPhotoPrev img').count() == 1 and '同じですか' in pg.inner_text('#goPhotoQ'), pg.inner_text('#goPhotoQ'))
        pg.locator('#dlgActions button', has_text='やめる').click(); pg.wait_for_timeout(300)

        # 3.0.0 の台帳の人を「いつもの外出」に（専用タグ T-05）→ 出発 → 帰院
        pt = pg.evaluate("""(()=>{const busy=new Set(outings.filter(o=>['out','planned','search'].includes(o.status)).map(o=>o.patientId));
          const p=patients.find(p=>p.consentDate&&!p.consentWithdrawn&&!busy.has(p.id)&&!p.discharged);return {id:p.id,pid:p.pid,name:p.name};})()""")
        pg.click('nav button[data-tab=patients]'); pg.wait_for_timeout(300)
        ok(pg.locator('#ptNewBtn').count() == 1)   # 0.5.0：台帳に1人ずつ登録
        pg.fill('#ptQ', pt['pid']); pg.wait_for_timeout(200)
        pg.click(f'[data-ptit="{pt["id"]}"]'); pg.wait_for_timeout(300)
        pg.select_option('#dlgBody select[name=itTag]', 'T-05')
        pg.locator('#dlgActions button', has_text='保存').click(); pg.wait_for_timeout(500)
        ok(pg.evaluate("id=>{const p=patients.find(q=>q.id===id);return !!(p.itsumo&&p.itsumo.on)&&tags.find(t=>t.id==='T-05').owner===id}", pt['id']))
        pg.click('nav button[data-tab=itsumo]'); pg.wait_for_timeout(600)
        ok(pg.locator('#itGrid .it-t').count() == 1)
        card = pg.inner_text(f'[data-itp="{pt["id"]}"]')
        ok('T-05 専用' in card and '11:30まで' in card, card)
        pg.click(f'[data-itgo="{pt["id"]}"]'); pg.wait_for_timeout(500)
        ok('11:30' in pg.locator('#dlgBody [data-itdue].on').inner_text())
        pg.set_input_files('#itGoIn', OUT + '/v310_b.png'); pg.wait_for_timeout(800)
        pg.fill('#dlgBody input[name=nurse]', '見本 看護師B')
        pg.locator('#dlgActions button', has_text='出発').click(); pg.wait_for_timeout(800)
        o = pg.evaluate("id=>{const o=outings.find(x=>x.patientId===id&&x.status==='out');return o&&{id:o.id,it:o.itsumo,tag:o.tagId,ph:o.hasPhoto,due:new Date(o.dueAt).getHours()*60+new Date(o.dueAt).getMinutes()}}", pt['id'])
        ok(o and o['it'] and o['tag'] == 'T-05' and o['ph'] and o['due'] == 11 * 60 + 30, o)
        ok(pg.evaluate("tags.find(t=>t.id==='T-05').status") == 'inuse')
        pg.wait_for_timeout(1200)
        pg.click(f'[data-itback="{o["id"]}"]'); pg.wait_for_timeout(400)
        pg.fill('#dlgBody input[name=nurse]', '見本 看護師B')
        pg.locator('#dlgActions button', has_text='帰院').click(); pg.wait_for_timeout(900)
        r = pg.evaluate("id=>{const o=outings.find(x=>x.id===id);const t=tags.find(x=>x.id==='T-05');return {st:o.status,ph:o.hasPhoto,kept:o.tagKept,ts:t.status,ow:t.owner}}", o['id'])
        ok(r == {'st': 'returned', 'ph': False, 'kept': True, 'ts': 'available', 'ow': pt['id']}, r)
        ok(o['id'] not in pg.evaluate("dbKeys('photos')"), 'いつもの外出の記録の写真が帰院で消えない')

        # 新規登録：帰院の時刻ボタン 11:30・16:00（0.5.2）
        pg.click('nav button[data-tab=new]'); pg.wait_for_timeout(300)
        ok(pg.locator('#dueQuick [data-fx=am]').count() == 1 and pg.locator('#dueQuick [data-fx=pm]').count() == 1)
        ok(pg.locator('input[name=itsumoReg]').count() == 1)   # 0.5.0：新規登録から いつもの外出 に入れる

        # 再読み込みしても本番用の DB に残る
        pg.reload(); pg.wait_for_timeout(800); pg.click('#startOv'); pg.wait_for_timeout(500)
        ok(pg.evaluate('outings.length') == len(fo) + 1)
        ok(pg.evaluate("id=>!!patients.find(p=>p.id===id).itsumo.on", pt['id']))

        # ================= (e) ほかのアプリのデータに触れない =================
        keys = pg.evaluate('caches.keys()')
        ok('gaishutsu-honban-v3.1.0' in keys and 'gaishutsu-honban-v3.0.0' not in keys, keys)
        for k in OTHER_CACHES:
            ok(k in keys, ('ほかのアプリのキャッシュが消された', k, keys))
            ok(pg.evaluate("k=>caches.open(k).then(c=>c.match('/x-'+k)).then(r=>r&&r.text())", k) == k)
        names = pg.evaluate("indexedDB.databases().then(l=>l.map(x=>x.name).sort())")
        ok(names == sorted(['gaishutsu_kanri_honban'] + OTHER_DBS), names)
        after = pg.evaluate(DUMP_DBS, OTHER_DBS)
        ok(after == before, ('ほかのアプリの DB が変わった', before, after))
        for k, v in OTHER_LS.items():
            ok(pg.evaluate("k=>localStorage.getItem(k)", k) == v, k)
        ctx.close(); b.close()
    srv.shutdown()
    print('checks', N[0])
    print('errors', errs)
    assert not errs


if __name__ == '__main__':
    main()
