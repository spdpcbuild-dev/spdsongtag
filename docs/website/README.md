# Product website / Strona produktu

## English
EN is default; PL at /pl/. Seven actual UI views in two languages and two themes (28 screenshots). Generate only from a disposable synthetic library; never use real personal data or recordings. The included 28 captures are from the actual 0.7.6-beta.1 build; the manifest records their source and exact hashes. Regenerate on the exact beta candidate, inspect and verify all assets, and keep the hash manifest with the version. Default build is private/noindex; public Pages require a verified beta release and current audited captures.

```bash
npm ci --prefix frontend && npm run build --prefix frontend
pip install -r requirements.txt -c requirements.lock.txt playwright Pillow
PYTHONPATH=backend:tests python docs/website/capture-demo.py
node docs/website/build.mjs /tmp/spdsongtag-site
node docs/website/check.mjs /tmp/spdsongtag-site
python docs/website/browser-check.py /tmp/spdsongtag-site
```

## Polski
EN domyślnie, PL pod /pl/. Siedem rzeczywistych widoków w dwóch językach i motywach (28 zrzutów). Generuj tylko z jednorazowej syntetycznej biblioteki, bez prawdziwych danych czy nagrań. Dołączonych 28 zrzutów pochodzi z rzeczywistej wersji 0.7.6-beta.1; manifest zawiera źródło i dokładne hashe. Odśwież na dokładnym kandydacie, obejrzyj i zweryfikuj wszystkie zasoby i zachowaj manifest hashy z wersją. Domyślny build prywatny/noindex; publiczne Pages wymagają potwierdzonego wydania beta i aktualnych zaudytowanych grafik.
