"""3.1.0（試作 0.5.2 までの機能を本番用に）の画面写真を docs/screens_v3.1.0/ に撮る（1倍・256色）。suite には入れない。
iPad 横 1180×820・iPad 縦 1024×1366。データはテスト用のデモ（すべて架空。tests/demo_data.js を demo_in で入れる）。
時計は 2026/11/30(月) 10:58（日本時間）。各画面で横にはみ出していないことも確かめる。
使い方：cd tests && python3 make_screens_v310.py
"""
import os
from playwright.sync_api import sync_playwright
from PIL import Image
from v200_util import jst
from demo_util import demo_in

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.dirname(HERE)
DST = os.path.join(APP, 'docs', 'screens_v3.1.0'); os.makedirs(DST, exist_ok=True)
URL = 'file://' + APP + '/index.html'
JPG = os.path.join(HERE, 'out', 'v310_fuku.jpg'); os.makedirs(os.path.dirname(JPG), exist_ok=True)
Image.new('RGB', (300, 400), (60, 110, 180)).save(JPG, quality=80)
errs = []


def shot(pg, name, lbl):
    pg.evaluate("toastHide();document.querySelectorAll('#prBar,#bkBar,#gapBar').forEach(e=>e.hidden=true)"); pg.wait_for_timeout(250)
    sw = pg.evaluate('[document.documentElement.scrollWidth,document.documentElement.clientWidth]')
    assert sw[0] <= sw[1], (name, lbl, '横にはみ出し', sw)
    f = os.path.join(DST, f'{name}_{lbl}.png'); pg.screenshot(path=f)
    # 公開リポジトリを重くしないよう、256色にして保存（文字・形の見え方は変わらない）
    Image.open(f).convert('RGB').quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).save(f, optimize=True)


def pid_id(pg, pid):
    return pg.evaluate("pid=>patients.find(p=>p.pid===pid).id", pid)


def cancel(pg):
    pg.locator('#dlgActions button', has_text='やめる').click(); pg.wait_for_timeout(300)


def main():
    with sync_playwright() as p:
        b = p.chromium.launch()
        for lbl, w, h in (('yoko', 1180, 820), ('tate', 1024, 1366)):
            ctx = b.new_context(viewport={'width': w, 'height': h}, timezone_id='Asia/Tokyo', device_scale_factor=1, has_touch=True)
            pg = ctx.new_page(); pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.clock.install(time=jst(2026, 11, 30, 10, 58))
            pg.goto(URL); pg.wait_for_timeout(600); pg.click('#startOv'); pg.wait_for_timeout(200)
            pg.evaluate("window.tone=function(){}")
            demo_in(pg, wait=0)
            pg.wait_for_function("document.getElementById('toast').textContent.includes('デモデータを入れました')", timeout=30000)
            # 見本を見やすく：ふつうの外出・外泊中の人のアラームの帯は出さない（画面写真のためだけ）
            pg.evaluate("outings.filter(o=>!o.itsumo&&['out','search'].includes(o.status)).forEach(o=>{o.dueAt=Date.now()+5*3600000;});lastSig='';")
            # ---- いつもの外出：3人出発、1人は帰院予定を過ぎた見本
            pg.click('nav button[data-tab=itsumo]'); pg.wait_for_timeout(800)
            for pid in ('D1021', 'D1022', 'D1023'):
                pg.click(f'[data-itgo="{pid_id(pg, pid)}"]'); pg.wait_for_timeout(400)
                pg.fill('#dlgBody input[name=nurse]', '(デモ) 看護師 青木'); pg.locator('#dlgActions button').last.click(); pg.wait_for_timeout(500)
            pg.evaluate("id=>{const o=outings.find(x=>x.patientId===id&&x.status==='out');o.dueAt=Date.now()-6*60000;saveOuting(o);lastSig='';itSig='';}", pid_id(pg, 'D1023'))
            pg.wait_for_timeout(1500)
            pg.evaluate('window.scrollTo(0,0)')
            shot(pg, '1_itsumo', lbl)
            # 出発の画面（専用タグ・撮っておいた写真あり）
            pg.click(f'[data-itgo="{pid_id(pg, "D1024")}"]'); pg.wait_for_timeout(600); shot(pg, '2_itsumo_shuppatsu', lbl); cancel(pg)
            # 帰院の画面（帰院時の確認 5項目・専用タグ）
            o = pg.evaluate("id=>outings.find(x=>x.patientId===id&&x.status==='out').id", pid_id(pg, 'D1021'))
            pg.click(f'[data-itback="{o}"]'); pg.wait_for_timeout(500); shot(pg, '3_itsumo_kiin', lbl); cancel(pg)
            # ---- 予定：写真の状態と「📷 写真を撮る」。写真のない予定に、出発の前に写真を撮る
            pg.click('nav button[data-tab=plan]'); pg.wait_for_timeout(800)
            oid = pg.evaluate("outings.filter(o=>o.status==='planned'&&!o.hasPhoto).sort((a,b)=>a.departAt-b.departAt)[0].id")
            with pg.expect_file_chooser() as fc:
                pg.click(f'#planList .card[data-id="{oid}"] [data-pact=snap]')
            fc.value.set_files(JPG)
            pg.wait_for_function("id=>outings.find(x=>x.id===id).hasPhoto", arg=oid, timeout=8000); pg.wait_for_timeout(600)
            pg.evaluate('window.scrollTo(0,0)'); shot(pg, '4_yotei_shashin', lbl)
            # GO の画面：撮っておいた写真と見比べる
            pg.click(f'#planList .card[data-id="{oid}"] [data-pact=go]'); pg.wait_for_timeout(700); shot(pg, '5_go_shashin', lbl); cancel(pg)
            # ---- ふつうの帰院登録：帰院時の確認（5項目・初めは問題なし）・タグの回収／紛失
            pg.click('nav button[data-tab=active]'); pg.wait_for_timeout(500)
            ro = pg.evaluate("outings.find(o=>o.status==='out'&&!o.itsumo&&o.tagId&&!o.hasPhoto).id")
            pg.evaluate("id=>dlgReturn(outings.find(x=>x.id===id))", ro); pg.wait_for_timeout(500)
            pg.click('#dlgBody [data-rcx=med] [data-rcpick="服薬忘れあり"]'); pg.wait_for_timeout(200)
            shot(pg, '6_kiin_kakunin', lbl); cancel(pg)
            # ---- 患者台帳：＋ 新しい患者を登録
            pg.click('nav button[data-tab=patients]'); pg.wait_for_timeout(400)
            pg.click('#ptNewBtn'); pg.wait_for_timeout(500); shot(pg, '7_atarashii_kanja', lbl); cancel(pg)
            # ---- 新規登録：帰院の時刻ボタン 11:30・16:00、「いつもの外出にも入れる」
            pg.click('nav button[data-tab=new]'); pg.wait_for_timeout(400)
            pg.click('#depQuick [data-m="0"]'); pg.wait_for_timeout(200)
            pg.evaluate("scrollIntoArea(document.getElementById('dueQuick'))"); pg.wait_for_timeout(400)
            shot(pg, '8_shinki_kiin_jikoku', lbl)
            ctx.close()
        b.close()
    print('errors', errs)
    assert not errs


if __name__ == '__main__':
    main()
