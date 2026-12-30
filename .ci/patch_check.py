"""Temporary: adds checks of the new screen to packaging/windows_check.py for one test run."""
from pathlib import Path

p = Path("packaging/windows_check.py")
s = p.read_text(encoding="utf-8")


def rep(old, new):
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)


rep('FROM_REF = "1e6cd40"', 'FROM_REF = "3a64742"')
rep('return self.js(f"(() => {{ const e = document.querySelector(\'{selector}\'); if (!e) return null;"',
    'return self.js(f"(() => {{ const e = document.querySelector(\'{selector}\'); if (!e) return null; e.scrollIntoView({{block: \'nearest\'}});"')
rep('''            r["5_dhm_images"] = dhm_check(page, lambda name: desktop_shot(out / f"window_{name}.png"))
''', '''            r["5_dhm_images"] = dhm_check(page, lambda name: desktop_shot(out / f"window_{name}.png"))
            r["5_new_screen"] = ui_check(page, lambda name: desktop_shot(out / f"window_{name}.png"), data5 / "PML CPO")
''')
rep('''def serve_release(setup, manifest):''', '''def ui_check(page, shot, base):
    """The new screen with real clicks: steps, a move past a limit, panels, record, replay, start over."""
    res = {}
    click = lambda sel: (page.click(sel), time.sleep(1))
    res["window"] = page.js("[innerWidth, innerHeight, $('cv').clientWidth, $('cv').clientHeight]")
    page.js("$('resbox').hidden = true; $('dhmbox').hidden = true; $('wgbox').hidden = true")
    click("#startover")
    shot("new_start")
    click("#rec")
    click("[data-part=mla]")
    page.js("$('step-um').value = '10'")
    click("#pose button[aria-label='Y plus one step']")
    res["past_limit"] = page.js("({y: $('st-y').textContent, z: $('st-z').textContent, note: $('axisnote').textContent})")
    assert res["past_limit"]["y"] == "OUT" and res["past_limit"]["z"] == "OK", res
    click("#check-mla")
    assert page.js("$('check-on').checked && !document.querySelector('[data-step=mla]').classList.contains('done')"), "check"
    shot("new_past_limit")
    click("#pose button[aria-label='Y minus one step']")
    click("#check-mla")
    assert page.js("document.querySelector('[data-step=mla]').classList.contains('done')"), "step 4 not done"
    click("#pose button[aria-label='Z plus one step']")
    click("#rec")
    res["saved"] = wait("the saved run", lambda: sorted(x.name for x in (base / "runtime" / "recordings").glob("run-*.json")), 30)
    # hide, show and resize panels
    for name in ("steps", "tools", "log"):
        click(f"[data-hide={name}]")
        assert page.js(f"$('{name}').hidden"), name
    shot("new_hidden")
    click("#btn-panels")
    for name in ("steps", "tools", "log"):
        click(f"[data-panel={name}]")
        assert not page.js(f"$('{name}').hidden"), name
    click("#btn-panels")
    a = page.centre("[data-drag=tools]")
    before = page.js("$('tools').offsetWidth")
    page.mouse("mousePressed", a, button="left", buttons=1, clickCount=1)
    page.mouse("mouseMoved", (a[0] - 60, a[1]), button="left", buttons=1)
    page.mouse("mouseReleased", (a[0] - 60, a[1]), button="left", clickCount=1)
    res["resize"] = [before, page.js("$('tools').offsetWidth")]
    assert res["resize"][1] - before >= 50, res
    click("#btn-settings")
    assert not page.js("$('side').hidden")
    shot("new_settings")
    click("#side-close")
    # start over, then replay the run
    click("#startover")
    assert page.js("isZero(POSE.mla) && !document.querySelector('.step.done')"), "start over"
    kept = page.js("JSON.stringify([POSE, params])")
    click("#replay")
    click("#pop-replay .item")
    res["replay"] = page.js("$('rp-pos').textContent")
    click("#rp-play")
    wait("the replay runs to its end", lambda: page.js("!rp.timer && rp.k === rp.run.frames.length - 1"), 60)
    assert page.js("POSE.mla.z") == 10, "replay does not show the recorded move"
    shot("new_replay")
    click("#rp-close")
    assert page.js("JSON.stringify([POSE, params])") == kept, "replay changed something"
    click("#log-save")
    res["event_list"] = wait("the event list", lambda: sorted(x.name for x in (base / "runtime" / "event lists").glob("*.txt")), 30)
    click("[data-part=fau]")
    assert page.js("$('st-y').textContent") == "-", "FAU has no limits"
    assert not page.errors(), page.errors()
    return res


def serve_release(setup, manifest):''')
p.write_text(s, encoding="utf-8")
