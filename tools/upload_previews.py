#!/usr/bin/env python3
"""Видео (App Preview) и языки страницы для черновика версии в App Store Connect.

* добавляет английскую и немецкую страницы с текстами из STORE_LISTING.md, если их ещё нет;
* загружает store/previews/<язык>.mp4 для iPhone 6,9".
На проверку ничего не отправляет. То, что уже есть, не меняет и не удаляет.
"""
import hashlib, os, re, sys, time
import requests
from upload_screenshots import API, BUNDLE, EDITABLE, call

PREVIEW = "IPHONE_67"
SUPPORT = "https://olegmusic.github.io/arenachiken/"
PRIVACY = SUPPORT + "privacy.html"


def listing(title):
    t = open("STORE_LISTING.md", encoding="utf-8").read()
    sec = re.search(rf"^## {title}\n(.*?)(?=^## |\Z)", t, re.S | re.M).group(1)
    one = lambda label: re.search(rf"^\*\*{label}[^*]*\*\*\s*(.+)$", sec, re.M).group(1).strip()
    name = one("Name")
    sub = one("Subtitle" if title == "English" else "Untertitel")
    kw = one("Keywords" if title == "English" else "Schlüsselwörter")
    d = "Description" if title == "English" else "Beschreibung"
    desc = re.search(rf"^\*\*{d}:\*\*\n(.*?)(?=^\*\*)", sec, re.S | re.M).group(1).strip()
    assert len(name) <= 30 and len(sub) <= 30 and len(kw) <= 100 and len(desc) <= 4000
    return name, sub, kw, desc


def rel(kind, id_):
    return {"data": {"type": kind, "id": id_}}


def main():
    apps = call("GET", "/v1/apps", params={"filter[bundleId]": BUNDLE})["data"]
    app = next(a for a in apps if a["attributes"]["bundleId"] == BUNDLE)
    ok = lambda v: v["attributes"].get("appStoreState") in EDITABLE or v["attributes"].get("appVersionState") in EDITABLE
    ver = next((v for v in call("GET", f"/v1/apps/{app['id']}/appStoreVersions", params={"filter[platform]": "IOS"})["data"] if ok(v)), None)
    if not ver:
        sys.exit("::error::нет версии, которую можно менять")
    print("версия", ver["attributes"]["versionString"], ver["attributes"].get("appStoreState"))
    infos = call("GET", f"/v1/apps/{app['id']}/appInfos")["data"]
    info = next((i for i in infos if i["attributes"].get("appStoreState") in EDITABLE or i["attributes"].get("state") in EDITABLE), infos[0])

    names = {l["attributes"]["locale"] for l in call("GET", f"/v1/appInfos/{info['id']}/appInfoLocalizations")["data"]}
    vpath = f"/v1/appStoreVersions/{ver['id']}/appStoreVersionLocalizations"
    for lang, title in (("en-US", "English"), ("de-DE", "Deutsch")):
        name, sub, kw, desc = listing(title)
        if lang not in names:
            call("POST", "/v1/appInfoLocalizations", {"data": {"type": "appInfoLocalizations",
                 "attributes": {"locale": lang, "name": name, "subtitle": sub, "privacyPolicyUrl": PRIVACY},
                 "relationships": {"appInfo": rel("appInfos", info["id"])}}})
            print(lang, "название добавлено:", name)
        cur = next((l for l in call("GET", vpath)["data"] if l["attributes"]["locale"] == lang), None)
        attrs = {"description": desc, "keywords": kw, "supportUrl": SUPPORT}
        if not cur:
            call("POST", "/v1/appStoreVersionLocalizations", {"data": {"type": "appStoreVersionLocalizations",
                 "attributes": {"locale": lang, **attrs}, "relationships": {"appStoreVersion": rel("appStoreVersions", ver["id"])}}})
            print(lang, "страница добавлена")
        else:
            empty = {k: v for k, v in attrs.items() if not cur["attributes"].get(k)}
            if empty:
                call("PATCH", f"/v1/appStoreVersionLocalizations/{cur['id']}", {"data": {
                     "type": "appStoreVersionLocalizations", "id": cur["id"], "attributes": empty}})
                print(lang, "заполнено:", ", ".join(empty))

    ids = []
    for loc in call("GET", vpath)["data"]:
        lang = loc["attributes"]["locale"]
        f = f"store/previews/{lang}.mp4"
        if not os.path.exists(f):
            continue
        sets = call("GET", f"/v1/appStoreVersionLocalizations/{loc['id']}/appPreviewSets")["data"]
        cur = next((s for s in sets if s["attributes"]["previewType"] == PREVIEW), None) or call("POST", "/v1/appPreviewSets", {"data": {
            "type": "appPreviewSets", "attributes": {"previewType": PREVIEW},
            "relationships": {"appStoreVersionLocalization": rel("appStoreVersionLocalizations", loc["id"])}}})["data"]
        if call("GET", f"/v1/appPreviewSets/{cur['id']}/appPreviews")["data"]:
            print(lang, "видео уже есть, пропускаю")
            continue
        data = open(f, "rb").read()
        pv = call("POST", "/v1/appPreviews", {"data": {"type": "appPreviews",
             "attributes": {"fileName": os.path.basename(f), "fileSize": len(data), "mimeType": "video/mp4"},
             "relationships": {"appPreviewSet": rel("appPreviewSets", cur["id"])}}})["data"]
        for op in pv["attributes"]["uploadOperations"]:
            r = requests.request(op["method"], op["url"], data=data[op["offset"]:op["offset"] + op["length"]], timeout=300,
                                 headers={h["name"]: h["value"] for h in op["requestHeaders"]})
            if r.status_code >= 300:
                sys.exit(f"::error::загрузка {f}: {r.status_code}")
        call("PATCH", f"/v1/appPreviews/{pv['id']}", {"data": {"type": "appPreviews", "id": pv["id"],
             "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
        ids.append((pv["id"], lang))
        print(lang, "видео загружено, Apple обрабатывает")
    bad = False
    for pid, lang in ids:
        for _ in range(60):
            st = call("GET", f"/v1/appPreviews/{pid}")["data"]["attributes"]["assetDeliveryState"]
            if st["state"] in ("COMPLETE", "FAILED"):
                break
            time.sleep(10)
        print(lang, st["state"], st.get("errors") or "")
        bad |= st["state"] == "FAILED"
    if bad:
        sys.exit("::error::не все видео приняты")


if __name__ == "__main__":
    main()
