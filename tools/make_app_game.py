#!/usr/bin/env python3
"""Превращает игру из Claude (game/index.html) в версию для приложения iPhone.

Что делает:
  * встраивает пиксельный шрифт внутрь файла (игра работает без интернета);
  * прячет то, что работает только внутри Claude: онлайн, друзей, ссылку на артефакт;
  * прячет Куры (донат): в App Store его можно продавать только через покупки Apple;
  * добавляет метку версии, чтобы приложение знало, что игра запустилась нормально;
  * пишет готовую игру в docs/game.html (для автообновления) и app/www/game.html
    (копия, которая лежит внутри приложения), плюс version.json с хешем.

Запуск:  python3 tools/make_app_game.py
"""
import base64, hashlib, json, os, re, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "game", "index.html")
SITE_URL = "https://olegmusic.github.io/arenachiken/"
MIN_APP = 1  # минимальная версия приложения, которой подходит эта сборка игры


def font_face():
    out = []
    ranges = {
        "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+2074,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
        "latin-ext": "U+0100-02AF,U+0304,U+0308,U+0329,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF",
        "cyrillic": "U+0301,U+0400-045F,U+0490-0491,U+04B0-04B1,U+2116",
    }
    for sub, rng in ranges.items():
        p = os.path.join(ROOT, "tools", f"press-start-2p-{sub}-400-normal.woff2")
        b64 = base64.b64encode(open(p, "rb").read()).decode()
        out.append("@font-face{font-family:'Press Start 2P';font-style:normal;font-weight:400;font-display:swap;"
                   f"src:url(data:font/woff2;base64,{b64}) format('woff2');unicode-range:{rng}}}")
    return "<style>" + "".join(out) + "</style>"


def build(version):
    s = open(SRC, encoding="utf-8").read().replace("\r", "")
    n0 = len(s)

    # 1. шрифт внутрь файла
    s, k = re.subn(r'<link href="https://fonts\.googleapis\.com/[^"]*" rel="stylesheet">', font_face(), s)
    if k != 1:
        print("! не нашёл ссылку на шрифт Google Fonts — пропускаю", file=sys.stderr)

    # 2. метка сборки для приложения + CSS, который прячет функции Claude и доната
    app_css = (
        "<style id='app-build'>"
        "#openO,#phOn,#frreq,.onlink,#glink,#lcopy,#lshare{display:none!important}"  # онлайн, друзья, ссылка
        "#wcats button[data-c=prem],.wt.prem,.kh,.si.prem{display:none!important}"  # Куры
        "html,body{overscroll-behavior:none}"
        "</style>"
    )
    head_js = f"<script>window.APP_BUILD={json.dumps(version)};</script>"
    s, k = re.subn(r"</head>", app_css + head_js + "</head>", s, count=1)
    if k != 1:
        sys.exit("! не нашёл </head>")

    # 3. счётчик Кур в меню не показываем
    s = s.replace("'  🐔 '+(st.kury|0)", "(window.APP_BUILD?'':'  🐔 '+(st.kury|0))")

    # 3а. онлайн в приложении не работает: убираем его из справки (на всех языках) и адрес claude.ai
    s, k = re.subn(r"\s*<li>Онлайн: создай игру[^<]*</li>", "", s)
    if k != 1:
        print("! не нашёл пункт справки про онлайн", file=sys.stderr)
    for old, new in (
        (" В онлайне — до 32 на 32.", ""),
        (" Online — up to 32 vs 32.", ""),
        (" Online — bis 32 gegen 32.", ""),
        ("Есть вариант вдвоём и онлайн.", "Есть вариант вдвоём."),
        ("Also for two players and online.", "Also for two players."),
        ("Auch für zwei Spieler und online.", "Auch für zwei Spieler."),
    ):
        if old not in s:
            print(f"! не нашёл фразу: {old!r}", file=sys.stderr)
        s = s.replace(old, new)
    s = re.sub(r"https://claude\.ai/artifact/[A-Za-z0-9]+", SITE_URL, s)

    # 3б. трейлер на языке игры (ru/en/de) с сервера обновлений; без интернета — понятное сообщение
    old = "v.src=LNG=='en'?'trailer_en.mp4':'trailer_ru.mp4';"
    new = (
        "let m=$('trMsg');if(!m){m=document.createElement('div');m.id='trMsg';m.style.cssText='font-size:11px;text-align:center';v.after(m)}"
        "m.textContent='';v.style.display='';"
        "v.onerror=()=>{v.style.display='none';m.textContent=LDE?'Für den Trailer wird Internet benötigt.':LNG=='en'?'The trailer needs an internet connection.':'Для трейлера нужен интернет.'};"
        f"v.src='{SITE_URL}trailer_'+(LDE?'de':LNG)+'.mp4';"
    )
    if old not in s:
        sys.exit("! не нашёл кнопку трейлера")
    s = s.replace(old, new)

    # 3в. название способности вверху экрана: сначала перевод, потом обрезка (иначе остаётся по-русски)
    old = "g.fillText(r.n.slice(0,10),x+1,y+5)"
    if old not in s:
        print("! не нашёл название способности в бою", file=sys.stderr)
    s = s.replace(old, "g.fillText(tr(r.n).slice(0,10),x+1,y+5)")

    # 4. отметка «игра запустилась» — для защиты от сломанного обновления
    marker = "try{localStorage.setItem('app_game_ok',String(window.APP_BUILD))}catch(e){}"
    i = s.rfind("</script>")
    if i < 0:
        sys.exit("! не нашёл </script>")
    s = s[:i] + "\nsetTimeout(function(){" + marker + "},4000);\n" + s[i:]

    if "claude.ai/artifact" in s:
        sys.exit("! в сборке осталась ссылка на claude.ai")
    return s, n0


def main():
    version = int(time.strftime("%Y%m%d%H%M", time.gmtime()))
    html, n0 = build(version)
    data = html.encode("utf-8")
    sha = hashlib.sha256(data).hexdigest()
    meta = {"v": version, "sha256": sha, "size": len(data), "min_app": MIN_APP}
    for d in (os.path.join(ROOT, "docs"), os.path.join(ROOT, "app", "www")):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "game.html"), "wb").write(data)
        json.dump(meta, open(os.path.join(d, "version.json"), "w"), indent=1)
    print(f"готово: версия {version}, {len(data)//1024} КБ (исходник {n0//1024} КБ), sha256 {sha[:12]}…")


if __name__ == "__main__":
    main()
