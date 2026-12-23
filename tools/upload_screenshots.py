#!/usr/bin/env python3
"""Загружает store/screenshots/<язык>/*.png в черновик версии в App Store Connect.

Трогает только снимки экрана iPhone 6,9". На проверку ничего не отправляет.
Если снимки уже загружены, ничего не меняет и не удаляет.
"""
import glob, hashlib, os, sys, time
import jwt, requests

API = "https://api.appstoreconnect.apple.com"
BUNDLE = os.environ.get("BUNDLE_ID") or "de.prulog.pixelchicken"
DISPLAY = "APP_IPHONE_67"  # сюда же Apple относит 6,9" (2868x1320)
EDITABLE = {"PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED", "METADATA_REJECTED", "INVALID_BINARY"}


def call(method, path, body=None, params=None):
    now = int(time.time())
    tok = jwt.encode({"iss": os.environ["ASC_ISSUER_ID"], "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"},
                     os.environ["ASC_KEY_P8"], algorithm="ES256", headers={"kid": os.environ["ASC_KEY_ID"]})
    r = requests.request(method, API + path, json=body, params=params, timeout=60,
                         headers={"Authorization": "Bearer " + tok})
    if r.status_code >= 300:
        sys.exit(f"::error::{method} {path}: {r.status_code} {r.text[:800]}")
    return r.json() if r.content else {}


def main():
    apps = call("GET", "/v1/apps", params={"filter[bundleId]": BUNDLE})["data"]
    app = next(a for a in apps if a["attributes"]["bundleId"] == BUNDLE)
    vers = call("GET", f"/v1/apps/{app['id']}/appStoreVersions", params={"filter[platform]": "IOS"})["data"]
    ver = next((v for v in vers if v["attributes"].get("appStoreState") in EDITABLE
                or v["attributes"].get("appVersionState") in EDITABLE), None)
    if not ver:
        sys.exit("::error::нет версии в статусе черновика")
    print("версия", ver["attributes"]["versionString"])
    for loc in call("GET", f"/v1/appStoreVersions/{ver['id']}/appStoreVersionLocalizations")["data"]:
        lang = loc["attributes"]["locale"]
        files = sorted(glob.glob(f"store/screenshots/{lang}/*.png"))
        if not files:
            continue
        sets = call("GET", f"/v1/appStoreVersionLocalizations/{loc['id']}/appScreenshotSets")["data"]
        cur = next((s for s in sets if s["attributes"]["screenshotDisplayType"] == DISPLAY), None)
        if not cur:
            cur = call("POST", "/v1/appScreenshotSets", {"data": {
                "type": "appScreenshotSets", "attributes": {"screenshotDisplayType": DISPLAY},
                "relationships": {"appStoreVersionLocalization": {"data": {"type": "appStoreVersionLocalizations", "id": loc["id"]}}}}})["data"]
        if call("GET", f"/v1/appScreenshotSets/{cur['id']}/appScreenshots")["data"]:
            print(lang, "снимки уже есть, пропускаю")
            continue
        ids = []
        for f in files:
            data = open(f, "rb").read()
            shot = call("POST", "/v1/appScreenshots", {"data": {
                "type": "appScreenshots", "attributes": {"fileName": os.path.basename(f), "fileSize": len(data)},
                "relationships": {"appScreenshotSet": {"data": {"type": "appScreenshotSets", "id": cur["id"]}}}}})["data"]
            for op in shot["attributes"]["uploadOperations"]:
                part = data[op["offset"]:op["offset"] + op["length"]]
                r = requests.request(op["method"], op["url"], data=part, timeout=120,
                                     headers={h["name"]: h["value"] for h in op["requestHeaders"]})
                if r.status_code >= 300:
                    sys.exit(f"::error::загрузка {f}: {r.status_code}")
            call("PATCH", f"/v1/appScreenshots/{shot['id']}", {"data": {
                "type": "appScreenshots", "id": shot["id"],
                "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})
            ids.append((shot["id"], f))
        bad = False
        for sid, f in ids:
            for _ in range(40):
                st = call("GET", f"/v1/appScreenshots/{sid}")["data"]["attributes"]["assetDeliveryState"]
                if st["state"] in ("COMPLETE", "FAILED"):
                    break
                time.sleep(5)
            print(lang, os.path.basename(f), st["state"], st.get("errors") or "")
            bad |= st["state"] != "COMPLETE"
        if bad:
            sys.exit("::error::не все снимки приняты")


if __name__ == "__main__":
    main()
