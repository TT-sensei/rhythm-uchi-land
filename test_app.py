import asyncio, json, os
from playwright.async_api import async_playwright

BASE = 'http://127.0.0.1:8942/index.html'
MIRRORS = '/tmp/mirrors'
SHOTS = '/home/hatch/workspace/rhythm-uchi-land/shots'
results = []

def check(name, ok, detail=''):
    results.append((name, ok, detail))
    print(('PASS' if ok else 'FAIL'), name, detail)

async def enter_mode(pg, mode):
    # 入り口カードからモードへ入る（今トップにいない場合は戻ってから）
    top_visible = await pg.evaluate("!document.getElementById('viewTop').classList.contains('hidden')")
    if not top_visible:
        await pg.click('#btnBackTop')
        await pg.wait_for_timeout(300)
    await pg.click(f'[data-entry="{mode}"]')
    await pg.wait_for_timeout(400)

async def main():
    async with async_playwright() as pw:
        b = await pw.chromium.launch(
            executable_path='/home/hatch/.cache/ms-playwright/chromium-1254/chrome-linux64/chrome',
            args=['--no-sandbox', '--no-proxy-server', '--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page(viewport={'width': 1180, 'height': 820})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        external_attempts = []
        navi_requests = []

        async def route_handler(route):
            u = route.request.url
            if u.startswith('http://127.0.0.1'):
                await route.continue_()
            elif u.startswith('https://tt-sensei.github.io/'):
                navi_requests.append(u)
                path = u.replace('https://tt-sensei.github.io/', '')
                fp = os.path.join(MIRRORS, path)
                if os.path.isfile(fp):
                    await route.fulfill(path=fp)
                else:
                    await route.fulfill(status=404, body=b'')
            else:
                external_attempts.append(u)
                await route.abort()
        await pg.route('**/*', route_handler)

        await pg.goto(BASE)
        await pg.wait_for_timeout(1500)

        check('ページエラーなし（初期）', len(errs) == 0, str(errs[:2]))
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('入り口画面 scrollHeight <= 820', h <= 820, f'top={h}')

        # viewport：拡大操作が禁止されていないこと
        vp = await pg.evaluate("document.querySelector('meta[name=\"viewport\"]').getAttribute('content')")
        check('viewport（拡大禁止の指定なし）', 'user-scalable=no' not in vp and 'maximum-scale' not in vp, vp)

        # ---- 入り口画面（トップ）：場面絵＋3カードが初期表示 ----
        top_state = await pg.evaluate("""() => {
          const img = document.getElementById('topHeroImg');
          const r = img.getBoundingClientRect();
          return {
            topVisible: !document.getElementById('viewTop').classList.contains('hidden'),
            toolbarHidden: document.getElementById('toolbarSection').classList.contains('hidden'),
            mainHidden: document.getElementById('mainArea').classList.contains('hidden'),
            backHidden: document.getElementById('btnBackTop').classList.contains('hidden'),
            imgLoaded: img.complete && img.naturalWidth > 0,
            imgH: Math.round(r.height), imgW: Math.round(r.width),
            cards: document.querySelectorAll('.entry-card').length
          };
        }""")
        check('入り口画面が初期表示（絵＋3カード、遊ぶ画面は非表示）',
              top_state['topVisible'] and top_state['toolbarHidden'] and top_state['mainHidden']
              and top_state['backHidden'] and top_state['imgLoaded']
              and top_state['imgH'] >= 280 and top_state['cards'] == 3,
              json.dumps(top_state))
        await pg.screenshot(path=f'{SHOTS}/00-entrance.png')

        # ---- 入り口 → ためす・つくる ----
        await pg.click('[data-entry="free"]')
        await pg.wait_for_timeout(400)
        free_state = await pg.evaluate("""() => ({
          topHidden: document.getElementById('viewTop').classList.contains('hidden'),
          mainVisible: !document.getElementById('mainArea').classList.contains('hidden'),
          freeVisible: !document.getElementById('viewFree').classList.contains('hidden'),
          backVisible: !document.getElementById('btnBackTop').classList.contains('hidden')
        })""")
        check('入り口→ためす・つくるへ遷移', all(free_state.values()), json.dumps(free_state))
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('ためす・つくる scrollHeight <= 820', h <= 820, f'free={h}')

        # ツールバーが1行に集約されていること（楽器・はやさ・音量・リズムことばが同じ行）
        tb = await pg.evaluate("""() => {
          const hgt = id => Math.round(document.getElementById(id).getBoundingClientRect().height);
          const tops = Array.from(document.querySelectorAll('#toolbarSection .sky-toolbar > *'))
            .map(el => Math.round(el.getBoundingClientRect().top));
          return {
            kidTops: tops, topSpread: Math.max(...tops) - Math.min(...tops),
            toolbarH: Math.round(document.getElementById('toolbarSection').getBoundingClientRect().height),
            gH: hgt('btnMakerGuide'), mH: hgt('btnMakerMetro'), lH: hgt('btnMakerLoop'), sH: hgt('btnSyllables')
          };
        }""")
        check('ツールバーが1行に集約（旧2段→1行）',
              len(tb['kidTops']) == 4 and tb['topSpread'] <= 12 and tb['toolbarH'] <= 84,
              json.dumps(tb))
        check('トグルボタンのタップ対象が44px以上',
              tb['gH'] >= 44 and tb['mH'] >= 44 and tb['lH'] >= 44 and tb['sH'] >= 44,
              json.dumps(tb))

        # スタートボタンが大きく目立つこと（高さ・幅）
        start_box = await pg.evaluate("""() => {
          const r = document.getElementById('btnMakerStart').getBoundingClientRect();
          return { w: Math.round(r.width), h: Math.round(r.height) };
        }""")
        check('スタートボタンが大きい（目立つ）', start_box['h'] >= 50 and start_box['w'] >= 130,
              json.dumps(start_box))

        # 音符パレットに拍数の説明（NoteDefs.sub）が出ていること
        brush_text = await pg.evaluate("document.getElementById('makerBrushBar').innerText")
        check('音符パレットに拍数の説明を表示',
              all(t in brush_text for t in ['タン', '1はく', 'タタ', '2だ', 'ウン', 'やすみ', 'ターアン', '2はく']),
              brush_text.replace('\n', ' '))

        # ナビ表示（つき）
        navi_visible = await pg.evaluate("getComputedStyle(document.getElementById('naviBox')).display !== 'none'")
        navi_src = await pg.evaluate("document.getElementById('naviImg').getAttribute('src')")
        check('ナビ（つき）表示', navi_visible and 'tsuki' in (navi_src or ''), navi_src or '')
        await pg.screenshot(path=f'{SHOTS}/01-top-free.png')

        # パッドを叩く → AudioContext が動く
        await pg.click('#mainRhythmPad')
        await pg.wait_for_timeout(400)
        ctx_state = await pg.evaluate("typeof audio !== 'undefined' && audio.ctx ? audio.ctx.state : 'NOCTX'")
        check('AudioContext 起動', ctx_state == 'running', f'state={ctx_state}')

        # ためす・つくる：再生→停止
        await pg.click('#btnMakerStart')
        await pg.wait_for_timeout(2500)
        count_visible = await pg.evaluate("!document.getElementById('makerCountBox').classList.contains('hidden') || State.makerPlaying")
        check('ためす・つくる 再生開始', bool(count_visible))
        await pg.evaluate("handleMainPadTap()")
        await pg.wait_for_timeout(500)
        await pg.click('#btnMakerStop')
        await pg.wait_for_timeout(300)

        # ---- ループ再生のメモリ管理：予約記録と音源一覧が増え続けないこと ----
        await pg.select_option('#makerBarsSelect', '1')
        await pg.click('#btnMakerLoop')  # ループ ON（トグル）
        await pg.evaluate("setTempo(120)")
        await pg.click('#btnMakerStart')
        await pg.wait_for_timeout(6000)
        mem = await pg.evaluate("""() => ({
          scheduled: Runtime.makerScheduledBeats.size,
          sources: audio.activeSeqSources.length,
          playing: State.makerPlaying
        })""")
        check('ループ再生で予約記録が蓄積しない', mem['playing'] and mem['scheduled'] <= 8,
              json.dumps(mem))
        check('ループ再生で音源参照が蓄積しない', mem['sources'] <= 80, json.dumps(mem))
        await pg.click('#btnMakerStop')
        await pg.click('#btnMakerLoop')  # ループ OFF（トグル）
        await pg.select_option('#makerBarsSelect', '4')
        await pg.evaluate("setTempo(95)")
        await pg.wait_for_timeout(300)

        # ---- トップへ戻る → まねする ----
        await pg.click('#btnBackTop')
        await pg.wait_for_timeout(300)
        back_state = await pg.evaluate("""() => ({
          topVisible: !document.getElementById('viewTop').classList.contains('hidden'),
          mainHidden: document.getElementById('mainArea').classList.contains('hidden')
        })""")
        check('トップへもどるで入り口画面に復帰', back_state['topVisible'] and back_state['mainHidden'], json.dumps(back_state))
        await pg.click('[data-entry="echo"]')
        await pg.wait_for_timeout(400)
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('まねする scrollHeight <= 820', h <= 820, f'echo={h}')
        # なんいどはプルダウン、がくふヒントはトグルボタンで切り替わること
        await pg.select_option('#echoDiffSelect', 'hard')
        await pg.click('#btnEchoHint')  # ヒント OFF（トグル）
        await pg.wait_for_timeout(200)
        echo_sel = await pg.evaluate("""() => {
          const b = document.getElementById('btnEchoHint');
          return { diff: State.echoDiff, hint: State.echoShowHint,
                   label: b.textContent, pressed: b.getAttribute('aria-pressed'), on: b.classList.contains('is-on') };
        }""")
        check('まねする：なんいど（プルダウン）・ヒント（トグル）を変更',
              echo_sel['diff'] == 'hard' and echo_sel['hint'] is False
              and 'OFF' in echo_sel['label'] and echo_sel['pressed'] == 'false' and echo_sel['on'] is False,
              json.dumps(echo_sel, ensure_ascii=False))
        await pg.select_option('#echoDiffSelect', 'normal')
        await pg.click('#btnEchoHint')  # ヒント ON（トグル）
        await pg.screenshot(path=f'{SHOTS}/02-echo.png')
        await pg.click('#btnEchoStart')
        await pg.wait_for_timeout(3000)
        phase = await pg.evaluate("State.echoPhase")
        check('まねする ゲーム進行', phase in ('model', 'count', 'user'), f'phase={phase}')
        await pg.evaluate("stopAllPlayback()")
        await pg.wait_for_timeout(300)

        # ---- トップへ戻る → あわせる ----
        await enter_mode(pg, 'song')
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('あわせる scrollHeight <= 820', h <= 820, f'song={h}')
        await pg.select_option('#songSelect', 'kirakira')
        await pg.wait_for_timeout(300)
        await pg.screenshot(path=f'{SHOTS}/03-song.png')
        await pg.click('#btnSongStart')
        await pg.wait_for_timeout(2500)
        playing = await pg.evaluate("State.songPlaying")
        check('あわせる 再生開始', bool(playing))
        await pg.evaluate("stopAllPlayback()")
        await pg.wait_for_timeout(300)

        # ---- 拍子：曲ごとに小節の区切りと拍子記号が変わること ----
        async def song_meter():
            return await pg.evaluate("""() => {
              const rows = document.querySelectorAll('#songScoreGrid > div');
              let boxes = 0;
              rows.forEach(r => { boxes += r.querySelectorAll(':scope > div:last-child > div').length; });
              const glyph = rows.length ? rows[0].querySelector('div span').textContent : '';
              return { boxes, glyph, cards: document.querySelectorAll('#songScoreGrid .beat-slot').length };
            }""")
        await pg.select_option('#songSelect', 'kaeru')
        await pg.wait_for_timeout(300)
        m = await song_meter()
        check('かえるのうた：4/4（4小節）表示', m['boxes'] == 4 and m['glyph'] == '4', json.dumps(m))
        await pg.select_option('#songSelect', 'bunbun')
        await pg.wait_for_timeout(300)
        m = await song_meter()
        check('ぶんぶんぶん：2/4（8小節）表示', m['boxes'] == 8 and m['glyph'] == '2', json.dumps(m))
        await pg.select_option('#songSelect', 'choucho')
        await pg.wait_for_timeout(300)
        m = await song_meter()
        check('ちょうちょう：2/4（8小節）表示', m['boxes'] == 8 and m['glyph'] == '2', json.dumps(m))

        # ---- 拍子：メトロノーム強拍が拍子に合うこと（2/4は2拍ごと） ----
        await pg.evaluate("""() => {
          window.__acc = [];
          window.__origMetro = audio.playMetronome.bind(audio);
          audio.playMetronome = (acc, t) => { window.__acc.push(acc); };
        }""")
        await pg.select_option('#songSelect', 'bunbun')
        await pg.wait_for_timeout(200)
        await pg.click('#btnSongStart')
        await pg.wait_for_timeout(600)
        acc = await pg.evaluate("window.__acc")
        await pg.evaluate("stopAllPlayback(); audio.playMetronome = window.__origMetro;")
        main_acc = acc[4:20] if len(acc) >= 20 else []
        expect = [True, False] * 8
        check('ぶんぶんぶん：強拍が2拍ごと', main_acc == expect, json.dumps(acc))

        # ナビ表情フック
        await pg.evaluate("showPadJudgePopup('◎ ばっちり！', 'bg-rose-500')")
        await pg.wait_for_timeout(200)
        src = await pg.evaluate("document.getElementById('naviImg').getAttribute('src')")
        check('判定で表情が happy に', '02-happy' in (src or ''), src or '')
        await pg.evaluate("openResultModal({title:'テスト', stars:'⭐⭐⭐', tier:'great', detailsHTML:'<div>けっか</div>', message:'テスト', onRetry:null})")
        await pg.wait_for_timeout(400)
        src = await pg.evaluate("document.getElementById('naviImg').getAttribute('src')")
        check('結果モーダルで表情が celebrate に', '08-celebrating' in (src or ''), src or '')
        await pg.evaluate("closeResultModal()")
        await pg.wait_for_timeout(200)
        src = await pg.evaluate("document.getElementById('naviImg').getAttribute('src')")
        check('モーダルを閉じると表情が normal に', '01-normal-smile' in (src or ''), src or '')

        # ---- 設定保存テスト ----
        await enter_mode(pg, 'free')
        await pg.select_option('#instrumentSelect', 'drum')
        await pg.wait_for_timeout(200)
        await pg.evaluate("document.querySelector('[data-bpm=\"115\"]').click()")
        await pg.wait_for_timeout(200)
        await pg.click('#btnSyllables')  # OFF にする
        await pg.wait_for_timeout(200)
        await pg.click('#btnMakerGuide')  # ガイド OFF（トグル）
        await pg.wait_for_timeout(200)
        # 作ったリズムを編集（1拍目：タン→タタ）→ 保存されること
        await pg.evaluate("editMakerSlot(0)")
        await pg.wait_for_timeout(200)
        slot0 = await pg.evaluate("State.makerSlots[0]")
        check('リズム編集が反映（1拍目=タタ）', slot0 == 'tata', f'slot0={slot0}')
        # 音量・ミュート
        await pg.evaluate("""() => {
          const s = document.getElementById('volumeSlider');
          s.value = 40;
          s.dispatchEvent(new Event('input', { bubbles: true }));
        }""")
        await pg.click('#btnMute')  # ミュート ON
        await pg.wait_for_timeout(200)
        await enter_mode(pg, 'song')
        await pg.click('#btnSongMetro')  # メトロノーム OFF（トグル）
        await pg.wait_for_timeout(200)
        await pg.click('#naviHideBtn')  # ナビを消す
        await pg.wait_for_timeout(300)
        saved = await pg.evaluate("localStorage.getItem('rhythmUchiLand.settings.v1')")
        sj = json.loads(saved) if saved else {}
        check('設定が保存される', sj.get('instrument') == 'drum' and sj.get('bpm') == 115 and sj.get('showWords') is False
              and sj.get('makerGuideOn') is False and sj.get('songMetroOn') is False
              and sj.get('mode') == 'song' and sj.get('naviVisible') is False,
              json.dumps(sj, ensure_ascii=False))
        check('作ったリズムが保存される', isinstance(sj.get('makerSlots'), list) and len(sj['makerSlots']) == 16
              and sj['makerSlots'][0] == 'tata', json.dumps(sj.get('makerSlots')))
        check('音量・ミュートが保存される', sj.get('volume') == 0.4 and sj.get('muted') is True,
              json.dumps({k: sj.get(k) for k in ('volume', 'muted')}))
        await pg.screenshot(path=f'{SHOTS}/04-navi-hidden.png')

        # リロード：設定は復元されるが、初期画面は入り口（前回のモードへ直接入らない）
        await pg.reload()
        await pg.wait_for_timeout(1500)
        restored = await pg.evaluate("""() => ({
          instrument: State.instrument, bpm: State.bpm, showWords: State.showWords,
          makerGuideOn: State.makerGuideOn, mode: State.mode,
          slot0: State.makerSlots[0],
          volume: State.volume, muted: State.muted,
          muteLabel: document.getElementById('btnMuteLabel').textContent,
          volSlider: document.getElementById('volumeSlider').value,
          instSel: document.getElementById('instrumentSelect').value,
          guideBtn: (() => { const b = document.getElementById('btnMakerGuide');
            return { on: b.classList.contains('is-on'), label: b.textContent, pressed: b.getAttribute('aria-pressed') }; })(),
          songMetroBtn: (() => { const b = document.getElementById('btnSongMetro');
            return { on: b.classList.contains('is-on'), label: b.textContent }; })(),
          naviDisplay: getComputedStyle(document.getElementById('naviBox')).display,
          showBtnHidden: document.getElementById('naviShowBtn').hidden,
          tempoBadge: document.getElementById('tempoBadge').textContent,
          syllLabel: document.getElementById('btnSyllablesLabel').textContent,
          topVisible: !document.getElementById('viewTop').classList.contains('hidden'),
          mainHidden: document.getElementById('mainArea').classList.contains('hidden')
        })""")
        check('リロード後は入り口画面から（設定は復元）',
              restored['instrument'] == 'drum' and restored['bpm'] == 115 and restored['showWords'] is False
              and restored['makerGuideOn'] is False and restored['mode'] == 'song'
              and restored['naviDisplay'] == 'none' and restored['showBtnHidden'] is False
              and restored['tempoBadge'] == '115 BPM' and 'OFF' in restored['syllLabel']
              and restored['topVisible'] and restored['mainHidden'],
              json.dumps(restored, ensure_ascii=False))
        check('作ったリズムが復元される', restored['slot0'] == 'tata', json.dumps(restored))
        check('音量・ミュートが復元される',
              restored['volume'] == 0.4 and restored['muted'] is True
              and 'OFF' in restored['muteLabel'] and restored['volSlider'] == '40'
              and restored['instSel'] == 'drum',
              json.dumps(restored, ensure_ascii=False))
        check('トグル状態が復元される（ガイド・曲メトロノームOFF）',
              restored['guideBtn']['on'] is False and restored['guideBtn']['pressed'] == 'false'
              and 'OFF' in restored['guideBtn']['label']
              and restored['songMetroBtn']['on'] is False and 'OFF' in restored['songMetroBtn']['label'],
              json.dumps(restored, ensure_ascii=False))
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('復元後（入り口） scrollHeight <= 820', h <= 820, f'top-restored={h}')

        # ミュート解除が効くこと（エンジンのゲインが戻る）
        await pg.click('[data-entry="free"]')
        await pg.wait_for_timeout(400)
        await pg.click('#mainRhythmPad')  # AudioContext 生成
        await pg.wait_for_timeout(300)
        gain_muted = await pg.evaluate("audio.masterGain ? audio.masterGain.gain.value : -1")
        await pg.click('#btnMute')  # ミュート解除
        await pg.wait_for_timeout(400)
        gain_on = await pg.evaluate("audio.masterGain ? audio.masterGain.gain.value : -1")
        check('ミュートでマスターゲインが0→解除で音量に戻る',
              abs(gain_muted - 0) < 0.05 and abs(gain_on - 0.4) < 0.08,
              f'muted={gain_muted} on={gain_on}')
        await pg.click('#btnMute')  # 後片付け（保存状態を戻す）
        await pg.wait_for_timeout(200)

        # 復元後に あわせる へ入れること
        await enter_mode(pg, 'song')
        song_ok = await pg.evaluate("!document.getElementById('viewSong').classList.contains('hidden')")
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('復元後にあわせるへ入れる', song_ok and h <= 820, f'song={h}')

        # ナビを出す → リロードしても表示（入り口経由で遊ぶ画面に入って確認）
        await pg.click('#naviShowBtn')
        await pg.wait_for_timeout(300)
        disp = await pg.evaluate("getComputedStyle(document.getElementById('naviBox')).display")
        check('ナビを出すボタンで再表示', disp != 'none')
        await pg.reload()
        await pg.wait_for_timeout(1500)
        await pg.click('[data-entry="free"]')
        await pg.wait_for_timeout(400)
        disp = await pg.evaluate("getComputedStyle(document.getElementById('naviBox')).display")
        check('リロード後もナビ表示が維持', disp != 'none')

        # ---- 新しい音符（ンタ・タウ）：パレット6種・配置・保存と復元・再生タイミング ----
        await enter_mode(pg, 'free')
        palette = await pg.evaluate("""() => {
          const btns = Array.from(document.querySelectorAll('#makerBrushBar button'));
          return {
            count: btns.length,
            heights: btns.map(x => Math.round(x.getBoundingClientRect().height)),
            text: document.getElementById('makerBrushBar').innerText,
            cycle: NoteCycle.join(',')
          };
        }""")
        check('音符パレットに6種表示（ンタ・タウ追加）',
              palette['count'] == 6 and min(palette['heights']) >= 44
              and palette['cycle'] == 'tan,tata,nta,tau,un,taan'
              and all(t in palette['text'] for t in ['ンタ', 'やすんで タ', 'タウ', 'タで やすみ']),
              json.dumps(palette, ensure_ascii=False))
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('新しい音符追加後も scrollHeight <= 820', h <= 820, f'free={h}')

        # 期待ヒットのタイミング実測（ンタ=拍の後半+0.5拍、タウ=拍の前半+0拍）
        timing = await pg.evaluate("""() => {
          const keep = State.makerSlots.slice();
          State.makerSlots.splice(0, 16, 'nta','tau','tan','un',
            'tan','tan','tan','tan','tan','tan','tan','tan','tan','tan','tan','tan');
          const hs = buildMakerExpectedHits(1000, 0.6, 4)
            .map(x => ({ beat: x.beat, dt: Math.round((x.time - 1000) * 1000) / 1000 }));
          State.makerSlots.splice(0, 16, ...keep);
          return hs;
        }""")
        check('ンタ・タウの期待ヒット位置（ンタ+0.5拍／タウ+0拍）',
              timing == [{'beat': 0.5, 'dt': 0.3}, {'beat': 1, 'dt': 0.6}, {'beat': 2, 'dt': 1.2}],
              json.dumps(timing))

        # ンタ・タウを置いて保存されること
        await pg.evaluate("State.makerBrush = 'nta'; renderMakerBrushes(); editMakerSlot(0);")
        await pg.evaluate("State.makerBrush = 'tau'; renderMakerBrushes(); editMakerSlot(1);")
        await pg.wait_for_timeout(200)
        placed = await pg.evaluate("State.makerSlots.slice(0, 2).join(',')")
        saved2 = await pg.evaluate("localStorage.getItem('rhythmUchiLand.settings.v1')")
        sj2 = json.loads(saved2) if saved2 else {}
        check('ンタ・タウを配置して保存される',
              placed == 'nta,tau' and sj2.get('makerSlots', [])[:2] == ['nta', 'tau'],
              f'placed={placed} saved={sj2.get("makerSlots")}')
        await pg.screenshot(path=f'{SHOTS}/06-nta-tau.png')

        # ンタ・タウを含むリズムで再生が始まること
        await pg.click('#btnMakerStart')
        await pg.wait_for_timeout(1500)
        playing2 = await pg.evaluate("State.makerPlaying")
        check('ンタ・タウを含むリズムの再生開始', bool(playing2))
        await pg.click('#btnMakerStop')
        await pg.wait_for_timeout(300)

        # リロードで ンタ・タウ が復元されること（復元時の検証で弾かれない）
        await pg.reload()
        await pg.wait_for_timeout(1500)
        await pg.click('[data-entry="free"]')
        await pg.wait_for_timeout(400)
        restored2 = await pg.evaluate("State.makerSlots.slice(0, 2).join(',')")
        check('ンタ・タウがリロードで復元される', restored2 == 'nta,tau', f'restored={restored2}')
        h = await pg.evaluate("document.documentElement.scrollHeight")
        check('復元後（ためす・つくる） scrollHeight <= 820', h <= 820, f'free-restored={h}')
        # 後片付け：初期リズムに戻して保存
        await pg.evaluate("""() => {
          State.makerSlots = ['tan','tan','tata','tan','tan','tan','taan','taan_cont',
            'tata','tan','tata','tan','tan','tata','tan','un'];
          renderMakerScore(); persistSettings();
        }""")
        await pg.wait_for_timeout(200)

        # 外部リクエスト試行ゼロ（自前サイトの画像を除く）
        check('外部リクエスト試行ゼロ', len(external_attempts) == 0, str(external_attempts[:3]))
        check('自前サイト画像を読込（ナビ＋場面絵）', len(navi_requests) >= 2, f'{len(navi_requests)}件')
        check('ページエラーなし（全体）', len(errs) == 0, str(errs[:3]))

        # クラスカバレッジ：DOMで使われているクラスが埋め込みCSSに存在するか
        # （JSフック専用クラスと、元アプリでも生成されない bg-*/92 は対象外として明示）
        uncovered = await pg.evaluate("""() => {
          const cssText = Array.from(document.querySelectorAll('style')).map(s => s.textContent).join('\\n');
          const esc = t => t.replace(/[^a-zA-Z0-9_-]/g, ch => '\\\\' + ch);
          const used = new Set();
          document.querySelectorAll('*').forEach(el => {
            if (typeof el.className === 'string') el.className.split(/\\s+/).forEach(c => c && used.add(c));
          });
          const missing = [];
          used.forEach(c => { if (!cssText.includes('.' + esc(c))) missing.push(c); });
          return missing;
        }""")
        hook_only = {'tempo-preset', 'mode-view', 'mc-badge', 'sc-badge',
                     'bg-sky-50/92', 'bg-amber-50/92'}
        real_missing = [c for c in uncovered if c not in hook_only]
        check('DOM使用クラスのCSSカバレッジ', len(real_missing) == 0, str(real_missing[:15]))

        await b.close()

    fails = [r for r in results if not r[1]]
    print(f'\n=== {len(results) - len(fails)}/{len(results)} PASS ===')

asyncio.run(main())
