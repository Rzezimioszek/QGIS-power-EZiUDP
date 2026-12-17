# Power EZiUDP – plan rozwoju

Stan: etapy 1–4 zrealizowane (2.0.6, 2.1.0, 2.2.0). Następny: etap 5 – ATOM, CSW (metadane w panelu), SOS.

## Zasady przekrojowe

- **Wewnątrz wtyczki wszystko w EPSG:2180**, transformacja tylko na granicy z mapą
  (`crs.py`: punkt mapy → 2180, geometria/zasięg 2180 → CRS mapy). Testy na projektach
  w 2180, 2177, 3857, 4326.
- **Typ usługi rozpoznawany per adres**, nie per kategoria (`core/ows.classify_service`):
  prefiks `TYP=` (opcjonalny) → parametr `SERVICE` → token w ścieżce (nie w hoście)
  → domyślny typ kategorii. Obsługiwane: WMS, WMTS, WFS, WCS, ATOM, CSW, SOS, WPS.
- **Logika bez GUI w `core/`** (testowalna bez QGIS), GUI w `gui/`.

## Etap 1 – poprawki błędów ✅ (2.0.6)

- sortowanie tabeli w trakcie wypełniania mieszało wiersze,
- `UnboundLocalError` po anulowaniu wyboru jednostki,
- prefiks `WMS=` / `WMTS=` / `WCS=` z API (opcjonalny) – rozpoznawanie typu per adres,
- ATOM (59 zbiorów), WCS, SOS w „pobierania” i WMTS w „przeglądania” – obsługa wg typu,
- parametry adresów (`?map=`, końcowe `?`) nie są gubione; parametry API i walidatora kodowane,
- parsowanie Capabilities przez XML (WMS/WFS/WMTS/WCS) zamiast regex,
- dobór CRS warstwy do projektu, wersja WFS z Capabilities, warstwy przez `QgsDataSourceUri`,
- przybliżanie do jednostki i podświetlenie niezależne od CRS projektu,
- filtr poziomu jednostki w trybie offline także przy pustym TERYT, filtr adresu offline,
- backup zapisuje wszystkie adresy usług (wielolinijkowo), z ustawieniem SSL,
- `unload()` sprząta panel, pasek, narzędzie mapy; narzędzie wskazania przywraca poprzednie,
- usługi wyszukiwania (CSW) dostępne w menu szczegółów.

## Etap 2 – fundamenty ✅ (2.1.0)

- `net.py`: `QgsBlockingNetworkRequest` w `QgsTask` (proxy QGIS, brak zamrażania UI,
  spójna obsługa SSL dla Capabilities i warstw).
- `core/models.py`: `Zbior`, `Usluga(ServiceRef)`, `Jednostka` – jedno źródło prawdy dla
  wyników online i offline; API: stronicowanie `count`/`index`, `result=` do odchudzenia.
- `QgsSettings` + zakładka Ustawienia (rozbudowa).

## Etap 3 – geometria jednostek z ULDK ✅ (2.1.0)

Opcja **Źródło geometrii jednostek**: *Automatycznie* (ULDK, przy błędzie offline) /
*Zawsze ULDK* / *Zawsze offline (uproszczona)*.

- `GeometryProvider`: `unit_at_point(pt_2180, poziom)`, `unit_by_id(teryt, poziom)`.
- `UldkProvider`: `Get{Voivodeship|County|Commune}ByXY` z `xy=E,N,2180`
  i `…ById`, `result=teryt,<nazwa>,geom_wkt`, `srid=2180`; parsowanie statusu (1. linia)
  i pól `|`, zdjęcie `SRID=…;`; cache w sesji; krótki timeout.
- `OfflineProvider`: obecne GeoJSON; kody gmin ujednolicone do `WWPPGG_R`.
- Wyszukiwanie gmin po 6 cyfrach (gminy miejsko-wiejskie: `_3/_4/_5`).
- Atrybucja: „Źródło: GUGiK, ULDK”, gdy geometria pochodzi z ULDK.

## Etap 4 – interfejs: lista + szczegóły ✅ (2.2.0)

`QSplitter` (poziomy w szerokim doku, pionowy w wąskim):

**Lewa strona – lista kart** (`QListView` + model + delegat rysujący – wydajne także dla
kilkunastu tysięcy rekordów; filtr/sortowanie przez `QSortFilterProxyModel`):

```
┌──────────────────────────────────────────────────────────────────┐
│ [EGiB] Ewidencja Gruntów i Budynków                   PL.PZGiK.1 │
│ Starosta Krakowski · powiat krakowski                            │
│ [📍 1206] [CSW] [WMS (2)] [WFS] [ATOM]                     [📃 ▾]│
└──────────────────────────────────────────────────────────────────┘
```

- „chipy” = typ usługi + liczba adresów danego typu (ze wszystkich kategorii),
- klik w kartę → szczegóły po prawej; klik w chip → przewinięcie do sekcji usługi,
- pasek nad listą: filtr tekstowy, filtr typów usług, sortowanie (nazwa/TERYT/organ/data).

**Prawa strona – szczegóły wybranego zbioru** (zwykłe widżety, tylko jeden rekord):

```
🗺 Przeglądania (WMS / WMTS)
   wms.powiat.krakow.pl:1518/iip/ows          [Dodaj] [🌐] [⋯]
⬇ Pobierania (WFS / WCS / ATOM / SOS)
   wms.powiat.krakow.pl:1518/iip/ows          [Dodaj] [⋯]
🔍 Wyszukiwania (CSW)
   …/CSWStartup                               [Kopiuj] [Otwórz] [MetaSearch]
⚙ Przekształcania / uruchamiania (gdy występują)
▸ Szczegóły: tematy INSPIRE (kody), przepis, jednostka, REGON, daty zgłoszenia i dodania
```

Menu `⋯`: kopiuj URL / GetCapabilities, otwórz w przeglądarce, walidator, walidator ze wskazaniem.

## Etap 5 – usługi CSW, ATOM, SOS

- **ATOM**: parsowanie kanału usługi INSPIRE → zbiory (dataset feeds) → pliki
  (format, CRS, rozmiar). Drzewo w panelu szczegółów, ładowane leniwie;
  akcje „Pobierz”, „Dodaj do QGIS” (GML/GPKG/SHP/ZIP – pobranie do katalogu
  tymczasowego lub `/vsicurl/`), „Kopiuj link”.
- **CSW**: `GetRecordById`/`GetRecords` po identyfikatorze zasobu – metadane zbioru
  w panelu; „Otwórz w MetaSearch” (dodanie połączenia CSW w ustawieniach MetaSearch).
- **SOS**: GetCapabilities → offeringi, obserwowane wielkości, procedury; opcjonalnie
  `GetFeatureOfInterest` → warstwa punktowa stacji (np. IMGW), `GetObservation` dla wybranej stacji.
- CSW: link do wyszukiwarki GUGiK (`eziudp/csw/wyszukiwarka.php`) – ✅ 2.2.0.
- Opcjonalnie lampka dostępności usługi (sprawdzana leniwie po otwarciu szczegółów).

## Etap 6 – offline v2 i wydanie

- SQLite v2: `zbiory` + `uslugi(idiip, kategoria, typ, url)` (1:N), migracja z v1;
  plik w katalogu profilu QGIS (aktualizacja wtyczki go nie nadpisuje), kopia startowa
  dołączona do wtyczki; aktualizacja w tle partiami z postępem.
- Testy (`test/test_core_*.py`), aktualizacja `schemat.md`, literówki, `metadata.txt`.
